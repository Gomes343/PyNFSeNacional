"""Configuração do cliente/prestador — carrega o JSON descrito em
docs/conhecimento-fiscal.md §3 em dataclasses tipadas.

Duas responsabilidades:
  • **Carregar/representar** o JSON em dataclasses (`from_dict`/`from_json`), com erro
    de schema amigável (`ConfigError`) em vez de `TypeError` cru.
  • **Validar fiscalmente** (`validar`) — os E-codes que dão para pegar ANTES de tocar o
    SEFIN (cTribNac 6 díg, pTotTribSN se Simples, CNPJ/CPF mód-11…). O cTribMun é OPCIONAL
    (alguns municípios não usam desdobro — ex.: Curitiba rejeita o campo com E0315).
A montagem do XML da DPS fica em dps.py.
"""

from __future__ import annotations

import dataclasses
import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from . import documentos

_AMBIENTES = ("homologacao", "producao")

# totTrib/pTotTrib (§14): as três parcelas do percentual aproximado, na ordem do XSD, e o E-code
# de cada uma quando sai do intervalo 0–100%.
PTOTTRIB_CHAVES = ("pTotTribFed", "pTotTribEst", "pTotTribMun")
_PTOTTRIB_ECODE = {"pTotTribFed": "E0706", "pTotTribEst": "E0707", "pTotTribMun": "E0708"}
# servico.ibscbs (§8/§14): o que este montador sabe emitir. Chave fora daqui é recusada pelo
# validar() — emitir o grupo sem o que a config pediu seria nota em desconformidade, calada.
# O `indDest` mora aqui na config em todo leiaute, mas na DPS do Release 2 da NT 009 (20261124,
# §19) ele sai do grupo e vai para o infDPS, em TODA DPS (com ou sem o grupo): sem a chave, 0.
IBSCBS_CHAVES = ("finNFSe", "indFinal", "cIndOp", "indDest", "CST", "cClassTrib")
# Leiaute do XSD (§19). Os pacotes oficiais têm a mesma `versao="1.01"`, então quem diz qual vale
# é a DATA do pacote:
#   • 20260209 — o de produção (endpoints v1.01; seguem nele mesmo depois de 07/12/2026).
#   • 20261020 — Release 1 da NT 009, que a homologação aplicou de 31/10 a 24/11/2026. Hoje
#     nenhum ambiente o aplica; fica aceito por config e pela virada, para quem o gravou.
#   • 20261124 — Release 2 da NT 009, na homologação (produção restrita) desde 24/11/2026: o
#     `indDest` sobe para o infDPS (obrigatório em toda DPS) e o `comExt` é refeito.
# Sem `leiaute` na config, vale o do ambiente.
LEIAUTE_PRODUCAO = "20260209"
LEIAUTE_NT009 = "20261020"
LEIAUTE_NT009_R2 = "20261124"
# O leiaute da NT 009 COM o Simples Nacional (NT 009 §2.4, Anexo VI v1.04.02; §8 e §19): o pacote
# do Release 2 (20261124) mais o `regApIBSCBSSN` no regTrib e o `cAtvSN` no cServ. NÃO é oficial:
# os dois campos só chegam no Release 4 (anunciado para 24/12/2026). Nenhum ambiente o aplica,
# então só entra quando a config o FORÇA. Quando o pacote oficial sair, ele ganha a data do pacote
# e passa a ser o do ambiente que o aplicar.
LEIAUTE_NT009_SN = "nt009-sn"
# A v1.02 (Releases 1, 2 e 3 da NT 009; §19): a DPS do Release 2 com `versao="1.02"`. A
# homologação a aplica desde 07/12/2026 no MESMO endpoint (recusa a 1.01 com E1235 do TVerNFSe);
# a produção, desde 08/12/2026 ~20h, nos endpoints NOVOS (`sefin.ENDPOINTS_V102`), enquanto os
# v1.01 seguem no `20260209`. Pacote oficial `esquemas-xsd-v1.02-20261208` (o mesmo nos dois
# ambientes). De 07 a 09/12/2026 este leiaute se chamou `nt009-r3` (o pacote não tinha saído): o
# nome velho segue aceito na config e no arquivo da virada (`LEIAUTES_ALIAS`).
LEIAUTE_NT009_R3 = "20261208"
LEIAUTE_V102 = LEIAUTE_NT009_R3
LEIAUTES_ALIAS = {"nt009-r3": LEIAUTE_NT009_R3}
LEIAUTES = (LEIAUTE_PRODUCAO, LEIAUTE_NT009, LEIAUTE_NT009_R2, LEIAUTE_NT009_R3,
            LEIAUTE_NT009_SN)
# Os que têm a ESTRUTURA da NT 009 (finNFSe no infDPS, xDescServ no fim do cServ, CST em trib).
LEIAUTES_NT009 = (LEIAUTE_NT009, LEIAUTE_NT009_R2, LEIAUTE_NT009_R3, LEIAUTE_NT009_SN)
# Os do Release 2 (§19): indDest no infDPS, logo depois do toma, e o comExt sem o vServMoeda, com
# nFatura/vFatura/nContCambio e o nDUIMP/nDUE no lugar do nDI/nRE (§22).
LEIAUTES_R2 = (LEIAUTE_NT009_R2, LEIAUTE_NT009_R3, LEIAUTE_NT009_SN)
# Os que algum SEFIN aplicou de verdade: os únicos para onde a virada vai e os únicos que ela grava.
LEIAUTES_OFICIAIS = (LEIAUTE_PRODUCAO, LEIAUTE_NT009, LEIAUTE_NT009_R2, LEIAUTE_NT009_R3)
_LEIAUTE_DO_AMBIENTE = {"producao": LEIAUTE_PRODUCAO, "homologacao": LEIAUTE_NT009_R3}
# O atributo `versao` da raiz <DPS> (§19). Fica FORA do infDPS assinado: trocar não muda o C14N.
VERSAO_101 = "1.01"
VERSAO_102 = "1.02"
LEIAUTES_102 = (LEIAUTE_NT009_R3, LEIAUTE_NT009_SN)

