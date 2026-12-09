"""A virada de leiaute (§19): o SEFIN troca de pacote do XSD antes da lib.

A produção aplica o pacote de 09/02/2026 (os endpoints v1.01 seguem nele; a NT 009 entra em
produção em 07/12/2026 em endpoints NOVOS); a homologação aplica o do Release 2 da NT 009
(20261124) desde 24/11/2026, depois do Release 1 (20261020). Quando o ambiente troca de pacote,
a DPS no leiaute velho volta E1235 citando o `finNFSe` ou o `indDest`. A lib manda a MESMA DPS
de novo no outro leiaute (recusa de esquema não cria nota) e guarda o que passou no `out_dir`.

O SEFIN de mentira daqui valida contra o XSD OFICIAL do pacote que aplica (`tests/xsd/`): a
recusa que a lib lê é a mensagem do validador, não uma frase escrita à mão.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from conftest import dps_xsd
from lxml import etree

from pynfsenacional import ClienteConfig, Emissor
from pynfsenacional.config import (
    LEIAUTE_NT009,
    LEIAUTE_NT009_R2,
    LEIAUTE_NT009_R3,
    LEIAUTE_NT009_SN,
    LEIAUTE_PRODUCAO,
    leiaute_recusado,
    outro_leiaute,
)
from pynfsenacional.sefin import RespostaSefin

TOMADOR = {"cpf_cnpj": "11144477735", "nome": "Fulano de Tal"}
# As duas mensagens medidas em homologação (31/10/2026), uma para cada sentido.
MSG_ANTIGO_NO_NOVO = ("[E1235] Falha no esquema XML: The element 'infDPS' has invalid child "
                      "element 'cLocEmi'. List of possible elements expected: "
                      "'cMotivoEmisTI, finNFSe'.")
MSG_NOVO_NO_ANTIGO = "[E1235] Falha no esquema XML: invalid child element 'finNFSe'"
# Release 1 × Release 2 (o indDest sobe para o infDPS), como o validador dos XSDs oficiais as dá.
MSG_R1_NO_R2 = ("[E1235] Falha no esquema XML: Element 'serv': This element is not expected. "
                "Expected is ( indDest ).")
MSG_R2_NO_R1 = ("[E1235] Falha no esquema XML: Element 'indDest': This element is not "
                "expected. Expected is one of ( interm, serv ).")
# A versão do leiaute (07/12/2026): a homologação passou a exigir versao="1.02" no MESMO
# endpoint. A 1ª é a mensagem medida no SEFIN; a 2ª, a do libxml2 com o XSD do pacote.
MSG_VERSAO_SEFIN = ("[E1235] Falha no esquema XML: The 'versao' attribute is invalid - The value "
                    "'1.01' is invalid according to its datatype "
                    "'http://www.sped.fazenda.gov.br/nfse:TVerNFSe' - The Pattern constraint "
                    "failed.")
MSG_VERSAO_LIBXML = ("[E1235] Falha no esquema XML: Element 'DPS', attribute 'versao': [facet "
                     "'pattern'] The value '1.02' is not accepted by the pattern '1\\.00|1\\.01'.")

XSD = Path(__file__).parent / "xsd"
_ESQUEMAS: dict[str, etree.XMLSchema] = {}


def _esquema(leiaute: str) -> etree.XMLSchema:
    if leiaute not in _ESQUEMAS:
        _ESQUEMAS[leiaute] = etree.XMLSchema(etree.parse(dps_xsd(XSD / leiaute)))
    return _ESQUEMAS[leiaute]


def leiaute_da_dps(inf: etree._Element) -> str:
    """De que pacote é a DPS: sem `finNFSe` no infDPS, produção; com ele e com o `indDest` no
    infDPS, Release 2 (ou o nt009-r3, se a raiz diz `versao="1.02"`); só com o `finNFSe`,
    Release 1."""
    if inf.find("{*}finNFSe") is None:
        return LEIAUTE_PRODUCAO
    if inf.find("{*}indDest") is None:
        return LEIAUTE_NT009
    return LEIAUTE_NT009_R3 if inf.getparent().get("versao") == "1.02" else LEIAUTE_NT009_R2


class SefinDeUmLeiaute:
    """SEFIN que aplica UM pacote: valida a DPS contra o XSD oficial dele e, se não passar,
    devolve o E1235 com a primeira mensagem do validador (sem o namespace)."""

    def __init__(self, aplica: str, *, depois: RespostaSefin | None = None):
        self.aplica = aplica
        self.depois = depois or RespostaSefin(ok=True, chave_acesso="33OK", numero_nfse="9",
                                              nfse_xml="<NFSe/>")
        self.enviados: list[tuple[str, str]] = []      # (leiaute da DPS, Id)

    def verificar_dps(self, idd):
        return False

    def emitir(self, xml):
        raiz = etree.fromstring(xml.encode())
        inf = raiz.find("{*}infDPS")
        self.enviados.append((leiaute_da_dps(inf), inf.get("Id")))
        esquema = _esquema(self.aplica)
        if not esquema.validate(raiz):
            msg = esquema.error_log[0].message.replace(
                "{http://www.sped.fazenda.gov.br/nfse}", "")
            return RespostaSefin(ok=False, erro_codigo="E1235",
                                 erro_msg=f"Falha no esquema XML: {msg}")
        return self.depois


@pytest.fixture
def config(config_dict, pfx_teste):
    caminho, senha = pfx_teste
    config_dict["certificado"] = {"path": str(caminho), "senha": senha}
    return ClienteConfig.from_dict(config_dict)


def _emitir(emissor, monkeypatch, fake):
    monkeypatch.setattr(emissor, "_sefin_client", lambda *a, **k: fake)
    return emissor.emitir(valor=Decimal("150.00"), descricao="Servico de teste",
                          tomador=TOMADOR)


def test_reconhece_as_mensagens_medidas_e_as_do_indDest():
    for msg in (MSG_ANTIGO_NO_NOVO, MSG_NOVO_NO_ANTIGO, MSG_R1_NO_R2, MSG_R2_NO_R1,
                MSG_VERSAO_SEFIN, MSG_VERSAO_LIBXML):
        assert leiaute_recusado("E1235", msg)
    assert not leiaute_recusado("E1235", "toma incompleto (expected CAEPF, IM, xNome)")
    assert not leiaute_recusado("E0322", "finNFSe")          # outro código não é esquema
    assert not leiaute_recusado("E0322", "indDest")
    assert not leiaute_recusado("E1235", None)


@pytest.mark.parametrize("leiaute,msg,destino", [
    (LEIAUTE_PRODUCAO, MSG_ANTIGO_NO_NOVO, LEIAUTE_NT009_R3),   # produção → a homologação de hoje
    (LEIAUTE_PRODUCAO, None, LEIAUTE_NT009_R3),
    (LEIAUTE_NT009, MSG_NOVO_NO_ANTIGO, LEIAUTE_PRODUCAO),      # o finNFSe: volta à produção
    (LEIAUTE_NT009_R2, MSG_NOVO_NO_ANTIGO, LEIAUTE_PRODUCAO),
    (LEIAUTE_NT009_R2, None, LEIAUTE_PRODUCAO),
    (LEIAUTE_NT009, MSG_R1_NO_R2, LEIAUTE_NT009_R2),            # só o indDest: o outro release
    (LEIAUTE_NT009_R2, MSG_R2_NO_R1, LEIAUTE_NT009),
    (LEIAUTE_NT009_SN, MSG_R2_NO_R1, LEIAUTE_NT009),
    (LEIAUTE_NT009_R2, MSG_VERSAO_SEFIN, LEIAUTE_NT009_R3),     # a versão: 1.01 → 1.02
    (LEIAUTE_NT009, MSG_VERSAO_SEFIN, LEIAUTE_NT009_R3),
    (LEIAUTE_PRODUCAO, MSG_VERSAO_SEFIN, LEIAUTE_NT009_R3),
    (LEIAUTE_NT009_R3, MSG_VERSAO_LIBXML, LEIAUTE_PRODUCAO),    # 1.02 → o único 1.01 vivo
    (LEIAUTE_NT009_SN, MSG_VERSAO_LIBXML, LEIAUTE_PRODUCAO),
])
def test_para_onde_a_virada_vai(leiaute, msg, destino):
    assert outro_leiaute(leiaute, msg) == destino


@pytest.mark.parametrize("dps_em,aplica,msg", [
    (LEIAUTE_PRODUCAO, LEIAUTE_NT009_R2, MSG_ANTIGO_NO_NOVO),
    (LEIAUTE_NT009_R2, LEIAUTE_PRODUCAO, MSG_NOVO_NO_ANTIGO),
    (LEIAUTE_NT009, LEIAUTE_NT009_R2, MSG_R1_NO_R2),
    (LEIAUTE_NT009_R2, LEIAUTE_NT009, MSG_R2_NO_R1),
])
def test_as_mensagens_daqui_sao_as_do_xsd_oficial(config, tmp_path, monkeypatch, dps_em, aplica,
                                                  msg):
    """O controle: a recusa que o SEFIN de mentira devolve (a do XSD oficial) é reconhecida, e
    cita o mesmo elemento que a mensagem escrita neste arquivo."""
    config.leiaute = dps_em                                    # forçado: não vira
    fake = SefinDeUmLeiaute(aplica)
    nota = _emitir(Emissor(config, ambiente="homologacao", out_dir=tmp_path), monkeypatch, fake)
    assert not nota.emitida
    assert leiaute_recusado("E1235", nota.erro_msg)
    elemento = "indDest" if "indDest" in msg and "finNFSe" not in msg else "finNFSe"
    assert elemento in nota.erro_msg


def test_producao_virou_a_nota_sai_no_novo_e_o_proximo_ja_vai_direto(config, tmp_path,
                                                                      monkeypatch):
    fake = SefinDeUmLeiaute(LEIAUTE_NT009_R3)
    nota = _emitir(Emissor(config, ambiente="producao", out_dir=tmp_path), monkeypatch, fake)
    assert nota.emitida and nota.erro_msg is None
    # a MESMA DPS (mesmo Id) foi duas vezes: antigo, recusado; novo, aceito
    assert [lei for lei, _ in fake.enviados] == [LEIAUTE_PRODUCAO, LEIAUTE_NT009_R3]
    assert fake.enviados[0][1] == fake.enviados[1][1]
    assert (tmp_path / "leiaute_producao.txt").read_text() == LEIAUTE_NT009_R3

    # outra emissão (outro processo, mesmo out_dir): já sai no novo, sem a recusa
    fake2 = SefinDeUmLeiaute(LEIAUTE_NT009_R3)
    nota2 = _emitir(Emissor(config, ambiente="producao", out_dir=tmp_path), monkeypatch, fake2)
    assert nota2.emitida
    assert [lei for lei, _ in fake2.enviados] == [LEIAUTE_NT009_R3]


def test_homologacao_sai_no_nt009_r3(config, tmp_path, monkeypatch):
    fake = SefinDeUmLeiaute(LEIAUTE_NT009_R3)
    nota = _emitir(Emissor(config, ambiente="homologacao", out_dir=tmp_path), monkeypatch, fake)
    assert nota.emitida
    assert [lei for lei, _ in fake.enviados] == [LEIAUTE_NT009_R3]
    assert not (tmp_path / "leiaute_homologacao.txt").exists()


@pytest.mark.parametrize("gravado", [LEIAUTE_NT009, LEIAUTE_NT009_R2])
def test_release_1_01_gravado_vira_para_o_1_02(config, tmp_path, monkeypatch, gravado):
    """Quem gravou um pacote 1.01 da NT 009 (uma virada de antes de 07/12/2026) e a homologação
    já exige a 1.02: a recusa cita o `versao`, e a virada vai ao nt009-r3."""
    (tmp_path / "leiaute_homologacao.txt").write_text(gravado)
    fake = SefinDeUmLeiaute(LEIAUTE_NT009_R3)
    nota = _emitir(Emissor(config, ambiente="homologacao", out_dir=tmp_path), monkeypatch, fake)
    assert nota.emitida
    enviados = [lei for lei, _ in fake.enviados]
    assert enviados[-1] == LEIAUTE_NT009_R3 and len(enviados) == 2
    assert (tmp_path / "leiaute_homologacao.txt").read_text() == LEIAUTE_NT009_R3


def test_producao_que_recusar_a_1_02_volta_a_1_01(config, tmp_path, monkeypatch):
    """Gravado o nt009-r3 na produção e o SEFIN de lá ainda só aceita 1.01: volta ao de produção."""
    (tmp_path / "leiaute_producao.txt").write_text(LEIAUTE_NT009_R3)
    fake = SefinDeUmLeiaute(LEIAUTE_PRODUCAO)
    nota = _emitir(Emissor(config, ambiente="producao", out_dir=tmp_path), monkeypatch, fake)
    assert nota.emitida
    assert [lei for lei, _ in fake.enviados] == [LEIAUTE_NT009_R3, LEIAUTE_PRODUCAO]
    assert (tmp_path / "leiaute_producao.txt").read_text() == LEIAUTE_PRODUCAO


def test_release_1_gravado_vira_para_o_release_2(config, tmp_path, monkeypatch):
    """Quem gravou o Release 1 (uma virada antiga) e o ambiente já aplica o 2: a recusa cita o
    indDest, e a virada vai ao outro release — não à produção."""
    (tmp_path / "leiaute_homologacao.txt").write_text(LEIAUTE_NT009)
    fake = SefinDeUmLeiaute(LEIAUTE_NT009_R2)
    nota = _emitir(Emissor(config, ambiente="homologacao", out_dir=tmp_path), monkeypatch, fake)
    assert nota.emitida
    assert [lei for lei, _ in fake.enviados] == [LEIAUTE_NT009, LEIAUTE_NT009_R2]
    assert (tmp_path / "leiaute_homologacao.txt").read_text() == LEIAUTE_NT009_R2


def test_producao_sem_virada_nada_muda(config, tmp_path, monkeypatch):
    fake = SefinDeUmLeiaute(LEIAUTE_PRODUCAO)
    nota = _emitir(Emissor(config, ambiente="producao", out_dir=tmp_path), monkeypatch, fake)
    assert nota.emitida
    assert [lei for lei, _ in fake.enviados] == [LEIAUTE_PRODUCAO]
    assert not (tmp_path / "leiaute_producao.txt").exists()


def test_a_virada_de_volta_tambem_e_seguida(config, tmp_path, monkeypatch):
    """Gravado NT 009 e o SEFIN voltou ao antigo (recuo do governo): volta junto."""
    (tmp_path / "leiaute_producao.txt").write_text(LEIAUTE_NT009_R2)
    fake = SefinDeUmLeiaute(LEIAUTE_PRODUCAO)
    nota = _emitir(Emissor(config, ambiente="producao", out_dir=tmp_path), monkeypatch, fake)
    assert nota.emitida
    assert [lei for lei, _ in fake.enviados] == [LEIAUTE_NT009_R2, LEIAUTE_PRODUCAO]
    assert (tmp_path / "leiaute_producao.txt").read_text() == LEIAUTE_PRODUCAO


def test_recusa_de_negocio_no_novo_leiaute_ainda_prova_a_virada(config, tmp_path, monkeypatch):
    """O esquema passou e uma regra recusou a nota: o leiaute é o certo, o erro é o da regra."""
    recusa = RespostaSefin(ok=False, erro_codigo="E0312", erro_msg="regra qualquer")
    fake = SefinDeUmLeiaute(LEIAUTE_NT009_R3, depois=recusa)
    nota = _emitir(Emissor(config, ambiente="producao", out_dir=tmp_path), monkeypatch, fake)
    assert not nota.emitida and nota.erro_msg.startswith("[E0312]")
    assert (tmp_path / "leiaute_producao.txt").read_text() == LEIAUTE_NT009_R3


def test_nenhum_dos_dois_passa_nao_grava_e_nao_insiste(config, tmp_path, monkeypatch):
    class Recusa:
        enviados = 0

        def verificar_dps(self, idd):
            return False

        def emitir(self, xml):
            Recusa.enviados += 1
            return RespostaSefin(ok=False, erro_codigo="E1235",
                                 erro_msg="invalid child element 'finNFSe'")

    nota = _emitir(Emissor(config, ambiente="producao", out_dir=tmp_path), monkeypatch,
                   Recusa())
    assert not nota.emitida and nota.erro_msg.startswith("[E1235]")
    assert Recusa.enviados == 2                                  # uma virada só, não um laço
    assert not (tmp_path / "leiaute_producao.txt").exists()


def test_leiaute_forcado_na_config_nao_vira(config_dict, pfx_teste, tmp_path, monkeypatch):
    caminho, senha = pfx_teste
    config_dict["certificado"] = {"path": str(caminho), "senha": senha}
    config_dict["leiaute"] = LEIAUTE_PRODUCAO
    fake = SefinDeUmLeiaute(LEIAUTE_NT009_R2)
    nota = _emitir(Emissor(ClienteConfig.from_dict(config_dict), ambiente="producao",
                           out_dir=tmp_path), monkeypatch, fake)
    assert not nota.emitida
    assert [lei for lei, _ in fake.enviados] == [LEIAUTE_PRODUCAO]
    assert "Configure" in nota.erro_msg                          # a dica de antes segue valendo


def test_recusa_sem_ecode_ou_rede_nao_vira(config, tmp_path, monkeypatch):
    """Resposta que não veio (rede): pode ter virado nota — nunca reenviar no outro leiaute."""
    class SemResposta:
        enviados = 0

        def verificar_dps(self, idd):
            return False

        def emitir(self, xml):
            SemResposta.enviados += 1
            return RespostaSefin(ok=False, erro_msg="timeout")

    _emitir(Emissor(config, ambiente="producao", out_dir=tmp_path), monkeypatch, SemResposta())
    assert SemResposta.enviados == 1
