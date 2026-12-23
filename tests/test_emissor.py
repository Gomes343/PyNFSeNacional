"""Fase 5: orquestração do Emissor.emitir() ponta-a-ponta, com o SEFIN MOCKADO.

Exercita o pipeline real (validar → montar DPS → assinar com cert de teste) e o
roteamento do resultado (sucesso/idempotência/erro) + o contador de nDPS, sem rede.
Também consultar/cancelar/sincronizar_dfe, com o mesmo transporte falso.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from lxml import etree

from pynfsenacional import ClienteConfig, ConfigError, Emissor, relogio
from pynfsenacional.emissor import mesma_nota
from pynfsenacional.sefin import RespostaEvento, RespostaSefin

CPF_TOMADOR = "11144477735"
TOMADOR = {"cpf_cnpj": CPF_TOMADOR, "nome": "Fulano de Tal"}
# chave fictícia: cMun 3304557 · amb 2 · tpInsc 2 · CNPJ de teste · nNFSe 147 · resto qualquer
CHAVE = "3304557" + "2" + "2" + "11222333000181" + "0000000000147" + "2610" + "123456789" + "0"


def nfse_xml(*, valor="150.00", doc=CPF_TOMADOR, numero="147", chave=CHAVE):
    """XML mínimo de NFS-e — só o que a lib lê (Id, nNFSe, vServ, toma)."""
    toma = f"<toma><CPF>{doc}</CPF></toma>" if doc else ""
    return (f'<NFSe xmlns="http://www.sped.fazenda.gov.br/nfse"><infNFSe Id="NFS{chave}">'
            f"<nNFSe>{numero}</nNFSe><DPS><infDPS><prest><CNPJ>11222333000181</CNPJ></prest>"
            f"{toma}<valores><vServPrest><vServ>{valor}</vServ></vServPrest></valores>"
            f"</infDPS></DPS></infNFSe></NFSe>")


class FakeSefin:
    """`existentes`: nDPS (int) → (chave, xml|None) das DPS que já viraram nota."""

    def __init__(self, *, existentes=None, resp=None, evento=None, falha_xml=False):
        self.existentes = existentes or {}
        self.resp = resp
        self.evento = evento
        self.falha_xml = falha_xml
        self.emitiu = None              # nDPS da DPS enviada
        self.evento_enviado = None
        self.verificados = []

    def verificar_dps(self, idd):
        n = int(idd[-15:])
        self.verificados.append(n)
        return n in self.existentes

    def consultar_dps(self, idd):
        return self.existentes[int(idd[-15:])][0]

    def consultar_nfse(self, chave):
        if self.falha_xml:
            raise RuntimeError("consulta da NFS-e falhou (HTTP 503)")
        for ch, xml in self.existentes.values():
            if ch == chave:
                return xml
        return None

    def emitir(self, xml):
        assert "<Signature" in xml          # chegou ASSINADO ao transporte
        raiz = etree.fromstring(xml.encode())
        self.emitiu = int(raiz.find(".//{*}nDPS").text)
        return self.resp

    def registrar_evento(self, chave, xml, **kw):
        self.evento_enviado = (chave, xml)
        self.evento_kw = kw
        return self.evento


@pytest.fixture
def emissor(config_dict, pfx_teste, tmp_path):
    caminho, senha = pfx_teste
    config_dict["certificado"] = {"path": str(caminho), "senha": senha}
    return Emissor(ClienteConfig.from_dict(config_dict), out_dir=tmp_path)


def _contador(emissor):
    arq = emissor.out_dir / f"numero_{emissor.cfg.id}_homologacao.txt"
    return arq.read_text() if arq.exists() else None


def _emitir(emissor, monkeypatch, fake, valor=Decimal("150.00"), **kw):
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    return emissor.emitir(valor=valor, descricao="Servico de teste", tomador=TOMADOR, **kw)


def _ok(chave="33OK", numero="147"):
    return RespostaSefin(ok=True, chave_acesso=chave, numero_nfse=numero, nfse_xml="<NFSe/>")


def test_emitir_sucesso_e_incrementa_contador(emissor, monkeypatch):
    fake = FakeSefin(resp=_ok())
    nota = _emitir(emissor, monkeypatch, fake)
    assert nota.emitida and nota.status == "ok"
    assert nota.chave_acesso == "33OK" and nota.numero_nfse == "147"
    assert nota.id_dps.startswith("DPS") and len(nota.id_dps) == 45
    assert fake.emitiu == 1
    # contador: semente "1" → próximo "2" gravado SÓ após sucesso
    assert _contador(emissor) == "2"


def test_emitir_sucesso_sem_nnfse_tira_o_numero_da_chave(emissor, monkeypatch):
    fake = FakeSefin(resp=RespostaSefin(ok=True, chave_acesso=CHAVE, nfse_xml="<NFSe/>"))
    assert _emitir(emissor, monkeypatch, fake).numero_nfse == "147"


def test_emitir_aceita_float_str_e_decimal(emissor, monkeypatch):
    for valor in (150.0, "150,00", "150.00", 150, Decimal("150")):
        fake = FakeSefin(resp=_ok())
        assert _emitir(emissor, monkeypatch, fake, valor=valor).emitida


@pytest.mark.parametrize("valor", [0, "0,00", -5, "abc"])
def test_emitir_valor_invalido_para_antes_da_rede(emissor, monkeypatch, valor):
    fake = FakeSefin(resp=_ok())
    with pytest.raises(ConfigError):
        _emitir(emissor, monkeypatch, fake, valor=valor)
    assert fake.verificados == [] and fake.emitiu is None


def test_ja_emitida_mesma_nota_recupera_xml_e_avanca_contador(emissor, monkeypatch):
    fake = FakeSefin(existentes={1: (CHAVE, nfse_xml())})
    nota = _emitir(emissor, monkeypatch, fake)
    assert nota.status == "ja_emitida" and nota.emitida
    assert nota.chave_acesso == CHAVE and nota.numero_nfse == "147"
    assert nota.nfse_xml and "<vServ>150.00</vServ>" in nota.nfse_xml   # dá para gerar o DANFSe
    assert fake.emitiu is None                 # NÃO reemitiu
    assert _contador(emissor) == "2"


def test_ja_emitida_nao_trava_o_contador(emissor, monkeypatch):
    """O defeito da 1.1.0: resposta perdida → toda emissão seguinte voltava 'já emitida'."""
    fake = FakeSefin(existentes={1: (CHAVE, nfse_xml())}, resp=_ok("33NOVA"))
    assert _emitir(emissor, monkeypatch, fake).status == "ja_emitida"
    nova = _emitir(emissor, monkeypatch, fake, valor=Decimal("99.90"))
    assert nova.status == "ok" and nova.chave_acesso == "33NOVA"
    assert fake.emitiu == 2 and _contador(emissor) == "3"


def test_ja_emitida_sem_xml_conta_como_feita(emissor, monkeypatch):
    """Sem o XML não dá para conferir se é a mesma nota: o ambíguo conta como feito."""
    fake = FakeSefin(existentes={1: (CHAVE, None)}, falha_xml=True)
    nota = _emitir(emissor, monkeypatch, fake)
    assert nota.status == "ja_emitida" and nota.emitida and nota.nfse_xml is None
    assert nota.numero_nfse == "147"           # da chave
    assert fake.emitiu is None and _contador(emissor) == "2"


def test_contador_atrasado_pula_numero_de_outra_nota(emissor, monkeypatch):
    outra = nfse_xml(valor="80.00", chave=CHAVE[:-1] + "1")
    fake = FakeSefin(existentes={1: (CHAVE[:-1] + "1", outra)}, resp=_ok())
    nota = _emitir(emissor, monkeypatch, fake)
    assert nota.status == "ok" and fake.emitiu == 2      # pulou o nDPS 1, que é de outra nota
    assert _contador(emissor) == "3"


def test_contador_muito_atrasado_para_com_mensagem(emissor, monkeypatch):
    outras = {n: (f"{n:050d}", nfse_xml(valor="1.00")) for n in range(1, 30)}
    fake = FakeSefin(existentes=outras, resp=_ok())
    with pytest.raises(ConfigError, match="contador"):
        _emitir(emissor, monkeypatch, fake)
    assert fake.emitiu is None


def test_numero_explicito_nao_mexe_no_contador(emissor, monkeypatch):
    """Quem passa o nDPS controla a numeração — a lib só recupera a nota."""
    fake = FakeSefin(existentes={7: (CHAVE, nfse_xml(valor="80.00"))})
    nota = _emitir(emissor, monkeypatch, fake, numero="7")
    assert nota.status == "ja_emitida" and nota.chave_acesso == CHAVE and nota.nfse_xml
    assert fake.emitiu is None and _contador(emissor) is None


def test_emitir_erro_nao_incrementa(emissor, monkeypatch):
    erros = [{"codigo": "E0312", "descricao": "não administrado", "complemento": None},
             {"codigo": "E0712", "descricao": "indTotTrib", "complemento": None}]
    fake = FakeSefin(resp=RespostaSefin(ok=False, erro_codigo="E0312", erros=erros,
                                        erro_msg="não administrado | [E0712] indTotTrib"))
    nota = _emitir(emissor, monkeypatch, fake)
    assert nota.status == "erro" and not nota.emitida
    assert nota.erro_msg.startswith("[E0312]") and "[E0712]" in nota.erro_msg
    assert [e["codigo"] for e in nota.erros] == ["E0312", "E0712"]
    assert _contador(emissor) is None


# ── mesma_nota ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("xml, valor, tomador, esperado", [
    (nfse_xml(), Decimal("150"), TOMADOR, True),
    (nfse_xml(), 150.0, {"cpf_cnpj": "111.444.777-35"}, True),
    (nfse_xml(valor="150.01"), Decimal("150"), TOMADOR, False),
    (nfse_xml(doc="52998224725"), Decimal("150"), TOMADOR, False),
    (nfse_xml(doc=None), Decimal("150"), None, True),          # consumidor final
    (nfse_xml(doc=None), Decimal("150"), TOMADOR, False),
    (None, Decimal("150"), TOMADOR, None),
    ("<quebrado", Decimal("150"), TOMADOR, None),
])
def test_mesma_nota(xml, valor, tomador, esperado):
    assert mesma_nota(xml, valor, tomador) is esperado


CNPJ_TOMADOR = "11222333000181"


def _xml_toma(tag, doc, valor="150.00"):
    return (f'<NFSe xmlns="http://www.sped.fazenda.gov.br/nfse"><infNFSe Id="NFS{CHAVE}">'
            f"<DPS><infDPS><toma><{tag}>{doc}</{tag}></toma><valores><vServPrest>"
            f"<vServ>{valor}</vServ></vServPrest></valores></infDPS></DPS></infNFSe></NFSe>")


@pytest.mark.parametrize("xml, tomador, esperado", [
    # o tomador lido como a DPS o escreve: `cpf` e `cnpj` também (até a 1.3.1 davam False)
    (nfse_xml(), {"cpf": "111.444.777-35"}, True),
    (_xml_toma("CNPJ", CNPJ_TOMADOR), {"cnpj": "11.222.333/0001-81"}, True),
    (_xml_toma("CNPJ", CNPJ_TOMADOR), {"cnpj": "52.998.224/0001-00"}, False),
    # `documento` não vai à DPS (sai sem <toma>): comparar com ele dava False à própria nota
    (nfse_xml(doc=None), {"documento": CPF_TOMADOR}, True),
    # NIF (§22, 1.9.0): a DPS monta <toma><NIF>, então a nota sem tomador não é a dele…
    (nfse_xml(doc=None), {"nif": "3101234567"}, False),
    (_xml_toma("NIF", "3101234567"), {"nif": "3101234567", "nome": "X"}, True),
    # …e uma NFS-e com tomador do exterior não é a nota sem tomador
    (_xml_toma("NIF", "3101234567"), None, False),
    (_xml_toma("NIF", "3101234567"), TOMADOR, False),
])
def test_mesma_nota_le_o_tomador_como_a_dps(xml, tomador, esperado):
    assert mesma_nota(xml, Decimal("150"), tomador) is esperado


@pytest.mark.parametrize("tomador", [
    TOMADOR,
    {"cpf": CPF_TOMADOR, "nome": "Fulano"},
    {"cnpj": CNPJ_TOMADOR, "nome": "Empresa"},
    {"cpf_cnpj": "11.222.333/0001-81", "nome": "Empresa"},
    {"documento": CPF_TOMADOR, "nome": "Fulano"},
    {"nif": "3101234567", "nome": "Abroad Inc"},
    None,
])
def test_a_dps_montada_e_a_mesma_nota_dela(config_dict, tomador):
    """A propriedade que importa: a nota que a lib monta, achada de volta na SEFIN, é a
    nota pedida — qualquer que seja a chave em que o tomador veio."""
    from pynfsenacional import dps
    xml = dps.montar_dps(ClienteConfig.from_dict(config_dict), numero="1",
                         valor=Decimal("150"), descricao="x", tomador=tomador,
                         ambiente="homologacao")
    assert mesma_nota(xml, Decimal("150.00"), tomador) is True
    assert mesma_nota(xml, Decimal("150.01"), tomador) is False


def test_ja_emitida_tomador_em_cnpj_recupera_e_nao_duplica(emissor, monkeypatch):
    """Até a 1.3.1, o tomador em `cnpj` fazia a própria nota achada parecer OUTRA: o contador
    pulava o número e a nota era enviada de novo."""
    fake = FakeSefin(existentes={1: (CHAVE, _xml_toma("CNPJ", CNPJ_TOMADOR))}, resp=_ok())
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    nota = emissor.emitir(valor=Decimal("150.00"), descricao="Servico de teste",
                          tomador={"cnpj": CNPJ_TOMADOR, "nome": "Empresa"})
    assert nota.status == "ja_emitida" and nota.chave_acesso == CHAVE
    assert fake.emitiu is None and _contador(emissor) == "2"


# ── consultar ────────────────────────────────────────────────────────────────
def test_consultar(emissor, monkeypatch):
    fake = FakeSefin(existentes={1: (CHAVE, nfse_xml())})
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    nota = emissor.consultar("NFS" + CHAVE)
    assert nota.chave_acesso == CHAVE and nota.numero_nfse == "147" and nota.nfse_xml
    assert emissor.consultar("9" * 50) is None


# ── cancelar ─────────────────────────────────────────────────────────────────
JUST = "Erro na emissão da nota fiscal"


@pytest.mark.parametrize("modo, tipo, cancelada", [("direto", "101101", True),
                                                    ("analise", "101103", False)])
def test_cancelar(emissor, monkeypatch, modo, tipo, cancelada):
    fake = FakeSefin(evento=RespostaEvento(ok=True, evento_xml="<evento/>"))
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    r = emissor.cancelar("NFS" + CHAVE, justificativa=JUST, modo=modo)
    assert r.ok and r.cancelada is cancelada and r.chave_acesso == CHAVE
    chave, xml = fake.evento_enviado
    assert chave == CHAVE
    raiz = etree.fromstring(xml.encode())
    inf = raiz.find("{*}infPedReg")
    assert inf.get("Id") == f"PRE{CHAVE}{tipo}"
    assert inf.find("{*}CNPJAutor").text == "11222333000181"
    assert inf.find("{*}tpAmb").text == "2"
    assert raiz[-1].tag.endswith("Signature")      # assinado, depois do infPedReg


def test_cancelar_recusado(emissor, monkeypatch):
    fake = FakeSefin(evento=RespostaEvento(ok=False, erro_codigo="E0823", erro_msg="acima"))
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    r = emissor.cancelar(CHAVE, justificativa=JUST)
    assert not r.ok and not r.cancelada and r.erro_msg == "[E0823] acima"


@pytest.mark.parametrize("kw", [{"justificativa": "curta"}, {"justificativa": JUST, "motivo": 3},
                                {"justificativa": JUST, "modo": "xpto"}])
def test_cancelar_pedido_invalido_nao_toca_a_rede(emissor, monkeypatch, kw):
    fake = FakeSefin()
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    with pytest.raises(ConfigError):
        emissor.cancelar(CHAVE, **kw)
    assert fake.evento_enviado is None


# ── cancelar: E0840, ambíguo, prazo, chave de outro emitente ─────────────────
def test_cancelar_e0840_no_direto_e_nota_ja_cancelada(emissor, monkeypatch):
    """A 2ª tentativa depois de uma resposta perdida volta E0840 ("já vinculado"): a nota
    ESTÁ cancelada. Até a 1.6.0 isso saía como falha — e a nota seguia "válida" para quem
    chamou."""
    from pynfsenacional.sefin import REGISTRADO
    fake = FakeSefin(evento=RespostaEvento(
        ok=False, erro_codigo="E0840", erro_msg="já vinculado",
        erros=[{"codigo": "E0840", "descricao": "já vinculado", "complemento": None}]))
    fake.situacao_cancelamento = lambda ch: "cancelada"
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    r = emissor.cancelar(CHAVE, justificativa=JUST)
    # quem decide pelo `desfecho` não pode ler "recusado" numa nota cancelada
    assert r.ok and r.cancelada and r.ja_estava_cancelada and r.desfecho == REGISTRADO
    assert not r.ambiguo and r.erro_codigo == "E0840" and r.situacao == "cancelada"


@pytest.mark.parametrize("sit", ["em_analise", "indeferida"])
def test_cancelar_e0840_sem_evento_que_cancela_nao_e_cancelada(emissor, monkeypatch, sit):
    """☠️ Medido em homologação (06/11/2026): o e101101 de uma nota que só tem o PEDIDO DE
    ANÁLISE (e101103) também volta E0840. Ler isso como "já estava cancelada" marcaria como
    cancelada uma nota que segue válida."""
    from pynfsenacional.sefin import RECUSADO
    fake = FakeSefin(evento=RespostaEvento(
        ok=False, erro_codigo="E0840", erro_msg="já vinculado",
        erros=[{"codigo": "E0840", "descricao": "já vinculado", "complemento": None}]))
    fake.situacao_cancelamento = lambda ch: sit
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    r = emissor.cancelar(CHAVE, justificativa=JUST)
    assert not r.ok and not r.cancelada and not r.ja_estava_cancelada
    assert r.desfecho == RECUSADO and r.situacao == sit and r.erro_codigo == "E0840"


def test_cancelar_e0840_sem_evento_achado_e_ambiguo(emissor, monkeypatch):
    """☠️ Medido em produção (06/11/2026): a consulta do evento 101101 deu 404 um minuto
    depois de o cancelamento ser registrado. "Não achei" não prova que a nota segue válida."""
    fake = FakeSefin(evento=RespostaEvento(
        ok=False, erro_codigo="E0840", erro_msg="já vinculado",
        erros=[{"codigo": "E0840", "descricao": "já vinculado", "complemento": None}]))
    fake.situacao_cancelamento = lambda ch: "sem_cancelamento"
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    r = emissor.cancelar(CHAVE, justificativa=JUST)
    assert not r.ok and not r.cancelada and r.ambiguo and r.situacao == "sem_cancelamento"
    assert "NÃO SEI" in (r.erro_msg or "")


def test_cancelar_e0840_com_consulta_falhando_e_ambiguo(emissor, monkeypatch):

    def falha(ch):
        raise RuntimeError("HTTP 503")
    fake = FakeSefin(evento=RespostaEvento(
        ok=False, erro_codigo="E0840", erro_msg="já vinculado",
        erros=[{"codigo": "E0840", "descricao": "já vinculado", "complemento": None}]))
    fake.situacao_cancelamento = falha
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    r = emissor.cancelar(CHAVE, justificativa=JUST)
    assert not r.ok and not r.cancelada and r.ambiguo and r.situacao is None
    assert "NÃO SEI" in (r.erro_msg or "")


def test_cancelar_e0840_na_analise_nao_vira_cancelada(emissor, monkeypatch):
    fake = FakeSefin(evento=RespostaEvento(
        ok=False, erro_codigo="E0840", erro_msg="já vinculado",
        erros=[{"codigo": "E0840", "descricao": "já vinculado", "complemento": None}]))
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    r = emissor.cancelar(CHAVE, justificativa=JUST, modo="analise")
    assert not r.ok and not r.cancelada and not r.ja_estava_cancelada


def test_cancelar_ambiguo_nao_e_falha_nem_cancelada(emissor, monkeypatch):
    from pynfsenacional.sefin import AMBIGUO
    fake = FakeSefin(evento=RespostaEvento(ok=False, desfecho=AMBIGUO, erro_msg="timeout"))
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    r = emissor.cancelar(CHAVE, justificativa=JUST)
    assert not r.ok and not r.cancelada and r.ambiguo


def test_cancelar_leva_o_prazo_de_90s(emissor, monkeypatch):
    fake = FakeSefin(evento=RespostaEvento(ok=True, evento_xml="<e/>"))
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    emissor.cancelar(CHAVE, justificativa=JUST)
    assert fake.evento_kw == {"prazo_s": 90.0}
    emissor.cancelar(CHAVE, justificativa=JUST, prazo_s=None)
    assert fake.evento_kw == {}


def test_cancelar_chave_de_outro_prestador_nao_toca_a_rede(emissor, monkeypatch):
    fake = FakeSefin()
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    outra = CHAVE[:9] + "99888777000166" + CHAVE[23:]
    with pytest.raises(ConfigError, match="outro emitente"):
        emissor.cancelar(outra, justificativa=JUST)
    assert fake.evento_enviado is None


def test_cancelar_por_procuracao_desliga_a_conferencia_do_emitente(emissor, monkeypatch):
    """A recusa da chave alheia é o padrão; quem pede por procuração (autor ≠ emitente)
    desliga pelo Emissor, como já podia no `montar_cancelamento`."""
    fake = FakeSefin(evento=RespostaEvento(ok=True, evento_xml="<e/>"))
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    outra = CHAVE[:9] + "99888777000166" + CHAVE[23:]
    r = emissor.cancelar(outra, justificativa=JUST, conferir_emitente=False)
    assert r.ok and fake.evento_enviado is not None


# ── parametrização pelo Emissor ──────────────────────────────────────────────
class FakeParam:
    def __init__(self):
        self.chamadas = []

    def parametros_convenio(self, mun):
        self.chamadas.append(("convenio", mun))
        return {"aderenteAmbienteNacional": 1}

    def aliquotas(self, mun, serv, competencia):
        self.chamadas.append(("aliquota", mun, serv, competencia))
        return [{"Aliq": 2.0}]


def test_consultar_convenio_usa_o_municipio_do_prestador_ou_o_pedido(emissor, monkeypatch):
    fake = FakeParam()
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    assert emissor.consultar_convenio() == {"aderenteAmbienteNacional": 1}
    emissor.consultar_convenio("3550308")
    assert fake.chamadas == [("convenio", "3304557"), ("convenio", "3550308")]


def test_consultar_aliquota_repassa_codigo_competencia_e_municipio(emissor, monkeypatch):
    fake = FakeParam()
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    assert emissor.consultar_aliquota("07.11.01.000", "2026-11-01") == [{"Aliq": 2.0}]
    emissor.consultar_aliquota("07.11.01.000", codigo_municipio="3550308")
    assert fake.chamadas == [("aliquota", "3304557", "07.11.01.000", "2026-11-01"),
                             ("aliquota", "3550308", "07.11.01.000", None)]


# ── o .pfx legado: assinatura e mTLS com o material que o Certificado abriu ──
def test_assinatura_e_mtls_recebem_os_bytes_do_certificado(emissor, monkeypatch):
    from pynfsenacional import emissor as mod
    from pynfsenacional.certificado import Certificado
    esperado = Certificado(emissor.cfg.certificado).carregar().pkcs12_bytes()
    vistos = {}
    real = mod.assinatura.assinar_dps

    def espiao(xml, **kw):
        vistos["assinatura"] = kw
        return real(xml, **kw)

    class Cliente:
        def __init__(self, **kw):
            vistos["sefin"] = kw

    monkeypatch.setattr(mod.assinatura, "assinar_dps", espiao)
    monkeypatch.setattr(mod.sefin, "SefinClient", Cliente)
    emissor._sefin_client()
    assert vistos["sefin"]["pkcs12_data"] == esperado and "cert_pfx_path" not in vistos["sefin"]
    fake = FakeSefin(resp=_ok())
    _emitir(emissor, monkeypatch, fake)
    assert vistos["assinatura"]["pkcs12_data"] == esperado
    assert "cert_pfx_path" not in vistos["assinatura"]


# ── a v1.02 na produção: o endpoint segue a versão do leiaute (§19, 08/12/2026) ──────────────
def _emissor_prod(config_dict, pfx_teste, tmp_path, leiaute=""):
    caminho, senha = pfx_teste
    d = {**config_dict, "certificado": {"path": str(caminho), "senha": senha},
         "ambiente": "producao"}
    if leiaute:
        d["leiaute"] = leiaute
    return Emissor(ClienteConfig.from_dict(d), out_dir=tmp_path)


def _gravando_versoes(monkeypatch, emissor, fake):
    versoes = []

    def cliente(versao=None):
        versoes.append(versao)
        return fake
    monkeypatch.setattr(emissor, "_sefin_client", cliente)
    return versoes


@pytest.mark.parametrize("leiaute, versao", [("", "1.01"), ("20260209", "1.01"),
                                             ("20261208", "1.02"), ("nt009-r3", "1.02")])
def test_producao_emite_no_endpoint_da_versao_do_leiaute(config_dict, pfx_teste, tmp_path,
                                                        monkeypatch, leiaute, versao):
    em = _emissor_prod(config_dict, pfx_teste, tmp_path, leiaute)
    fake = FakeSefin(resp=_ok())
    versoes = _gravando_versoes(monkeypatch, em, fake)
    em.emitir(valor=Decimal("150.00"), descricao="Servico de teste", tomador=TOMADOR)
    assert versoes == [versao]           # idempotência e envio no MESMO endpoint
    assert fake.emitiu == 1


@pytest.mark.parametrize("leiaute, versao", [("", "1.01"), ("20261208", "1.02")])
def test_cancelar_usa_a_versao_do_leiaute_no_pedido_e_no_endpoint(
        config_dict, pfx_teste, tmp_path, monkeypatch, leiaute, versao):
    em = _emissor_prod(config_dict, pfx_teste, tmp_path, leiaute)
    fake = FakeSefin(evento=RespostaEvento(ok=True, evento_xml="<evento/>"))
    versoes = _gravando_versoes(monkeypatch, em, fake)
    assert em.cancelar(CHAVE, justificativa=JUST).ok
    assert versoes == [versao]
    assert etree.fromstring(fake.evento_enviado[1].encode()).get("versao") == versao


def test_cancelar_nota_da_outra_versao_pelo_parametro(config_dict, pfx_teste, tmp_path,
                                                     monkeypatch):
    """Config já na 1.02 e a nota é de antes (1.01): `versao=` leva o pedido ao endpoint dela."""
    em = _emissor_prod(config_dict, pfx_teste, tmp_path, "20261208")
    fake = FakeSefin(evento=RespostaEvento(ok=True, evento_xml="<evento/>"))
    versoes = _gravando_versoes(monkeypatch, em, fake)
    assert em.cancelar(CHAVE, justificativa=JUST, versao="1.01").ok
    assert versoes == ["1.01"]
    assert etree.fromstring(fake.evento_enviado[1].encode()).get("versao") == "1.01"


def test_leiaute_nt009_r3_gravado_vira_o_20261208(emissor):
    (emissor.out_dir / "leiaute_homologacao.txt").write_text("nt009-r3")
    assert emissor._leiaute() == "20261208"


@pytest.mark.parametrize("pedida, esperada", [
    ("2026-11-30", "2026-11-30"),
    (date(2026, 11, 30), "2026-11-30"),
    (datetime(2026, 11, 30, 23, 59), "2026-11-30"),
    (datetime(2026, 12, 1, 1, 0, tzinfo=timezone.utc), "2026-11-30"),   # 30/11, 22h em Brasília
    (None, "2026-12-01"),
])
def test_emitir_leva_a_competencia_pedida(emissor, monkeypatch, pedida, esperada):
    """A nota de novembro emitida em 1º/12: o dCompet é o pedido; sem pedido, o de hoje."""
    monkeypatch.setattr(relogio, "agora", lambda: datetime(2026, 12, 1, 9, 0))
    enviados = []

    class Espiao(FakeSefin):
        def emitir(self, xml):
            enviados.append(xml)
            return super().emitir(xml)

    assert _emitir(emissor, monkeypatch, Espiao(resp=_ok()), competencia=pedida).emitida
    assert etree.fromstring(enviados[0].encode()).findtext(".//{*}dCompet") == esperada


@pytest.mark.parametrize("pedida", ["2026-12-02", "30/11/2026", "2026-02-30", "", 20261130])
def test_emitir_competencia_invalida_para_antes_da_rede(emissor, monkeypatch, pedida):
    monkeypatch.setattr(relogio, "agora", lambda: datetime(2026, 12, 1, 9, 0))
    fake = FakeSefin(resp=_ok())
    with pytest.raises(ConfigError, match="competência"):
        _emitir(emissor, monkeypatch, fake, competencia=pedida)
    assert fake.verificados == [] and fake.emitiu is None


def _mensalidade(competencia):
    return nfse_xml().replace("<toma>", f"<dCompet>{competencia}</dCompet><toma>", 1)


@pytest.mark.parametrize("pedida, emitiu", [
    ("2026-12-01", 2),       # outra competência = outra nota: pula o número e emite
    ("2026-11-30", None),    # a mesma: recupera
    (None, None),            # sem competência, como sempre: valor + tomador
])
def test_idempotencia_compara_a_competencia_informada(emissor, monkeypatch, pedida, emitiu):
    """Mesmo valor e tomador em novembro e dezembro: a resposta perdida da 1ª não pode fazer a
    2ª voltar como `ja_emitida`."""
    monkeypatch.setattr(relogio, "agora", lambda: datetime(2026, 12, 1, 9, 0))
    fake = FakeSefin(existentes={1: (CHAVE, _mensalidade("2026-11-30"))}, resp=_ok())
    nota = _emitir(emissor, monkeypatch, fake, competencia=pedida)
    assert fake.emitiu == emitiu
    assert nota.status == ("ok" if emitiu else "ja_emitida")


@pytest.mark.parametrize("competencia, esperado", [
    ("2026-11-30", True),
    (date(2026, 11, 30), True),         # até a 1.13.0 dava False: "a nota não saiu"
    (datetime(2026, 12, 1, 1, 0, tzinfo=timezone.utc), True),
    (None, True),
    (date(2026, 12, 1), False),
    ("2026-12-01", False),
])
def test_mesma_nota_aceita_os_formatos_do_emitir(competencia, esperado):
    xml = _mensalidade("2026-11-30")
    assert mesma_nota(xml, Decimal("150"), TOMADOR, competencia) is esperado


@pytest.mark.parametrize("competencia", ["30/11/2026", "", 20261130])
def test_mesma_nota_com_competencia_malformada_nao_responde_false(competencia):
    with pytest.raises(ValueError, match="competência"):
        mesma_nota(_mensalidade("2026-11-30"), Decimal("150"), TOMADOR, competencia)