# NT 009 §2.4 (Anexo VI v1.04.02): o Simples no IBS/CBS. Valem só para o ME/EPP (opSimpNac=3);
# a NT prevê também o optante pendente (opSimpNac=4), que esta lib ainda não emite.
#   regApIBSCBSSN: 1 = IBS e CBS apurados pelo SN · 2 = CBS pelo SN e IBS pelo regime regular
#                  (quem passou do sublimite) · 3 = IBS e CBS pelo regime regular
#   cAtvSN: a atividade do Simples (LC 123), só os códigos que cabem numa NFS-e
REG_AP_IBSCBS_SN = (1, 2, 3)
ATIVIDADES_SN_NFSE = ("07", "08", "09", "10", "11", "12", "13", "14", "90")


def normalizar_leiaute(leiaute: str | None) -> str:
    """O leiaute com o nome de hoje: o `nt009-r3` (07 a 09/12/2026) virou `20261208`."""
    nome = (leiaute or "").strip()
    return LEIAUTES_ALIAS.get(nome, nome)


def leiaute_do_ambiente(ambiente: str) -> str:
    """O leiaute que o SEFIN do ambiente aplica hoje (§19)."""
    return _LEIAUTE_DO_AMBIENTE.get(ambiente, LEIAUTE_PRODUCAO)


def versao_do_leiaute(leiaute: str) -> str:
    """O `versao` da raiz <DPS> no `leiaute` (§19): 1.02 no 20261208 (ex-nt009-r3) e no
    nt009-sn, 1.01 nos pacotes anteriores. Na produção é ele que escolhe o endpoint
    (`sefin.resolver_endpoint`): 1.01 → /SefinNacional, 1.02 → /v2."""
    return VERSAO_102 if normalizar_leiaute(leiaute) in LEIAUTES_102 else VERSAO_101


def versao_do_ambiente(ambiente: str) -> str:
    """O `versao` que o SEFIN do ambiente exige hoje — o do pedido de evento, que não tem leiaute
    próprio e vai ao endpoint (§19): 1.02 na homologação, 1.01 nos endpoints v1.01 da produção."""
    return versao_do_leiaute(leiaute_do_ambiente(ambiente))


def _recusa_de_versao(msg: str | None) -> bool:
    """O E1235 que recusa o atributo `versao` (07/12/2026, §19): "The 'versao' attribute is
    invalid … datatype 'TVerNFSe' - The Pattern constraint failed" (o validador do SEFIN) ou
    "attribute 'versao': [facet 'pattern']" (o libxml2, com o XSD do pacote)."""
    texto = msg or ""
    return ("TVerNFSe" in texto or "'versao' attribute" in texto
            or "attribute 'versao'" in texto)


def leiaute_recusado(codigo: str | None, msg: str | None) -> bool:
    """A recusa diz que o SEFIN aplica OUTRO pacote do XSD (§19)? É o E1235 que cita um dos
    elementos que mudam de lugar entre eles:
      • `finNFSe` — obrigatório no `infDPS` da NT 009, inexistente ali no de produção. Medido nos
        dois sentidos (homologação, 31/10/2026): leiaute antigo num SEFIN da NT 009 → "invalid
        child element 'cLocEmi' … expected 'cMotivoEmisTI, finNFSe'"; o contrário → "invalid
        child element 'finNFSe'".
      • `indDest` — no Release 2 (20261124) ele sai do grupo IBSCBS e vira obrigatório no
        `infDPS`, depois do `toma`: a DPS do Release 1 para no `serv` ("Expected is (indDest)") e
        a do Release 2 num esquema sem ele, no próprio `indDest` (conferido contra os XSDs).
      • `versao` (`TVerNFSe`) — desde 07/12/2026 a homologação só aceita a DPS em 1.02, no mesmo
        endpoint; a produção v1.01 só aceita 1.01.
    Recusa de esquema não cria nota: mandar de novo, no outro leiaute, não duplica nada."""
    texto = msg or ""
    return codigo == "E1235" and ("finNFSe" in texto or "indDest" in texto
                                  or _recusa_de_versao(texto))


def outro_leiaute(leiaute: str, msg: str | None = None) -> str:
    """O pacote para onde a virada vai quando o SEFIN recusa o `leiaute` (§19):
      • com a recusa citando o `versao` (TVerNFSe): o de outra versão — de um 1.01, o nt009-r3
        (a homologação de hoje); de um 1.02, o de produção (o único 1.01 que algum SEFIN aplica);
      • do de produção, o da homologação de hoje (nt009-r3);
      • de um da NT 009 com a recusa citando só o `indDest` (o `finNFSe` passou, então o SEFIN
        aplica a NT 009, mas o outro release): o outro release;
      • de um da NT 009 com a recusa citando o `finNFSe` (ou sem mensagem): o de produção."""
    texto = msg or ""
    if _recusa_de_versao(texto):
        return LEIAUTE_PRODUCAO if leiaute in LEIAUTES_102 else LEIAUTE_NT009_R3
    if leiaute not in LEIAUTES_NT009:
        return LEIAUTE_NT009_R3
    if "indDest" in texto and "finNFSe" not in texto:
        return LEIAUTE_NT009 if leiaute in LEIAUTES_R2 else LEIAUTE_NT009_R2
    return LEIAUTE_PRODUCAO


