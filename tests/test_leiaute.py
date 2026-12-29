"""Os leiautes do XSD da DPS (§19): cada DPS que a lib monta, contra o esquema OFICIAL.

O SEFIN de produção aplica o pacote de 09/02/2026; a homologação (produção restrita) aplicou o de
20/10/2026 (Release 1 da NT 009) de 31/10 a 24/11/2026 e o de 24/11/2026 (Release 2) até
07/12/2026, quando passou a exigir `versao="1.02"` (o `nt009-r3`; os pacotes publicados dizem
1.01). Os esquemas estão em `tests/xsd/` (ver o README de lá). Aqui a prova é de esquema: uma
DPS que não passa no XSD é E1235 no SEFIN, sem chegar a regra de negócio nenhuma.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from conftest import CONFIG_VALIDA, dps_xsd
from lxml import etree
from test_regime_regular import REGULAR, TOMADOR_PJ

from pynfsenacional import dps
from pynfsenacional.config import (
    LEIAUTE_NT009,
    LEIAUTE_NT009_R2,
    LEIAUTE_NT009_R3,
    LEIAUTE_NT009_SN,
    LEIAUTE_PRODUCAO,
    LEIAUTES,
    LEIAUTES_R2,
    ClienteConfig,
    ConfigError,
    leiaute_do_ambiente,
)
from pynfsenacional.emissor import Emissor, _dica_leiaute

NS = "http://www.sped.fazenda.gov.br/nfse"
XSD = Path(__file__).parent / "xsd"
_ESQUEMAS: dict[str, etree.XMLSchema] = {}


def _esquema(leiaute: str) -> etree.XMLSchema:
    if leiaute not in _ESQUEMAS:
        _ESQUEMAS[leiaute] = etree.XMLSchema(etree.parse(dps_xsd(XSD / leiaute)))
    return _ESQUEMAS[leiaute]


def _erros(xml: str, leiaute: str) -> list[str]:
    esquema = _esquema(leiaute)
    if esquema.validate(etree.fromstring(xml.encode())):
        return []
    return [e.message for e in esquema.error_log]


# ── As configs ───────────────────────────────────────────────────────────────────────────────

def _simples(**servico: Any) -> dict[str, Any]:
    d = copy.deepcopy(CONFIG_VALIDA)
    d["servico"].update(servico)
    return d


def _mei() -> dict[str, Any]:
    d = copy.deepcopy(CONFIG_VALIDA)
    d["prestador"]["regime"] = {"opSimpNac": 2, "regEspTrib": 0}
    d["servico"]["tributos"] = {"indTotTrib": 0}
    return d


def _com_im() -> dict[str, Any]:
    d = _simples(info_complementares="Sem retencao de IRRF.")
    d["prestador"]["inscricao_municipal"] = "1234567"
    return d


def _regular(**servico: Any) -> dict[str, Any]:
    d = copy.deepcopy(REGULAR)
    for k, v in servico.items():
        if k == "tributos":
            d["servico"]["tributos"] = {**d["servico"]["tributos"], **v}
        else:
            d["servico"][k] = v
    return d


# O grupo IBS/CBS no Simples: o que passa a ser obrigatório em 01/01/2027 (§8). Os códigos são os
# do Anexo VIII para "demais serviços" (01.01: NBS 1.1502.10.00, cIndOp 100301).
IBSCBS_SIMPLES = {"cIndOp": "100301", "CST": "000", "cClassTrib": "000001", "indFinal": "0"}

EVENTO_ENDERECO = {"nome": "Torneio de exemplo", "inicio": "2026-11-04", "fim": "2026-11-04",
                   "endereco": {"cep": "01310-100", "logradouro": "AVENIDA PAULISTA",
                                "numero": "1000", "complemento": "SALA 1", "bairro": "BELA VISTA"}}
EVENTO_ID = {"nome": "Campeonato de teste", "inicio": "2026-10-01", "fim": "2026-10-31",
             "id": "EVT-0001"}

CONFIGS = {
    "simples": _simples(),
    "simples_im_infocompl": _com_im(),
    "simples_ibscbs": _simples(ibscbs=IBSCBS_SIMPLES, cNBS="115021000"),
    "mei": _mei(),
    "regular_ibscbs": _regular(),
    "regular_sem_indfinal": _regular(ibscbs={"cIndOp": "050101", "CST": "000",
                                             "cClassTrib": "000001"}),
    "regular_retido": _regular(tributos={"tpRetISSQN": 2}),
    # ME/EPP com o ISS pelo Simples e ISS retido: a alíquota do município vai no tribMun (§15).
    "simples_retido_paliq": _simples(tributos={"pTotTribSN": "6.00", "tpRetISSQN": 2,
                                               "pAliq": "2.01"}),
    # Item 12 (competições esportivas): grupo Atividade/Evento, local por endereço ou por id.
    "simples_evento_endereco": _simples(cTribNac="121101", cTribMun="", evento=EVENTO_ENDERECO),
    "simples_evento_id": _simples(cTribNac="121101", cTribMun="", evento=EVENTO_ID,
                                  info_complementares="Sem retencao de IRRF."),
}
TOMADORES = {
    "sem_tomador": None,
    "cpf": {"cpf_cnpj": "11144477735", "nome": "FULANO DE TAL"},
    "pj_completo": {**TOMADOR_PJ, "fone": "11999998888", "email": "a@b.com", "im": "998877"},
}


def _com_campos_sn(d: dict[str, Any], leiaute: str) -> dict[str, Any]:
    """No leiaute nt009-sn o ME/EPP é obrigado ao regApIBSCBSSN e ao cAtvSN (§8)."""
    if leiaute == LEIAUTE_NT009_SN and d["prestador"]["regime"]["opSimpNac"] == 3:
        d["prestador"]["regime"]["regApIBSCBSSN"] = 1
        d["servico"]["cAtvSN"] = "07"
    return d


def _montar(cfg: str, tomador: str, leiaute: str, ambiente: str = "producao") -> str:
    return dps.montar_dps(
        ClienteConfig.from_dict(_com_campos_sn(copy.deepcopy(CONFIGS[cfg]), leiaute)),
        numero="12", serie="70000",
        valor="1262.90", descricao="Servico de teste", tomador=TOMADORES[tomador],
        ambiente=ambiente, dh_emi="2026-10-31T10:00:00-03:00", d_comp="2026-10-31",
        leiaute=leiaute,
    )


# ── A matriz: toda variante passa no esquema do SEU leiaute ──────────────────────────────────

@pytest.mark.parametrize("leiaute", LEIAUTES)
@pytest.mark.parametrize("tomador", sorted(TOMADORES))
@pytest.mark.parametrize("cfg", sorted(CONFIGS))
def test_dps_passa_no_xsd_oficial_do_leiaute(cfg, tomador, leiaute):
    assert _erros(_montar(cfg, tomador, leiaute), leiaute) == []


@pytest.mark.parametrize("cfg", sorted(CONFIGS))
def test_toda_config_da_matriz_e_valida(cfg):
    """A matriz só prova algo se as configs passarem no validar() — senão a DPS nunca sairia."""
    assert ClienteConfig.from_dict(copy.deepcopy(CONFIGS[cfg])).validar() == []


def test_grupo_ibscbs_sem_nbs_e_recusado_e0322():
    d = _simples(ibscbs=IBSCBS_SIMPLES)
    assert any("E0322" in p for p in ClienteConfig.from_dict(d).validar())


@pytest.mark.parametrize("cfg", ["simples", "mei", "regular_ibscbs"])
def test_cada_leiaute_e_recusado_pelo_esquema_do_outro(cfg):
    """O controle negativo: se passassem nos esquemas uns dos outros, a troca não provaria nada."""
    for nt009 in (LEIAUTE_NT009, LEIAUTE_NT009_R2):
        assert any("finNFSe" in e for e in _erros(_montar(cfg, "cpf", nt009), LEIAUTE_PRODUCAO))
        assert any("cLocEmi" in e for e in _erros(_montar(cfg, "cpf", LEIAUTE_PRODUCAO), nt009))
    # Release 1 × Release 2: o indDest no infDPS (§19).
    assert any("indDest" in e for e in _erros(_montar(cfg, "cpf", LEIAUTE_NT009),
                                              LEIAUTE_NT009_R2))
    assert any("indDest" in e for e in _erros(_montar(cfg, "cpf", LEIAUTE_NT009_R2),
                                              LEIAUTE_NT009))


@pytest.mark.parametrize("leiaute,versao", [
    (LEIAUTE_PRODUCAO, "1.01"), (LEIAUTE_NT009, "1.01"), (LEIAUTE_NT009_R2, "1.01"),
    (LEIAUTE_NT009_R3, "1.02"), (LEIAUTE_NT009_SN, "1.02"),
])
def test_a_versao_da_dps_e_a_do_leiaute(leiaute, versao):
    """07/12/2026: a homologação recusa versao="1.01" (E1235 TVerNFSe) e aceita a mesma DPS do
    Release 2 com 1.02. A versão fica na raiz, fora do infDPS assinado."""
    raiz = etree.fromstring(_montar("simples", "cpf", leiaute).encode())
    assert raiz.get("versao") == versao


@pytest.mark.parametrize("cfg", ["simples", "mei", "regular_ibscbs"])
def test_r2_e_r3_so_diferem_na_versao(cfg):
    """O nt009-r3 é o Release 2 com versao="1.02": o infDPS é o mesmo, e cada esquema recusa a
    versão do outro (o controle negativo da virada por versão)."""
    r2, r3 = _montar(cfg, "cpf", LEIAUTE_NT009_R2), _montar(cfg, "cpf", LEIAUTE_NT009_R3)
    assert r2.replace('versao="1.01"', 'versao="1.02"', 1) == r3
    assert any("versao" in e for e in _erros(r2, LEIAUTE_NT009_R3))
    assert any("versao" in e for e in _erros(r3, LEIAUTE_NT009_R2))


# ── O que muda na NT 009 ─────────────────────────────────────────────────────────────────────

def _inf(xml: str) -> etree._Element:
    inf = etree.fromstring(xml.encode()).find(f"{{{NS}}}infDPS")
    assert inf is not None
    return inf


def _nomes(el: etree._Element | None) -> list[str]:
    assert el is not None
    return [etree.QName(c).localname for c in el]


def _achar(inf: etree._Element, caminho: str) -> etree._Element | None:
    return inf.find("/".join(f"{{{NS}}}{p}" for p in caminho.split("/")))


@pytest.mark.parametrize("leiaute", [LEIAUTE_NT009, LEIAUTE_NT009_R2])
def test_nt009_finnfse_vai_para_o_infdps_mesmo_sem_o_grupo(leiaute):
    inf = _inf(_montar("simples", "cpf", leiaute))
    nomes = _nomes(inf)
    assert nomes[nomes.index("tpEmit") + 1] == "finNFSe"
    assert nomes[nomes.index("finNFSe") + 1] == "cLocEmi"
    assert _achar(inf, "finNFSe").text == "0"
    assert "IBSCBS" not in nomes


@pytest.mark.parametrize("leiaute", LEIAUTES_R2)
@pytest.mark.parametrize("cfg", ["simples", "mei", "regular_ibscbs", "simples_ibscbs"])
@pytest.mark.parametrize("tomador", sorted(TOMADORES))
def test_release_2_inddest_vai_para_o_infdps_em_toda_dps(cfg, tomador, leiaute):
    """Release 2 (20261124): o indDest sai do IBSCBS e é obrigatório no infDPS, logo depois do
    toma — com ou sem tomador, com ou sem o grupo IBS/CBS."""
    inf = _inf(_montar(cfg, tomador, leiaute))
    nomes = _nomes(inf)
    anterior = "toma" if TOMADORES[tomador] else "prest"
    assert nomes[nomes.index(anterior) + 1] == "indDest"
    assert nomes[nomes.index("indDest") + 1] == "serv"
    assert _achar(inf, "indDest").text == "0"
    if "IBSCBS" in nomes:
        assert "indDest" not in _nomes(_achar(inf, "IBSCBS"))


def test_release_1_segue_com_o_inddest_no_grupo():
    inf = _inf(_montar("simples", "cpf", LEIAUTE_NT009))
    assert "indDest" not in _nomes(inf)


def test_nt009_xdescserv_vai_para_depois_do_cnbs():
    inf = _inf(_montar("regular_ibscbs", "cpf", LEIAUTE_NT009))
    assert _nomes(_achar(inf, "serv/cServ")) == ["cTribNac", "cTribMun", "cNBS", "xDescServ"]
    inf = _inf(_montar("regular_ibscbs", "cpf", LEIAUTE_PRODUCAO))
    assert _nomes(_achar(inf, "serv/cServ")) == ["cTribNac", "cTribMun", "xDescServ", "cNBS"]


@pytest.mark.parametrize("leiaute,grupo", [
    (LEIAUTE_NT009, ["indFinal", "cIndOp", "indDest", "valores"]),
    (LEIAUTE_NT009_R2, ["indFinal", "cIndOp", "valores"]),
])
def test_nt009_cst_e_cclasstrib_sobem_para_trib(leiaute, grupo):
    inf = _inf(_montar("regular_ibscbs", "cpf", leiaute))
    assert _nomes(_achar(inf, "IBSCBS")) == grupo
    trib = _achar(inf, "IBSCBS/valores/trib")
    assert [(etree.QName(c).localname, c.text) for c in trib] == [
        ("CST", "000"), ("cClassTrib", "000001")]          # sem gIBSCBS (só crédito/diferimento)


def test_producao_segue_com_o_grupo_de_antes():
    inf = _inf(_montar("regular_ibscbs", "cpf", LEIAUTE_PRODUCAO))
    assert "finNFSe" not in _nomes(inf)
    assert _nomes(_achar(inf, "IBSCBS")) == ["finNFSe", "indFinal", "cIndOp", "indDest", "valores"]
    assert _nomes(_achar(inf, "IBSCBS/valores/trib/gIBSCBS")) == ["CST", "cClassTrib"]


# Exportação imune (CST 410): medido em homologação (28/12/2026, leiaute 20261208), o SEFIN
# recusa o cIndOp com E0859 — a DPS leva só o CST e o cClassTrib (§8).
IBSCBS_IMUNE = {"CST": "410", "cClassTrib": "410004"}


def _imune(leiaute: str, **ibscbs: str) -> ClienteConfig:
    d = _simples(ibscbs={**IBSCBS_IMUNE, **ibscbs}, cNBS="115021000")
    return ClienteConfig.from_dict({**_com_campos_sn(d, leiaute), "leiaute": leiaute})


@pytest.mark.parametrize("leiaute", [LEIAUTE_NT009, LEIAUTE_NT009_R2, LEIAUTE_NT009_R3,
                                     LEIAUTE_NT009_SN])
def test_cst_de_nao_tributacao_omite_o_cindop_na_nt009(leiaute):
    cfg = _imune(leiaute)
    assert cfg.validar() == []
    xml = dps.montar_dps(cfg, numero="12", serie="70000", valor="1262.90",
                         descricao="Servico de teste", tomador=TOMADORES["cpf"],
                         ambiente="producao", dh_emi="2026-10-31T10:00:00-03:00",
                         d_comp="2026-10-31", leiaute=leiaute)
    assert _erros(xml, leiaute) == []
    grupo = _nomes(_achar(_inf(xml), "IBSCBS"))
    assert "cIndOp" not in grupo
    assert grupo[-1] == "valores"


def test_cst_de_nao_tributacao_com_cindop_e_recusado_e0859():
    problemas = _imune(LEIAUTE_NT009_R3, cIndOp="100302").validar()
    assert any(p.startswith("E0859") and "omita" in p for p in problemas), problemas


def test_cst_de_nao_tributacao_no_leiaute_de_producao_leva_o_cindop():
    """No 20260209 o cIndOp é obrigatório no XSD com qualquer CST: com o 410 a DPS sai com ele,
    como sempre saiu; sem ele não há DPS possível."""
    cfg = _imune(LEIAUTE_PRODUCAO, cIndOp="100302")
    assert cfg.validar() == []
    xml = dps.montar_dps(cfg, numero="12", serie="70000", valor="1262.90",
                         descricao="Servico de teste", tomador=TOMADORES["cpf"],
                         ambiente="producao", dh_emi="2026-10-31T10:00:00-03:00",
                         d_comp="2026-10-31", leiaute=LEIAUTE_PRODUCAO)
    assert _erros(xml, LEIAUTE_PRODUCAO) == []
    assert "cIndOp" in _nomes(_achar(_inf(xml), "IBSCBS"))

    sem = _imune(LEIAUTE_PRODUCAO)
    assert any("cIndOp é obrigatório" in p and LEIAUTE_PRODUCAO in p for p in sem.validar())
    with pytest.raises(ValueError, match="cIndOp"):
        dps.montar_dps(sem, numero="12", valor="1", descricao="x", tomador=None,
                       ambiente="producao", leiaute=LEIAUTE_PRODUCAO)


@pytest.mark.parametrize("da_config, por_fora, gravado, sem_cindop_passa", [
    ("producao", None, None, False),
    ("producao", None, LEIAUTE_NT009_R3, True),        # a virada já provou o 1.02
    ("producao", "homologacao", None, True),
    ("homologacao", "producao", None, False),
])
def test_o_emissor_valida_o_cindop_pelo_leiaute_que_vai_usar(
        tmp_path, monkeypatch, da_config, por_fora, gravado, sem_cindop_passa):
    d = _simples(ibscbs=IBSCBS_IMUNE, cNBS="115021000")
    d.pop("leiaute", None)
    cfg = ClienteConfig.from_dict({**d, "ambiente": da_config})
    em = Emissor(cfg, ambiente=por_fora, out_dir=tmp_path)
    if gravado:
        (tmp_path / f"leiaute_{em.ambiente}.txt").write_text(gravado, encoding="utf-8")

    class _Passou(Exception):
        pass

    def _parou(*_a, **_k):
        raise _Passou

    monkeypatch.setattr(em, "_proximo_numero", _parou)     # a validação acabou: nada é enviado
    with pytest.raises(_Passou if sem_cindop_passa else ConfigError):
        em.emitir(valor="10.00", descricao="x", tomador=TOMADORES["cpf"])


def test_cnpj_alfanumerico_so_passa_no_esquema_da_nt009():
    """O CNPJ alfanumérico (§1 da NT 009) só existe no esquema novo; o de produção é [0-9]{14}."""
    d = copy.deepcopy(CONFIG_VALIDA)
    d["prestador"]["cnpj"] = "12ABC34501DE35"
    cfg = ClienteConfig.from_dict(d)
    xml = {lt: dps.montar_dps(cfg, numero="1", valor="1", descricao="x", tomador=None,
                              ambiente="producao", leiaute=lt)
           for lt in (LEIAUTE_PRODUCAO, LEIAUTE_NT009, LEIAUTE_NT009_R2)}
    assert _erros(xml[LEIAUTE_NT009], LEIAUTE_NT009) == []
    assert _erros(xml[LEIAUTE_NT009_R2], LEIAUTE_NT009_R2) == []
    assert _erros(xml[LEIAUTE_PRODUCAO], LEIAUTE_PRODUCAO) != []


# ── Quem escolhe o leiaute ───────────────────────────────────────────────────────────────────

def test_leiaute_padrao_e_o_do_ambiente():
    assert leiaute_do_ambiente("producao") == LEIAUTE_PRODUCAO
    assert leiaute_do_ambiente("homologacao") == LEIAUTE_NT009_R3      # desde 07/12/2026
    cfg = ClienteConfig.from_dict(copy.deepcopy(CONFIG_VALIDA))
    for ambiente in ("producao", "homologacao"):
        xml = dps.montar_dps(cfg, numero="1", valor="1", descricao="x", tomador=None,
                             ambiente=ambiente)
        assert _erros(xml, leiaute_do_ambiente(ambiente)) == []


def test_config_forca_o_leiaute():
    """A virada: quando a produção trocar de pacote antes de a lib trocar o padrão."""
    d = {**copy.deepcopy(CONFIG_VALIDA), "leiaute": LEIAUTE_NT009}
    cfg = ClienteConfig.from_dict(d)
    assert cfg.validar() == []
    xml = dps.montar_dps(cfg, numero="1", valor="1", descricao="x", tomador=None,
                         ambiente="producao")
    assert _erros(xml, LEIAUTE_NT009) == []


def test_leiaute_desconhecido_e_recusado():
    d = {**copy.deepcopy(CONFIG_VALIDA), "leiaute": "2027"}
    cfg = ClienteConfig.from_dict(d)
    assert any("leiaute inválido" in p for p in cfg.validar())
    with pytest.raises(ValueError, match="leiaute inválido"):
        dps.montar_dps(cfg, numero="1", valor="1", descricao="x", tomador=None,
                       ambiente="producao")


# ── A virada da produção: o erro diz qual leiaute configurar ─────────────────────────────────

_E1235_PROD = ("E1235", "Falha no esquema XML: The element 'infDPS' has invalid child element "
               "'cLocEmi'. List of possible elements expected: 'cMotivoEmisTI, finNFSe'.")


def test_e1235_do_finnfse_aponta_o_outro_leiaute():
    codigo, msg = _E1235_PROD
    dica = _dica_leiaute(f"[{codigo}] {msg}", codigo, LEIAUTE_PRODUCAO)
    assert dica is not None and dica.startswith("[E1235] Falha no esquema")  # o código na frente
    assert f'"leiaute": "{LEIAUTE_NT009_R3}"' in dica
    dica = _dica_leiaute("[E1235] invalid child element 'finNFSe'", "E1235", LEIAUTE_NT009)
    assert dica is not None and f'"leiaute": "{LEIAUTE_PRODUCAO}"' in dica


def test_e1235_do_inddest_aponta_o_outro_release():
    msg = "[E1235] Element 'serv': This element is not expected. Expected is ( indDest )."
    dica = _dica_leiaute(msg, "E1235", LEIAUTE_NT009)
    assert dica is not None and f'"leiaute": "{LEIAUTE_NT009_R2}"' in dica
    msg = "[E1235] Element 'indDest': This element is not expected."
    dica = _dica_leiaute(msg, "E1235", LEIAUTE_NT009_R2)
    assert dica is not None and f'"leiaute": "{LEIAUTE_NT009}"' in dica


@pytest.mark.parametrize("codigo,msg", [
    ("E1235", "[E1235] invalid child element 'IM'"),     # outro erro de esquema: sem dica
    ("E0322", "[E0322] finNFSe"),                        # outro código: sem dica
    (None, None),
])
def test_sem_dica_fora_do_caso(codigo, msg):
    assert _dica_leiaute(msg, codigo, LEIAUTE_PRODUCAO) == msg
