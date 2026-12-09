"""A v1.02 em produção (NT 009, Releases 1–3, 08/12/2026): endpoints NOVOS (§19).

O swagger de https://sefin.nfse.gov.br/v2 é o de /SefinNacional com outra `basePath` (conferido em
09/12/2026); cada endpoint só aceita a sua versão. Na homologação a 1.02 ficou no de sempre.
"""

from __future__ import annotations

import pytest

from pynfsenacional import imovel
from pynfsenacional.config import (
    LEIAUTE_NT009_R3,
    LEIAUTE_PRODUCAO,
    LEIAUTE_V102,
    ClienteConfig,
    normalizar_leiaute,
    versao_do_leiaute,
)
from pynfsenacional.sefin import ENDPOINTS_MUNICIPIO, resolver_endpoint


def test_o_endpoint_da_producao_segue_a_versao():
    assert resolver_endpoint("producao") == "https://sefin.nfse.gov.br/SefinNacional"
    assert resolver_endpoint("producao", versao="1.01") == "https://sefin.nfse.gov.br/SefinNacional"
    assert resolver_endpoint("producao", versao="1.02") == "https://sefin.nfse.gov.br/v2"


def test_na_homologacao_a_1_02_fica_no_endpoint_de_sempre():
    base = "https://sefin.producaorestrita.nfse.gov.br/SefinNacional"
    assert resolver_endpoint("homologacao", versao="1.02") == base
    assert resolver_endpoint("homologacao") == base


def test_o_endpoint_do_municipio_ganha_da_versao():
    mun = next(iter(ENDPOINTS_MUNICIPIO))
    assert resolver_endpoint("producao", mun, "1.02") == ENDPOINTS_MUNICIPIO[mun]["producao"]


def test_versao_desconhecida_e_recusada():
    with pytest.raises(ValueError):
        resolver_endpoint("producao", versao="2.00")


def test_o_leiaute_da_v1_02_tem_a_data_do_pacote_oficial():
    assert LEIAUTE_NT009_R3 == LEIAUTE_V102 == "20261208"
    assert versao_do_leiaute(LEIAUTE_V102) == "1.02"
    assert versao_do_leiaute(LEIAUTE_PRODUCAO) == "1.01"


def test_o_nome_velho_nt009_r3_segue_aceito(config_dict):
    assert normalizar_leiaute("nt009-r3") == "20261208"
    assert normalizar_leiaute(" 20260209 ") == "20260209"
    assert ClienteConfig.from_dict({**config_dict, "leiaute": "nt009-r3"}).leiaute == "20261208"
    cfg = ClienteConfig.from_dict(config_dict)
    assert ClienteConfig(**{**cfg.__dict__, "leiaute": "nt009-r3"}).validar() == cfg.validar()


def test_o_teto_de_ajustes_da_locacao_cai_para_10_na_v1_02():
    """O esquema oficial 20261208 baixou o gAjusteBCLocImoveis de 1000 para 10 por unidade."""
    assert imovel.max_ajustes(LEIAUTE_V102) == 10
    assert imovel.max_ajustes(LEIAUTE_PRODUCAO) == 1000