# CST do PIS/COFINS que dispensam o tipo de retenção (E0698): Nenhum, sem incidência, suspensão.
_CST_SEM_TPRET = ("00", "08", "09")

# CST do IBS/CBS de não tributação com que o SEFIN recusa o cIndOp (E0859, §8). Medido só com o
# 410 (imunidade e não incidência); outro CST entra aqui quando for medido.
CST_IBSCBS_SEM_CINDOP = ("410",)


def percentual(valor: Any) -> Decimal | None:
    """'11.33' / '11,33' / 3 / 0 → Decimal; vazio ou não numérico → None."""
    if valor is None or isinstance(valor, bool):
        return None
    try:
        return Decimal(str(valor).strip().replace(",", "."))
    except InvalidOperation:
        return None


class ConfigError(ValueError):
    """Config malformada (bloco ausente, campo desconhecido, tipo errado)."""


def _construir(tipo: type, dados: dict[str, Any], contexto: str,
               ignorar: tuple[str, ...] = ()) -> Any:
    """Constrói uma dataclass a partir de um dict, com erro de schema amigável.

    Campos em `ignorar` são descartados (ex.: endereço/nome do prestador, que não
    são enviados — E0128/E0121). Chave desconhecida ou faltando → `ConfigError` com
    contexto, em vez do `TypeError` cru do `**splat`.
    """
    if not isinstance(dados, dict):
        raise ConfigError(f"{contexto}: esperado objeto JSON, recebido {type(dados).__name__}")
    dados = {k: v for k, v in dados.items() if k not in ignorar}
    campos = {f.name for f in dataclasses.fields(tipo)}
    desconhecidos = set(dados) - campos
    if desconhecidos:
        raise ConfigError(
            f"{contexto}: campo(s) não reconhecido(s): {sorted(desconhecidos)}. "
            f"Válidos: {sorted(campos)}"
        )
    try:
        return tipo(**dados)
    except TypeError as e:  # campo obrigatório ausente
        raise ConfigError(f"{contexto}: {e}") from e


@dataclass
class Certificado:
    """Certificado A1 ICP-Brasil do PRÓPRIO prestador (.pfx). NUNCA versionar."""
    path: str
    senha: str


@dataclass
class Regime:
    """Regime tributário do prestador (ver §3)."""
    opSimpNac: int          # 1=Não Optante · 2=MEI · 3=Optante ME/EPP (Simples)
    regApTribSN: int = 1    # apuração do SN (se optante)
    regEspTrib: int = 0     # regime especial (0=Nenhum)
    # Regime de apuração do IBS/CBS no Simples (NT 009, §8): 1, 2 ou 3 — ver REG_AP_IBSCBS_SN.
    # Só o ME/EPP; só vai na DPS no leiaute `nt009-sn`. None = não informado.
    regApIBSCBSSN: int | None = None


@dataclass
class Prestador:
    cnpj: str               # 14 dígitos
    codigo_municipio: str   # IBGE 7 díg do emitente
    regime: Regime
    uf: str | None = None
    inscricao_municipal: str | None = None
    # A IM é OPCIONAL e quem decide se ela vai na DPS é o CNC (Cadastro Nacional de
    # Contribuintes) do município — POR CNPJ, não por cidade (§10). Tem no CNC → mandar
    # (senão E0116); não tem → deixar VAZIO/None (mandar dá E0120). Nunca preencher de
    # enfeite ("0000"): ou é recusado, ou passa e vira nota real com dado falso.
    # Nome/endereço do prestador NÃO são enviados quando ele é o emitente (E0128/E0121).


@dataclass
class Servico:
    codigo_municipio_prestacao: str   # IBGE do local da prestação
    cTribNac: str                     # 6 dígitos (LC116)
    cTribMun: str = ""                # desdobro municipal — OPCIONAL (minOccurs=0 no XSD)
    # A maioria administra o par cTribNac+cTribMun (RJ, Ubatuba), mas alguns NÃO usam desdobro e
    # REJEITAM o campo: Curitiba devolve E0315 ("não é permitido informar 000"). Nesses casos,
    # deixar VAZIO — o dps.py omite o elemento (as notas reais de Curitiba não têm cTribMun).
    descricao_padrao: str = "Serviço Prestado"
    # tributos aceitos: "pTotTribSN" (% do Simples, ME/EPP) · "indTotTrib" (MEI/Não Optante)
    # · "tribISSQN" · "tpRetISSQN" · "piscofins_cst" (CST do PIS/COFINS; default "08" =
    # Operação sem Incidência. Alguns contribuintes emitem "00" = Nenhum — o critério é o XML
    # que o próprio contribuinte já emitiu; ver §12).
    tributos: dict[str, Any] = field(default_factory=dict)  # ex.: {"pTotTribSN": "6.00"}
    # Texto livre do <infoCompl><xInfComp> (serv/infoCompl/xInfComp, 0-1, até 2000 chars).
    # NÃO é obrigatório e NÃO tem efeito fiscal: é um recado impresso no DANFSe ("Inf. Cont.:").
    # Uso típico: o prestador do Simples avisar o tomador PJ de que não há retenção de IRRF
    # (IN RFB 765/2007, art. 1º). Vazio = elemento omitido.
    info_complementares: str = ""
    # Item da NBS (serv/cServ/cNBS, 9 dígitos), depois do xDescServ. Opcional no XSD que o SEFIN
    # aplica; o portal o exige do Regime Regular e ele classifica o serviço para o IBS/CBS (§14).
    # Vazio = elemento omitido (a DPS do Simples sai como sempre saiu).
    cNBS: str = ""
    # Atividade do Simples (serv/cServ/cAtvSN, NT 009 §8): "07" a "14" ou "90" — ver
    # ATIVIDADES_SN_NFSE. Só o ME/EPP; só vai na DPS no leiaute `nt009-sn`. Vazio = não informado.
    cAtvSN: str = ""
    # Grupo IBSCBS da DPS (§8/§14) — só a CLASSIFICAÇÃO; os valores o SEFIN calcula. Chaves:
    # CST, cClassTrib (obrigatórias no bloco), cIndOp (obrigatória; nos leiautes da NT 009 fica
    # de fora com CST de não tributação: E0859), indFinal (opcional), finNFSe e indDest
    # (só "0"). Vazio = grupo omitido — o Simples dispensa o grupo até 31/12/2026.
    ibscbs: dict[str, Any] = field(default_factory=dict)
    # Grupo Atividade/Evento (serv/atvEvento, TCAtvEvento). OBRIGATÓRIO quando o cTribNac é do
    # item 12 da lista (diversões, lazer, competições esportivas…): sem ele a SEFIN devolve
    # E0390. É também o item cujo ISS vai ao LOCAL DO EVENTO (LC 116, art. 3º). Chaves:
    #   "nome"   — xNome, 1-255 (o nome/descrição do evento)
    #   "inicio" / "fim" — AAAA-MM-DD (TSData)
    #   e UM dos dois: "id" (idAtvEvt, a identificação que o município dá ao evento) OU
    #   "endereco" {cep, logradouro, numero, complemento?, bairro} — endereço NACIONAL do evento.
    # Vazio = grupo omitido (a DPS de quem não é do item 12 sai como sempre saiu).
    evento: dict[str, Any] = field(default_factory=dict)


@dataclass
class ClienteConfig:
    id: str
    nome_cliente: str
    certificado: Certificado
    prestador: Prestador
    servico: Servico
    ambiente: str = "homologacao"
    dados_nota: dict[str, Any] = field(default_factory=dict)
    # Leiaute do XSD (§19): vazio = o que o SEFIN do ambiente aplica (`leiaute_do_ambiente`).
    # Forçar um valor serve para a virada e, desde 08/12/2026, para levar a produção à v1.02:
    # `"leiaute": "20261208"` emite nos endpoints /v2 (os v1.01 seguem no padrão).
    leiaute: str = ""

    def __post_init__(self) -> None:
        self.leiaute = normalizar_leiaute(self.leiaute)

    # ── carregamento ──────────────────────────────────────────────────────────
    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ClienteConfig:
        if not isinstance(d, dict):
            raise ConfigError(f"config: esperado objeto JSON, recebido {type(d).__name__}")
        for chave in ("id", "nome_cliente", "certificado", "prestador", "servico"):
            if chave not in d:
                raise ConfigError(f"config: bloco/campo obrigatório ausente: '{chave}'")

        cert = _construir(Certificado, d["certificado"], "certificado")
        prest_raw = dict(d["prestador"])
        if "regime" not in prest_raw:
            raise ConfigError("prestador: bloco 'regime' obrigatório ausente")
        regime = _construir(Regime, prest_raw.pop("regime"), "prestador.regime")
        # endereço/telefone/email do prestador NÃO vão na DPS (E0128/E0121): descartados.
        prestador = _construir(
            Prestador, {**prest_raw, "regime": regime}, "prestador",
            ignorar=("endereco", "telefone", "email"),
        )
        servico = _construir(Servico, d["servico"], "servico")
        return cls(
            id=str(d["id"]),
            nome_cliente=d["nome_cliente"],
            certificado=cert,
            prestador=prestador,
            servico=servico,
            ambiente=d.get("ambiente", "homologacao"),
            dados_nota=d.get("dados_nota", {}),
            leiaute=normalizar_leiaute(str(d.get("leiaute") or "")),
        )

    @classmethod
    def from_json(cls, path: str | Path) -> ClienteConfig:
        raw = Path(path).read_text(encoding="utf-8")
        try:
            dados = json.loads(raw)
        except json.JSONDecodeError as e:
            raise ConfigError(
                f"{path}: JSON inválido ({e}). O config real é JSON puro — comentários "
                f"// só existem no exemplo anotado .jsonc, não num config carregável."
            ) from e
        return cls.from_dict(dados)

    # ── validação fiscal ──────────────────────────────────────────────────────
    def validar(self, leiaute: str | None = None) -> list[str]:
        """Lista os problemas fiscais (vazia = ok). Pega, ANTES do SEFIN, os E-codes
        que são determinísticos a partir da config. Ver docs/conhecimento-fiscal.md §4.

        `leiaute`: o que a DPS vai usar de fato, quando quem chama sabe (o `Emissor` sabe: o
        ambiente pode vir por fora e a virada fica gravada). None = o da config ou do ambiente.
        """
        efetivo = normalizar_leiaute(leiaute) or self.leiaute or leiaute_do_ambiente(self.ambiente)
        problemas: list[str] = []
        p, s, r = self.prestador, self.servico, self.prestador.regime

        # Prestador (emitente)
        if not documentos.cnpj_valido(p.cnpj):
            problemas.append(
                f"CNPJ do prestador inválido (14 dígitos + dígito verificador): {p.cnpj!r}"
            )
        if not (p.codigo_municipio.isdigit() and len(p.codigo_municipio) == 7):
            problemas.append(
                f"código IBGE do município do prestador deve ter 7 dígitos: {p.codigo_municipio!r}"
            )
        # IM "de enfeite" (só zeros / sem dígito) é PIOR que omitir: ou o SEFIN recusa, ou passa
        # e vira nota fiscal real com dado falso. Quem decide se a IM vai na DPS é o CNC do
        # município, POR CNPJ (E0116 × E0120) — sem IM no CNC, deixar vazio/None (§10).
        im = (p.inscricao_municipal or "").strip()
        if im and not documentos.digitos(im).strip("0"):
            problemas.append(
                f"prestador.inscricao_municipal sem dígito significativo: {im!r}. A IM é "
                f"OPCIONAL — se o CNC do município não tem IM para este CNPJ, deixe vazio/null "
                f"(informar dá E0120); nunca preencha de enfeite"
            )
        if r.opSimpNac not in (1, 2, 3):
            problemas.append(
                f"regime.opSimpNac deve ser 1 (Não Optante), 2 (MEI) ou 3 (ME/EPP); "
                f"recebido {r.opSimpNac!r}"
            )

        # Serviço / códigos de tributação
        if not (s.cTribNac.isdigit() and len(s.cTribNac) == 6):
            problemas.append(
                f"E1235: cTribNac deve ter exatamente 6 dígitos (TSCodTribNac); "
                f"recebido {s.cTribNac!r}"
            )
        # cTribMun é OPCIONAL (minOccurs=0 no XSD). NÃO validamos presença: a maioria dos
        # municípios administra a combinação cTribNac+cTribMun (e o SEFIN devolve E0312 quando falta
        # onde é exigido — a autoridade é o SEFIN), mas há municípios que NÃO usam desdobro e
        # REJEITAM o campo (Curitiba: E0315 "não é permitido informar 000"). Nesses, deixa-se
        # vazio e o dps.py omite o elemento. Faltar onde o município exige vira E0312 no envio.
        if not (s.codigo_municipio_prestacao.isdigit()
                and len(s.codigo_municipio_prestacao) == 7):
            problemas.append(
                f"código IBGE do local da prestação deve ter 7 dígitos: "
                f"{s.codigo_municipio_prestacao!r}"
            )

        # Tributos (E0712/E1235): só ME/EPP optante do Simples (opSimpNac=3) exige pTotTribSN.
        # MEI (opSimpNac=2) é ISENTO de declarar o valor aproximado dos tributos (Decreto
        # 8.264/2014) → usa totTrib/indTotTrib=0, NÃO pTotTribSN. Não Optante (1) usa indTotTrib.
        if r.opSimpNac == 3:
            ptot = s.tributos.get("pTotTribSN")
            if ptot is None or str(ptot).strip() == "":
                problemas.append(
                    "E0712/E1235: prestador é ME/EPP optante do Simples (opSimpNac=3) → "
                    "'pTotTribSN' é obrigatório em servico.tributos"
                )
            else:
                try:
                    float(str(ptot).replace(",", "."))
                except ValueError:
                    problemas.append(f"servico.tributos.pTotTribSN não é numérico: {ptot!r}")

        problemas += validar_evento(s.evento, s.cTribNac)
        problemas += self._validar_regime_regular(efetivo)
        problemas += validar_simples_ibscbs(r, s, exigir=self.leiaute == LEIAUTE_NT009_SN)

        # Ambiente
        if self.ambiente not in _AMBIENTES:
            problemas.append(
                f"ambiente inválido: {self.ambiente!r} (use 'homologacao' ou 'producao')"
            )
        if self.leiaute and self.leiaute not in LEIAUTES:
            problemas.append(
                f"leiaute inválido: {self.leiaute!r} (use {', '.join(LEIAUTES)}, ou deixe vazio "
                "para o do ambiente) — §19"
            )
        return problemas

    def _validar_regime_regular(self, leiaute: str) -> list[str]:
        """O que entrou com o Regime Regular e a retenção (§12, §14, §15): Item da NBS, tipo de
        retenção do ISSQN e do PIS/COFINS, pTotTrib e o grupo IBS/CBS. Tudo opcional — config
        sem nenhum desses campos não ganha problema novo (Simples e MEI ficam como estavam)."""
        problemas: list[str] = []
        s, r, t = self.servico, self.prestador.regime, self.servico.tributos

        nbs = (s.cNBS or "").strip()
        if nbs and len(documentos.digitos(nbs)) != 9:
            problemas.append(
                f"servico.cNBS deve ter 9 dígitos (Item da NBS, TSCodNBS); recebido {nbs!r}"
            )

        # Retenção do ISSQN (§15). 3 = pelo intermediário, que exige o grupo <interm>.
        ret = str(t.get("tpRetISSQN", 1)).strip()
        if ret not in ("1", "2", "3"):
            problemas.append(
                f"servico.tributos.tpRetISSQN deve ser 1 (não retido), 2 (retido pelo tomador) "
                f"ou 3 (retido pelo intermediário); recebido {t.get('tpRetISSQN')!r}"
            )
        elif ret == "3":
            problemas.append(
                "tpRetISSQN=3 (retido pelo intermediário) exige o grupo do intermediário "
                "(<interm>), que esta biblioteca ainda não emite"
            )
        elif ret == "2":
            if r.opSimpNac == 2:
                problemas.append("E0583: MEI não sofre retenção do ISSQN — use tpRetISSQN=1")
            if r.regEspTrib != 0:
                problemas.append(
                    "E0588: prestador com regime especial de tributação (regEspTrib≠0) não "
                    "sofre retenção do ISSQN — use tpRetISSQN=1"
                )
            if str(t.get("tribISSQN", 1)).strip() in ("2", "3", "4"):
                problemas.append(
                    "E0580: serviço imune, exportado ou sem incidência (tribISSQN 2/3/4) não "
                    "tem retenção do ISSQN — use tpRetISSQN=1"
                )
            if r.opSimpNac == 3 and r.regApTribSN == 1:
                if t.get("pAliq") in (None, ""):
                    problemas.append(
                        "E0621: ME/EPP com o ISS pelo Simples e ISS RETIDO exige a alíquota "
                        "(pAliq) na DPS: informe servico.tributos.pAliq (alíquota do "
                        "município, §15)"
                    )
        if t.get("pAliq") not in (None, ""):
            try:
                aliq = float(str(t["pAliq"]).replace(",", "."))
            except ValueError:
                problemas.append(f"servico.tributos.pAliq não é numérico: {t['pAliq']!r}")
            else:
                if r.opSimpNac == 3 and r.regApTribSN == 1 and ret != "2":
                    problemas.append(
                        "E0625: ME/EPP com o ISS pelo Simples SEM retenção não informa a "
                        "alíquota — tire servico.tributos.pAliq (§15)"
                    )
                elif r.opSimpNac == 3 and r.regApTribSN == 1 and aliq < 1.8:
                    problemas.append("E0628: pAliq abaixo do mínimo de 1,8% (§15)")
                if aliq > 5:
                    problemas.append("pAliq acima do máximo de 5% do ISS "
                                     "(LC 116/2003, art. 8º, II — §15)")

        # tribFed/piscofins (§12) — o MEI não emite tribFed (E0676), então não se aplica.
        if r.opSimpNac != 2:
            tprp = t.get("tpRetPisCofins")
            if tprp is not None and not (str(tprp).strip().isdigit()
                                         and len(str(tprp).strip()) == 1):
                problemas.append(
                    f"servico.tributos.tpRetPisCofins deve ser um dígito de 0 a 9 (NT 007); "
                    f"recebido {tprp!r}"
                )
            cst = str(t.get("piscofins_cst", "08")).strip()
            if cst not in _CST_SEM_TPRET and tprp is None:
                problemas.append(
                    f"E0698: CST do PIS/COFINS {cst!r} (diferente de 00, 08 e 09) exige "
                    f"servico.tributos.tpRetPisCofins"
                )

        # totTrib/pTotTrib (§14) — o percentual aproximado em três parcelas, só Não Optante.
        ptt = t.get("pTotTrib")
        if ptt is not None:
            if r.opSimpNac != 1:
                problemas.append(
                    "servico.tributos.pTotTrib é para o Não Optante (opSimpNac=1): o ME/EPP usa "
                    "pTotTribSN e o MEI é isento (Decreto 8.264/2014) — §3/§14"
                )
            elif not isinstance(ptt, dict) or set(ptt) != set(PTOTTRIB_CHAVES):
                recebidas = sorted(ptt) if isinstance(ptt, dict) else type(ptt).__name__
                problemas.append(
                    f"servico.tributos.pTotTrib deve ter exatamente {', '.join(PTOTTRIB_CHAVES)}; "
                    f"recebido {recebidas}"
                )
            else:
                for k in PTOTTRIB_CHAVES:
                    v = percentual(ptt[k])
                    if v is None or not (0 <= v <= 100):
                        problemas.append(
                            f"{_PTOTTRIB_ECODE[k]}: pTotTrib.{k} deve ser um percentual de 0 a "
                            f"100; recebido {ptt[k]!r}"
                        )

        # Grupo IBS/CBS (§8/§14).
        ibs = s.ibscbs
        if not isinstance(ibs, dict):
            problemas.append(f"servico.ibscbs deve ser um objeto; recebido {type(ibs).__name__}")
        elif ibs:
            desconhecidas = sorted(set(ibs) - set(IBSCBS_CHAVES))
            if desconhecidas:
                problemas.append(
                    f"servico.ibscbs: {desconhecidas} não é coberto por esta biblioteca "
                    f"(cobertos: {', '.join(IBSCBS_CHAVES)}) — §8"
                )
            for k, n in (("CST", 3), ("cClassTrib", 6)):
                cod = str(ibs.get(k) or "").strip()
                if not (cod.isdigit() and len(cod) == n):
                    problemas.append(
                        f"servico.ibscbs.{k} é obrigatório no grupo IBS/CBS, com {n} dígitos; "
                        f"recebido {ibs.get(k)!r}"
                    )
            problemas += self._validar_cindop(ibs, leiaute)
            if str(ibs.get("finNFSe", "0")).strip() != "0":
                problemas.append(
                    f"servico.ibscbs.finNFSe: o leiaute só tem 0 (NFS-e regular); "
                    f"recebido {ibs.get('finNFSe')!r}"
                )
            if "indFinal" in ibs and str(ibs["indFinal"]).strip() not in ("0", "1"):
                problemas.append(
                    f"servico.ibscbs.indFinal deve ser 0 ou 1; recebido {ibs['indFinal']!r}"
                )
            # Medido em homologação (31/10/2026, Simples com o grupo): sem o Item da NBS o SEFIN
            # recusa qualquer DPS com IBS/CBS — vale para todo regime, não só o Regular.
            if not documentos.digitos(s.cNBS):
                problemas.append(
                    "E0322: o grupo IBS/CBS exige o Item da NBS (servico.cNBS, 9 dígitos) — §8"
                )
            # indDest=1 exige o grupo <dest> — no IBSCBS até o Release 1, no infDPS desde o
            # Release 2 (§19). A lib não o monta em nenhum dos dois.
            if str(ibs.get("indDest", "0")).strip() != "0":
                problemas.append(
                    "servico.ibscbs.indDest=1 (destinatário diferente do adquirente) exige o "
                    "grupo <dest>, que esta biblioteca ainda não emite — §8"
                )
        return problemas

    def _validar_cindop(self, ibs: dict[str, Any], leiaute: str) -> list[str]:
        """O `cIndOp` do grupo IBS/CBS (§8). Nos leiautes da NT 009, com CST de não tributação
        (`CST_IBSCBS_SEM_CINDOP`), o SEFIN o recusa (E0859) e ele fica de fora. No de produção
        (20260209) ele é obrigatório no XSD com qualquer CST, e a DPS sai com ele."""
        cod = str(ibs.get("cIndOp") or "").strip()
        sem_cindop = str(ibs.get("CST") or "").strip() in CST_IBSCBS_SEM_CINDOP
        if sem_cindop and leiaute in LEIAUTES_NT009:
            return [
                f"E0859: com o CST {ibs.get('CST')} (não tributação) o SEFIN recusa o cIndOp "
                f"no leiaute {leiaute}; omita servico.ibscbs.cIndOp — §8"
            ] if cod else []
        if not (cod.isdigit() and len(cod) == 6):
            return [
                "servico.ibscbs.cIndOp é obrigatório no grupo IBS/CBS"
                + (f" do leiaute {leiaute}, também com o CST {ibs.get('CST')} (só os da NT 009 "
                   "o dispensam, §8)" if sem_cindop else "")
                + f", com 6 dígitos; recebido {ibs.get('cIndOp')!r}"
            ]
        return []


def atividade_sn(valor: Any) -> str:
    """O `cAtvSN` como a DPS o escreve: 2 dígitos ("7" → "07"); "" quando não informado."""
    texto = str(valor if valor is not None else "").strip()
    return texto.zfill(2) if texto.isdigit() else texto


# A atividade do Simples amarrada ao item da LC 116 (Anexo VI v1.04.01, RN 451–453): a regra é
# BICONDICIONAL — o código só vale com o item, e o item só vale com o código.
def _atividade_do_item(cTribNac: str) -> tuple[str, ...]:
    item = (cTribNac or "")[:4]
    if item == "1601":
        return ("10",)
    if cTribNac == "990401":
        return ("11",)
    if item in ("0702", "0705"):
        return ("12", "13")
    return ()


def validar_simples_ibscbs(regime: Regime, servico: Servico, exigir: bool = False) -> list[str]:
    """O Simples no IBS/CBS (NT 009 §2.4, §8): `regApIBSCBSSN` e `cAtvSN`.

    Os dois são do ME/EPP (opSimpNac=3); MEI e Não Optante não os informam. `exigir` = o leiaute
    da DPS os tem (`nt009-sn`), e aí o ME/EPP é obrigado aos dois (RN 313 e 449). Em leiaute que
    não os tem, a config pode trazê-los (preparada para a virada) e o montador os omite."""
    problemas: list[str] = []
    reg = regime.regApIBSCBSSN
    atv = atividade_sn(servico.cAtvSN)
    me_epp = regime.opSimpNac == 3
    if reg is not None and reg not in REG_AP_IBSCBS_SN:
        problemas.append(
            f"regime.regApIBSCBSSN deve ser 1 (IBS e CBS pelo SN), 2 (CBS pelo SN e IBS pelo "
            f"regime regular) ou 3 (os dois pelo regime regular); recebido {reg!r} — §8"
        )
    if atv and atv not in ATIVIDADES_SN_NFSE:
        problemas.append(
            f"servico.cAtvSN deve ser um de {', '.join(ATIVIDADES_SN_NFSE)} (atividade do Simples "
            f"que cabe numa NFS-e); recebido {servico.cAtvSN!r} — §8"
        )
    if not me_epp:
        if reg is not None:
            problemas.append(
                "regime.regApIBSCBSSN é só do ME/EPP optante do Simples (opSimpNac=3) — §8"
            )
        if atv:
            problemas.append("servico.cAtvSN é só do ME/EPP optante do Simples (opSimpNac=3) — §8")
        return problemas
    if exigir:
        if reg is None:
            problemas.append(
                "regime.regApIBSCBSSN é obrigatório para o ME/EPP no leiaute nt009-sn "
                "(RN 313 do Anexo VI) — §8"
            )
        if not atv:
            problemas.append(
                "servico.cAtvSN é obrigatório para o ME/EPP no leiaute nt009-sn "
                "(RN 449 do Anexo VI) — §8"
            )
    if atv and atv in ATIVIDADES_SN_NFSE:
        exigida = _atividade_do_item(servico.cTribNac)
        if exigida and atv not in exigida:
            problemas.append(
                f"servico.cAtvSN: o item {servico.cTribNac[:2]}.{servico.cTribNac[2:4]} exige a "
                f"atividade {' ou '.join(exigida)}; recebido {atv} (RN 451–453) — §8"
            )
        if not exigida and atv in ("10", "11", "12", "13"):
            problemas.append(
                f"servico.cAtvSN {atv} só vale para o seu item da LC 116 (10 = 16.01; "
                f"11 = 99.04.01; 12 e 13 = 7.02 e 7.05); o cTribNac é {servico.cTribNac!r} "
                f"(RN 451–453) — §8"
            )
    return problemas


# TCAtvEvento / TCEnderecoSimples do XSD (os dois leiautes): idAtvEvt (TSIdeEvento) até 30;
# xLgr 255, nro 60, xCpl 156, xBairro 60 (o montador corta esses, como no tomador).
EVENTO_ID_MAX = 30
# TSData: AAAA-MM-DD com ano 20xx. `date.fromisoformat` sozinho não serve: do Python 3.11 em
# diante ele aceita também "20261104" e "2026-W45-3", e a string crua ia para o dtIni.
_RE_TSDATA = re.compile(r"20\d{2}-\d{2}-\d{2}")


def item_12(cTribNac: str | None) -> bool:
    """O `cTribNac` é do item 12 da lista de serviços (diversões, eventos)?"""
    return str(cTribNac or "").strip().startswith("12")


def validar_evento(evento: dict[str, Any] | None, cTribNac: str = "") -> list[str]:
    """Problemas do grupo Atividade/Evento (vazia = ok). Item 12 sem evento é E0390; evento
    fora do item 12 (e fora do 99.01.01) é E0392; com evento, o grupo tem de passar no XSD
    (TCAtvEvento) — nome, datas AAAA-MM-DD e o local (id de até 30 posições OU endereço
    nacional completo: CEP, logradouro, número e bairro)."""
    from datetime import date
    ev = evento or {}
    problemas: list[str] = []
    ctrib = str(cTribNac or "").strip()
    if not ev:
        if item_12(ctrib):
            problemas.append(
                f"E0390: o cTribNac {cTribNac} é do item 12 da lista de serviços — a DPS exige o "
                f"grupo Atividade/Evento (servico.evento: nome, inicio, fim e id ou endereco)"
            )
        return problemas
    if ctrib and not item_12(ctrib) and documentos.digitos(ctrib) != "990101":
        problemas.append(
            f"E0392: o grupo Atividade/Evento (servico.evento) só é permitido no item 12 da "
            f"lista de serviços (ou no 99.01.01); o cTribNac é {cTribNac}"
        )
    if not str(ev.get("nome") or "").strip():
        problemas.append("evento.nome (xNome) é obrigatório")
    datas = {}
    for chave in ("inicio", "fim"):
        bruto = str(ev.get(chave) or "").strip()
        try:
            if not _RE_TSDATA.fullmatch(bruto):
                raise ValueError(bruto)
            datas[chave] = date.fromisoformat(bruto)
        except ValueError:
            problemas.append(
                f"evento.{chave} deve ser AAAA-MM-DD (TSData); recebido {ev.get(chave)!r}")
    if len(datas) == 2 and datas["fim"] < datas["inicio"]:
        problemas.append(f"evento: fim ({ev['fim']}) antes do início ({ev['inicio']})")
    end = ev.get("endereco") or {}
    ident = str(ev.get("id") or "").strip()
    if ident:
        if len(ident) > EVENTO_ID_MAX:
            problemas.append(
                f"evento.id (idAtvEvt) tem no máximo {EVENTO_ID_MAX} posições (tem {len(ident)})")
    elif not end:
        problemas.append("evento: informe o local — 'id' (identificação do evento) ou 'endereco'")
    else:
        if len(documentos.digitos(end.get("cep"))) != 8:
            problemas.append(f"evento.endereco.cep deve ter 8 dígitos: {end.get('cep')!r}")
        for chave in ("logradouro", "numero", "bairro"):
            if not str(end.get(chave) or "").strip():
                problemas.append(f"evento.endereco.{chave} é obrigatório")
    return problemas


def validar_tomador(tomador: dict[str, Any] | None) -> list[str]:
    """Valida o bloco do tomador da emissão (E1235 §7). Tomador `None`/sem doc =
    consumidor final (omite <toma>) → sem problemas. Com documento, EXIGE nome e
    documento válido (mód-11)."""
    if not tomador:
        return []
    from . import exterior  # import tardio: exterior → documentos, sem ciclo com config
    if exterior.tomador_do_exterior(tomador):
        return exterior.validar_tomador_exterior(tomador)   # §22
    # CNPJ alfanumérico do tomador: preserva letras (CPF, só dígitos, sai igual).
    doc = documentos.norm_documento(
        tomador.get("cpf_cnpj") or tomador.get("cpf") or tomador.get("cnpj")
    )
    if not doc:
        return []  # sem documento → tratado como não identificado (omite <toma>)

    problemas: list[str] = []
    nome = (tomador.get("nome") or tomador.get("xNome") or "").strip()
    if not nome:
        problemas.append(
            "E1235: tomador identificado EXIGE nome (xNome) — a API não resolve pela "
            "Receita (§7); informe o nome ou resolva por CNPJ (BrasilAPI)"
        )
    if len(doc) == 14:
        if not documentos.cnpj_valido(doc):
            problemas.append(f"CNPJ do tomador inválido: {doc!r}")
    elif len(doc) == 11:
        if not documentos.cpf_valido(doc):
            problemas.append(f"CPF do tomador inválido: {doc!r}")
    else:
        problemas.append(
            f"documento do tomador deve ser CPF (11) ou CNPJ (14 dígitos); recebido {doc!r}"
        )
    return problemas


def validar_retencao(cfg: ClienteConfig, tomador: dict[str, Any] | None) -> list[str]:
    """ISS retido pelo tomador (`tributos.tpRetISSQN=2`) × o tomador DESTA nota (§15).

    A retenção transforma dois opcionais em obrigatórios: o tomador identificado (**E0204**) e o
    endereço nacional dele **completo** (**E0237**). O `<end>` é bloco atômico (§7) — incompleto,
    o montador o omite e a nota seria rejeitada; aqui a recusa sai antes, dizendo QUAIS campos
    faltam (nunca os valores). Sem retenção, nada é exigido."""
    if str(cfg.servico.tributos.get("tpRetISSQN", 1)).strip() != "2":
        return []
    tom = tomador or {}
    doc = documentos.norm_documento(tom.get("cpf_cnpj") or tom.get("cpf") or tom.get("cnpj"))
    if not doc:
        return ["E0204: ISS retido pelo tomador (tpRetISSQN=2) exige o tomador identificado "
                "por CPF/CNPJ"]
    _, faltando = documentos.endereco_nacional(tom.get("endereco") or tom.get("end"))
    if faltando:
        return [f"E0237: ISS retido pelo tomador (tpRetISSQN=2) exige o endereço nacional "
                f"completo do tomador — falta(m): {', '.join(faltando)}"]
    return []
