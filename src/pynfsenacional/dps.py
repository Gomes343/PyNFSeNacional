"""Montagem da DPS (Declaração de Prestação de Serviço) — o XML que é assinado e
enviado. Aqui mora TODA a lógica fiscal (docs/conhecimento-fiscal.md §4).

Regras-chave (E-codes):
  • cTribNac (6 díg) + cTribMun — sem o municipal, E0312.
  • prestador=emitente (tpEmit=1): NÃO enviar nome nem endereço — E0128/E0121.
  • ME/EPP optante do Simples (opSimpNac=3): totTrib/pTotTribSN, nunca indTotTrib — E0712.
  • MEI (opSimpNac=2): ISENTO do valor aproximado dos tributos (Decreto 8.264/2014) →
    totTrib/indTotTrib=0 (NÃO pTotTribSN), regTrib SEM regApTribSN, e SEM o bloco tribFed
    (E0676: MEI não pode preencher tributos federais — recolhe no DAS-SIMEI) — como o EmissorWeb.
  • regApTribSN é EXCLUSIVO do ME/EPP: Não Optante e MEI que o informam levam E0162.
  • Regime Regular (opSimpNac=1, §14): cNBS, tpRetPisCofins, totTrib/pTotTrib e o grupo IBSCBS
    — todos OPCIONAIS por config; sem eles a DPS sai exatamente como antes.
  • totTrib é sempre obrigatório — E1235.
  • verAplic ≤ 20 chars — E1235.
  • fuso America/Sao_Paulo ao gerar dhEmi — E0008 (módulo relogio).
  • tomador identificado EXIGE xNome — E1235 (ver §7).

Serialização: construímos o XML com `lxml` na ORDEM EXATA do XSD (AnexoI). O alvo de
corretude NÃO é o byte cru, e sim a **forma canônica (C14N) do `infDPS`** — provada
byte-a-byte idêntica à de uma implementação de referência em PHP (privada; ver tests/golden).
`dhEmi`/`dCompet`/`verAplic` são injetáveis para que o golden seja determinístico.
"""

from __future__ import annotations

import logging
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from lxml import etree

from . import documentos, exterior
from . import imovel as _imovel
from .config import (
    LEIAUTE_NT009_SN,
    LEIAUTE_PRODUCAO,
    LEIAUTES,
    LEIAUTES_NT009,
    LEIAUTES_R2,
    PTOTTRIB_CHAVES,
    VERSAO_101,
    ClienteConfig,
    atividade_sn,
    leiaute_do_ambiente,
    percentual,
    validar_simples_ibscbs,
    versao_do_leiaute,
)

_log = logging.getLogger(__name__)

NS = "http://www.sped.fazenda.gov.br/nfse"
VER_APLIC = "PyNFSeNacional-0.1"   # ≤ 20 chars (TSVerAplic / E1235)
# Leiaute da DPS. 1.01 = layout RTC (NT 004 v2.0 / NT 007). Há revisão OFICIAL do XSD v1.01 cujo
# TVerNFSe casa SÓ "1.01" (rejeita "1.00"); "1.01" é aceito por todas as revisões — o bump é
# defensivo para as validações RTC obrigatórias em 03/08/2026. Validado em homologação e em
# emissão de produção real (notas emitidas em 1.01 e canceladas). O grupo IBSCBS segue OPCIONAL
# no schema (minOccurs=0) e o Simples é DISPENSADO do destaque IBS/CBS em 2026 → o montador NÃO
# emite o grupo. O atributo `versao` fica na raiz <DPS>, FORA do infDPS assinado → o C14N/
# DigestValue e o golden não mudam (a paridade com a implementação PHP de referência segue intacta).
# Desde 07/12/2026 o `versao` sai do LEIAUTE (`config.versao_do_leiaute`, §19): 1.02 no nt009-r3
# (a homologação) e no nt009-sn; 1.01 nos outros. Esta constante é o dos endpoints v1.01.
VERSAO_DPS = VERSAO_101


def valor_decimal(valor: Decimal | float | int | str) -> Decimal:
    """O valor do serviço em `Decimal` com 2 casas (arredondamento comercial).

    Aceita Decimal, int, str ("1.262,90" pt-BR ou "1262.90") e float — o float passa por
    `str()` antes, para não carregar o erro binário (2.675 vira 2.68, não 2.67)."""
    if isinstance(valor, bool):
        raise ValueError(f"valor inválido: {valor!r}")
    if isinstance(valor, str):
        texto = valor.strip().replace("R$", "").strip()
        if "," in texto:
            texto = texto.replace(".", "").replace(",", ".")
    else:
        texto = str(valor)
    try:
        d = Decimal(texto)
    except InvalidOperation:
        raise ValueError(f"valor inválido: {valor!r}") from None
    if not d.is_finite():
        raise ValueError(f"valor inválido: {valor!r}")
    return d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _el(parent: etree._Element, tag: str, texto: str | None = None) -> etree._Element:
    el = etree.SubElement(parent, f"{{{NS}}}{tag}")
    if texto is not None:
        el.text = texto
    return el


def id_dps(cfg: ClienteConfig, numero: str, serie: str = "1") -> str:
    """`Id` da DPS (45 chars) — porta `IdGenerator::generateDpsId` do PHP.
    Formato: DPS + IBGE(7) + tipoInscr(1: 2=CNPJ/1=CPF) + inscrFed(14) + série(5) + nDPS(15).
    Determinístico — base da idempotência (verificarDps)."""
    doc = documentos.norm_documento(cfg.prestador.cnpj)  # CNPJ alfanumérico: preserva letras
    tipo = "2" if len(doc) == 14 else "1"
    return (
        "DPS"
        + cfg.prestador.codigo_municipio[:7]
        + tipo
        + doc.zfill(14)
        + str(serie).zfill(5)
        + str(numero).zfill(15)
    )


def documento_tomador(tomador: dict[str, Any] | None) -> str:
    """O documento que vai no ``<toma>`` da DPS (``CPF``/``CNPJ``) — "" quando a DPS sai sem
    ``<toma>`` (consumidor final). Lê ``cpf_cnpj``, ``cpf`` ou ``cnpj``; o CNPJ alfanumérico
    mantém as letras. É a leitura ÚNICA: quem compara uma NFS-e achada na SEFIN com a nota
    pedida (``emissor.mesma_nota``) tem de ler o tomador como a DPS o escreve, senão a nota
    pedida parece outra (e o contador pula o número dela) ou outra parece a pedida.

    O tomador do exterior (``nif``/``motivo_sem_nif``) não tem CPF/CNPJ: devolve "" e a
    identificação dele é ``exterior.identificacao`` (§22)."""
    tom = tomador or {}
    return documentos.norm_documento(tom.get("cpf_cnpj") or tom.get("cpf") or tom.get("cnpj"))


def _montar_end_toma(toma: etree._Element, end: Any) -> None:
    """Anexa o bloco ``<end>`` (TCEndereco nacional) ao ``<toma>``/``<interm>``, na ordem
    EXATA do XSD: ``endNac(cMun, CEP) → xLgr → nro → xCpl? → xBairro``.

    BLOCO ATÔMICO (tudo-ou-nada): se faltar qualquer obrigatório (cMun 7 díg, CEP 8 díg,
    logradouro, bairro), OMITE o endereço inteiro — um bloco parcial é E1235. Mesma regra
    da implementação de referência em PHP. ``nro`` cai para 'S/N' quando vazio. O endereço no
    exterior (``endExt``) é o ``_montar_end_ext``.

    A omissão é REGISTRADA em log (nível WARNING, só os NOMES dos campos que faltaram — nunca
    o valor): descartar o endereço em silêncio faz a nota sair "com sucesso" sem o dado que o
    chamador achou que tinha mandado.
    """
    if not isinstance(end, dict) or not end:
        return
    campos, faltando = documentos.endereco_nacional(end)   # a MESMA regra do validador (E0237)
    if faltando:
        # Parcial = E1235 → omite o endereço INTEIRO (atômico). Avisa: guarda calada vira nota
        # emitida "com sucesso" sem o endereço que o chamador achou que tinha mandado.
        _log.warning(
            "endereço do tomador OMITIDO da DPS: faltam %s (o bloco <end> é tudo-ou-nada)",
            ", ".join(faltando),
        )
        return
    el_end = _el(toma, "end")
    endnac = _el(el_end, "endNac")
    _el(endnac, "cMun", campos["cMun"])
    _el(endnac, "CEP", campos["CEP"])
    _el(el_end, "xLgr", campos["xLgr"][:255])
    _el(el_end, "nro", campos["nro"][:60])
    if campos["xCpl"]:
        _el(el_end, "xCpl", campos["xCpl"][:156])
    _el(el_end, "xBairro", campos["xBairro"][:60])


def _montar_end_ext(toma: etree._Element, end: Any) -> None:
    """``<end>`` do tomador do EXTERIOR (§22): ``endExt(cPais, cEndPost, xCidade, xEstProvReg) →
    xLgr → nro → xCpl? → xBairro``. Tudo-ou-nada como o nacional; o ``validar_tomador`` já
    recusa o incompleto antes, então chegar aqui incompleto só loga e omite."""
    if not isinstance(end, dict) or not end:
        return
    campos, faltando = exterior.endereco_exterior(end)
    if faltando:
        _log.warning("endereço do tomador do exterior OMITIDO da DPS: faltam %s",
                     ", ".join(faltando))
        return
    el_end = _el(toma, "end")
    ext = _el(el_end, "endExt")
    _el(ext, "cPais", campos["cPais"])
    _el(ext, "cEndPost", campos["cEndPost"][:11])
    _el(ext, "xCidade", campos["xCidade"][:60])
    _el(ext, "xEstProvReg", campos["xEstProvReg"][:60])
    _el(el_end, "xLgr", campos["xLgr"][:255])
    _el(el_end, "nro", campos["nro"][:60])
    if campos["xCpl"]:
        _el(el_end, "xCpl", campos["xCpl"][:156])
    _el(el_end, "xBairro", campos["xBairro"][:60])


def montar_dps(
    cfg: ClienteConfig, *, numero: str, valor: Decimal | float | int | str, descricao: str,
    tomador: dict[str, Any] | None, ambiente: str, serie: str = "1",
    dh_emi: str | None = None, d_comp: str | None = None, ver_aplic: str | None = None,
    leiaute: str | None = None, comercio_exterior: dict[str, Any] | None = None,
    imovel: dict[str, Any] | None = None,
) -> str:
    """Monta o XML da DPS (string, NÃO assinado) a partir da config + dados da emissão.

    `tomador`: {"cpf_cnpj": "...", "nome": "..."} ou None (consumidor final → omite <toma>).
        Campos OPCIONAIS (entram no <toma> quando presentes, na ordem do XSD): "im",
        "fone"/"telefone", "email", e "endereco" (bloco atômico — ver _montar_end_toma).
    `ambiente`: "homologacao" (tpAmb=2) | "producao" (tpAmb=1).
    `dh_emi`/`d_comp`/`ver_aplic`: injetáveis (default = relógio de Brasília / constante);
    o golden passa valores fixos para o byte-diff ser determinístico.
    `leiaute`: pacote do XSD (§19) — None = `cfg.leiaute`, e vazio nela = o do ambiente.
    Tomador do EXTERIOR (§22): "nif" OU "motivo_sem_nif" (0/1/2) no lugar do CPF/CNPJ, e o
        "endereco" com "pais" (ISO), "codigo_postal", "cidade", "estado", logradouro, numero,
        complemento, bairro.
    `comercio_exterior` (§22): o grupo serv/comExt desta nota — "modo_prestacao", "moeda"
        (BACEN), "valor_moeda" e, com padrão, "vinculo", "mec_prestador", "mec_tomador",
        "mov_temp_bens", "mdic". Com "exportacao": True, o ISS sai tribISSQN=3 com o
        cPaisResult ("pais_resultado" ou o país do endereço do tomador). None = sem comExt.
    `imovel` (§23): o grupo IBSCBS/imovel desta nota — "codigo_municipio" (IBGE), "locacao"
        ("copropriedade" %, "valor_total", "vencimento_original") na locação 99.03, e
        "unidades" (cada uma com "cib" OU "endereco", "inscricao" e os "ajustes" da base:
        {"tipo": "04", "valor": "600.00"} = redutor social). Só entra com `servico.ibscbs`.
    """
    from . import relogio  # import tardio: relogio é infra, evita ciclo conceitual

    p, s, r = cfg.prestador, cfg.servico, cfg.prestador.regime
    leiaute = leiaute or cfg.leiaute or leiaute_do_ambiente(ambiente)
    if leiaute not in LEIAUTES:
        raise ValueError(f"leiaute inválido: {leiaute!r} (use {', '.join(LEIAUTES)}) — §19")
    nt009 = leiaute in LEIAUTES_NT009
    r2 = leiaute in LEIAUTES_R2               # Release 2 da NT 009 (20261124 e o nt009-sn)
    # O Simples no IBS/CBS (NT 009 §2.4, §8): regApIBSCBSSN e cAtvSN só existem no leiaute
    # `nt009-sn`. Nele o ME/EPP é obrigado aos dois; nos outros, a config pode trazê-los e eles
    # ficam de fora (o esquema não os tem — mandar seria E1235).
    campos_sn = leiaute == LEIAUTE_NT009_SN and r.opSimpNac == 3
    if campos_sn:
        problemas_sn = validar_simples_ibscbs(r, s, exigir=True)
        if problemas_sn:
            raise ValueError("; ".join(problemas_sn))
    idd = id_dps(cfg, numero, serie)

    dps = etree.Element(f"{{{NS}}}DPS", nsmap={None: NS})
    dps.set("versao", versao_do_leiaute(leiaute))
    inf = _el(dps, "infDPS")
    inf.set("Id", idd)

    _el(inf, "tpAmb", "2" if ambiente == "homologacao" else "1")
    _el(inf, "dhEmi", dh_emi or relogio.dh_emi())
    _el(inf, "verAplic", ver_aplic or VER_APLIC)
    _el(inf, "serie", str(serie))
    _el(inf, "nDPS", str(numero))
    _el(inf, "dCompet", d_comp or relogio.d_comp())
    _el(inf, "tpEmit", "1")                       # prestador é o emitente
    if nt009:
        # NT 009 (§19): a finalidade saiu do grupo IBSCBS e virou campo OBRIGATÓRIO de toda DPS,
        # entre cMotivoEmisTI? e chNFSeRej? — com ou sem o grupo IBS/CBS.
        _el(inf, "finNFSe", _fin_nfse(s.ibscbs))
    _el(inf, "cLocEmi", p.codigo_municipio)

    # Prestador (tpEmit=1): CNPJ + (IM) + regTrib — sem nome/endereço (E0128/E0121).
    # ORDEM DO XSD (AnexoI): a IM (Inscrição Municipal) vem ANTES do regTrib. Emiti-la depois
    # gera E1235 (falha de schema) para qualquer prestador que tenha IM — pegado pelo diff
    # byte-a-byte contra a implementação PHP de referência (prestadores que têm IM).
    prest = _el(inf, "prest")
    _el(prest, "CNPJ", documentos.norm_documento(p.cnpj))  # CNPJ alfanumérico: preserva letras
    # A IM só entra se sobrar DÍGITO depois da limpeza: string vazia/em branco emitiria um
    # <IM></IM> vazio (falha de schema), e a IM é opcional — quem decide se ela vai é o CNC
    # do município, POR CNPJ (E0116 × E0120; ver docs §10).
    im_prest = documentos.digitos(p.inscricao_municipal)
    if im_prest:
        _el(prest, "IM", im_prest)
    reg = _el(prest, "regTrib")
    _el(reg, "opSimpNac", str(r.opSimpNac))
    # regApTribSN (regime de apuração do SN) só se aplica a ME/EPP optante (opSimpNac=3).
    # MEI (2) e Não Optante (1) NÃO o informam — E0162 ("não é permitido ao não optante e ao MEI
    # preencherem o regime de apuração"). O chaveamento é do motor: o default 1 da dataclass não
    # pode vazar para quem não é ME/EPP (§3).
    if r.opSimpNac == 3 and r.regApTribSN is not None:
        _el(reg, "regApTribSN", str(r.regApTribSN))
    if campos_sn:
        _el(reg, "regApIBSCBSSN", str(r.regApIBSCBSSN))
    _el(reg, "regEspTrib", str(r.regEspTrib))

    # Tomador (opcional): só com documento; identificado EXIGE xNome (§7).
    # ORDEM DO XSD (TSDestinaDps, AnexoI B-34..B-46): CPF|CNPJ → IM → xNome → end → fone → email.
    # Trocar a ordem (ex.: email antes de end) = E1235. Tudo abaixo de xNome é OPCIONAL: end/
    # fone/email só entram quando vierem nos dados → sem eles o XML é IDÊNTICO ao de antes (o
    # golden, cujo tomador não tem endereço, segue bate-byte). Espelha o buildTomador do PHP.
    tom = tomador or {}
    # CNPJ alfanumérico do tomador: preserva letras; CPF (só dígitos) sai igual.
    doc = documento_tomador(tom)
    do_exterior = not doc and exterior.tomador_do_exterior(tom)
    if doc or do_exterior:
        toma = _el(inf, "toma")
        if doc:
            _el(toma, "CNPJ" if len(doc) == 14 else "CPF", doc)
        elif exterior.nif(tom):
            _el(toma, "NIF", exterior.nif(tom)[:40])
        else:
            _el(toma, "cNaoNIF", exterior.motivo_sem_nif(tom))
        im = documentos.digitos(tom.get("im") or tom.get("inscricao_municipal"))
        if im and doc:
            _el(toma, "IM", im)
        nome = (tom.get("nome") or tom.get("xNome") or "").strip()
        if nome:
            _el(toma, "xNome", nome)
        if do_exterior:
            _montar_end_ext(toma, tom.get("endereco") or tom.get("end"))
        else:
            _montar_end_toma(toma, tom.get("endereco") or tom.get("end"))
        fone = documentos.digitos(tom.get("fone") or tom.get("telefone"))
        if fone:
            _el(toma, "fone", fone)
        email = (tom.get("email") or "").strip()
        if email:
            _el(toma, "email", email[:80])

    # Release 2 da NT 009 (§19): o indDest sai do grupo IBSCBS e vira campo OBRIGATÓRIO de toda
    # DPS, logo depois do toma (com ou sem tomador, com ou sem o grupo IBS/CBS). 0 = o destinatário
    # é o próprio tomador; o 1 exige o grupo dest, que esta lib não monta (o validar() recusa).
    if r2:
        _el(inf, "indDest", _ind_dest(s.ibscbs))

    # Serviço: local da prestação + código (par cTribNac+cTribMun) + descrição.
    serv = _el(inf, "serv")
    lp = _el(serv, "locPrest")
    _el(lp, "cLocPrestacao", s.codigo_municipio_prestacao)
    cserv = _el(serv, "cServ")
    _el(cserv, "cTribNac", s.cTribNac)
    if s.cTribMun:
        _el(cserv, "cTribMun", str(s.cTribMun))
    # TCCServ: cTribNac → cTribMun? → xDescServ → cNBS? → cIntContrib? no leiaute de produção;
    # na NT 009 (§19) o xDescServ passou para o FIM, depois do cNBS. O Item da NBS é opcional:
    # vazio omite — a DPS do Simples segue idêntica (§14).
    desc = descricao or s.descricao_padrao
    if not nt009:
        _el(cserv, "xDescServ", desc)
    nbs = documentos.digitos(s.cNBS)
    if nbs:
        _el(cserv, "cNBS", nbs)
    # cAtvSN (Anexo VI v1.04.02): depois do cNBS, antes do cIntContrib e do xDescServ.
    if campos_sn:
        _el(cserv, "cAtvSN", atividade_sn(s.cAtvSN))
    if nt009:
        _el(cserv, "xDescServ", desc)
    # comExt (0-1): logo depois do cServ, antes de obra/atvEvento (TCServ, §22).
    if comercio_exterior:
        c = exterior.comext(comercio_exterior)
        ce = _el(serv, "comExt")
        if r2:
            # Release 2 (§22): mdPrestacao → vincPrest → tpMoeda → nFatura? → vFatura? →
            # mecAFComexP → mecAFComexT → movTempBens → nDUIMP? → nDUE? → mdic → nContCambio?.
            # O vServMoeda não existe mais: se veio, fica de fora (e vai ao log).
            if c["vServMoeda"]:
                _log.info("o leiaute %s não tem o vServMoeda (valor na moeda estrangeira) — "
                          "fica fora desta DPS (§22)", leiaute)
            for tag in ("mdPrestacao", "vincPrest", "tpMoeda"):
                _el(ce, tag, c[tag])
            for tag in ("nFatura", "vFatura"):
                if c[tag]:
                    _el(ce, tag, c[tag])
            for tag in ("mecAFComexP", "mecAFComexT", "movTempBens"):
                _el(ce, tag, c[tag])
            for tag in ("nDUIMP", "nDUE"):
                if c[tag]:
                    _el(ce, tag, c[tag])
            _el(ce, "mdic", c["mdic"])
            if c["nContCambio"]:
                _el(ce, "nContCambio", c["nContCambio"])
        else:
            for tag in ("mdPrestacao", "vincPrest", "tpMoeda", "vServMoeda", "mecAFComexP",
                        "mecAFComexT", "movTempBens"):
                _el(ce, tag, c[tag])
            for tag in ("nDI", "nRE"):
                if c[tag]:
                    _el(ce, tag, c[tag])
            _el(ce, "mdic", c["mdic"])
    # atvEvento (0-1), depois de comExt/obra (obra não emitimos) e antes do infoCompl. Obrigatório
    # no item 12 (E0390); o local é UM dos dois — idAtvEvt OU end (TCEnderecoSimples).
    ev = s.evento or {}
    if ev:
        atv = _el(serv, "atvEvento")
        # As datas vão como o validar_evento as aceitou (AAAA-MM-DD, aparadas); os textos do
        # endereço são cortados no tamanho do XSD, como os do tomador. O idAtvEvt NÃO se corta
        # (é identificador): acima de 30 posições o validar() recusa.
        _el(atv, "xNome", str(ev["nome"]).strip()[:255])
        _el(atv, "dtIni", str(ev["inicio"]).strip())
        _el(atv, "dtFim", str(ev["fim"]).strip())
        if str(ev.get("id") or "").strip():
            _el(atv, "idAtvEvt", str(ev["id"]).strip())
        else:
            e = ev["endereco"]
            end = _el(atv, "end")
            _el(end, "CEP", documentos.digitos(e["cep"]))
            _el(end, "xLgr", str(e["logradouro"]).strip()[:255])
            _el(end, "nro", str(e["numero"]).strip()[:60])
            if str(e.get("complemento") or "").strip():
                _el(end, "xCpl", str(e["complemento"]).strip()[:156])
            _el(end, "xBairro", str(e["bairro"]).strip()[:60])
    # infoCompl (0-1) é o ÚLTIMO filho de <serv> no XSD (TCServ) — depois de locPrest/cServ e de
    # comExt/obra/atvEvento/explRod (comExt/obra/explRod não emitimos). Texto livre, sem efeito
    # fiscal: o SEFIN não o interpreta e o DANFSe o imprime como "Inf. Cont.:". Vazio → o grupo
    # inteiro é OMITIDO (um <infoCompl/> sem filho é falha de schema; xInfComp tem minLength=1).
    info_compl = (s.info_complementares or "").strip()
    if info_compl:
        _el(_el(serv, "infoCompl"), "xInfComp", info_compl[:2000])  # TSDescInfCompl: 1-2000

    # Valores e tributos.
    valores = _el(inf, "valores")
    vsp = _el(valores, "vServPrest")
    _el(vsp, "vServ", str(valor_decimal(valor)))
    trib = _el(valores, "trib")
    tm = _el(trib, "tribMun")
    # Exportação de serviço (§22): tribISSQN=3 e, logo depois, o país do resultado.
    if comercio_exterior and exterior.exportacao(comercio_exterior, s.tributos):
        _el(tm, "tribISSQN", "3")
        _el(tm, "cPaisResult", exterior.pais_resultado(comercio_exterior, tom))
    else:
        _el(tm, "tribISSQN", str(s.tributos.get("tribISSQN", 1)))
    _el(tm, "tpRetISSQN", str(s.tributos.get("tpRetISSQN", 1)))
    # pAliq (opt-in): ME/EPP com ISS pelo Simples e ISS RETIDO exige a alíquota do município na DPS
    # (E0621/E0628). Só vai quando o chamador a informa em `tributos.pAliq`; é o último filho do
    # tribMun (depois de tpRetISSQN).
    if s.tributos.get("pAliq") not in (None, ""):
        _el(tm, "pAliq", str(valor_decimal(s.tributos["pAliq"])))
    # tribFed (PIS/COFINS): PROIBIDO para o MEI — E0676 ("não é permitido preencher os tributos
    # federais quando o emitente é MEI"). O MEI recolhe tudo no DAS-SIMEI. Só ME/EPP e Não Optante
    # enviam tribFed. (tribFed é minOccurs=0 no XSD; a nota real do MEI no EmissorWeb sai sem ele.)
    if r.opSimpNac != 2:
        tf = _el(trib, "tribFed")
        pc = _el(tf, "piscofins")
        _el(pc, "CST", str(s.tributos.get("piscofins_cst", "08")))
        # tpRetPisCofins é o ÚLTIMO filho de piscofins (depois de vBCPisCofins/pAliq*/vPis/vCofins,
        # que não emitimos). Obrigatório quando o CST é tributável (E0698); sem ele, omitido (§12).
        tprp = s.tributos.get("tpRetPisCofins")
        if tprp is not None and str(tprp).strip():
            _el(pc, "tpRetPisCofins", str(tprp).strip())
    tt = _el(trib, "totTrib")
    # totTrib (choice) depende do regime tributário:
    #  • Não Optante (1) e MEI (2): indTotTrib. O MEI é ISENTO de declarar o valor aproximado dos
    #    tributos (Decreto 8.264/2014) — a nota real do EmissorWeb sai com indTotTrib=0.
    #  • ME/EPP optante do Simples (3): pTotTribSN (% total aprox. — Lei da Transparência).
    #    E0712 PROÍBE indTotTrib para ME/EPP.
    #  • Não Optante (1) com `pTotTrib` configurado: o percentual aproximado em três parcelas
    #    (federal/estadual/municipal) — o que o portal emite para o Regime Regular (§14).
    ptt = s.tributos.get("pTotTrib")
    if r.opSimpNac == 1 and isinstance(ptt, dict) and ptt:
        g = _el(tt, "pTotTrib")
        for chave in PTOTTRIB_CHAVES:
            _el(g, chave, _dec2(ptt.get(chave), f"servico.tributos.pTotTrib.{chave}"))
    elif r.opSimpNac in (1, 2):
        _el(tt, "indTotTrib", str(s.tributos.get("indTotTrib", 0)))
    else:
        _el(tt, "pTotTribSN", str(s.tributos.get("pTotTribSN", "0.00")))

    # Grupo IBS/CBS (§8): último filho do infDPS, depois de <valores>. Só a CLASSIFICAÇÃO da
    # operação — base, alíquotas e valores o SEFIN calcula. Sem `servico.ibscbs`, omitido.
    if s.ibscbs:
        _montar_ibscbs(inf, s.ibscbs, leiaute,
                       imovel=_imovel.ler(imovel, valor_decimal(valor))[0] if imovel else None)

    return str(etree.tostring(dps, encoding="unicode"))


def _montar_imovel(g: etree._Element, im: _imovel.Imovel, nt009: bool) -> None:
    """IBSCBS/imovel (§23), entre o indDest (e o dest, não coberto) e os valores — no Release 2,
    em que o indDest sobe para o infDPS, entre o cIndOp (e tpOper/gRefNFSe/tpEnteGov) e os valores.

    NT 009 (TCRTCInfoImovel): cMun → gLocacao?(pCopropriedade → vTotOper → dVencOrig?) →
    gUnidImob*(inscImobFisc? → cCIB | end(CEP → xLgr → nro → xCpl? → xBairro?) →
    gAjusteBCLocImoveis*(tpAjusteBCLocImoveis → xTpAjusteBCLocImoveis? → vAjusteBCLocImoveis)).
    Produção (09/02/2026): inscImobFisc? → cCIB | end(CEP → xLgr → nro → xCpl? → xBairro) —
    UM imóvel, sem locação nem ajustes; o que não cabe vai ao log (2026 não se recolhe)."""
    if not nt009:
        unidade, fora = _imovel.no_leiaute_de_producao(im)
        if unidade is None:
            _log.warning("imovel sem unidade: o leiaute de produção só o identifica pela "
                           "unidade — grupo omitido")
            return
        if fora:
            _log.warning("o leiaute de produção não tem %s — ficam fora desta DPS (§23)",
                           ", ".join(fora))
        _montar_unidade(_el(g, "imovel"), unidade, nt009=False)
        return
    el = _el(g, "imovel")
    _el(el, "cMun", im.codigo_municipio)
    if im.locacao is not None:
        loc = _el(el, "gLocacao")
        _el(loc, "pCopropriedade", f"{im.locacao.copropriedade:.2f}")
        _el(loc, "vTotOper", f"{im.locacao.valor_total.quantize(Decimal('0.01')):.2f}")
        if im.locacao.vencimento_original:
            _el(loc, "dVencOrig", im.locacao.vencimento_original)
    for u in im.unidades:
        _montar_unidade(_el(el, "gUnidImob"), u, nt009=True)


def _montar_unidade(el: etree._Element, u: _imovel.Unidade, *, nt009: bool) -> None:
    if u.inscricao:
        _el(el, "inscImobFisc", u.inscricao)
    if u.cib:
        _el(el, "cCIB", u.cib.upper())
    else:
        e = u.endereco
        end = _el(el, "end")
        _el(end, "CEP", e["cep"])
        _el(end, "xLgr", e["logradouro"][:255])
        _el(end, "nro", e["numero"][:60])
        if e.get("complemento"):
            _el(end, "xCpl", e["complemento"][:156])
        if e.get("bairro") or not nt009:      # no de produção o bairro é obrigatório
            if not e.get("bairro"):
                raise ValueError("imovel: no leiaute de produção o endereço da unidade exige "
                                 "o bairro")
            _el(end, "xBairro", e["bairro"][:60])
    if nt009:
        for a in u.ajustes:
            aj = _el(el, "gAjusteBCLocImoveis")
            _el(aj, "tpAjusteBCLocImoveis", a.tipo)
            if a.descricao:
                _el(aj, "xTpAjusteBCLocImoveis", a.descricao[:150])
            _el(aj, "vAjusteBCLocImoveis", f"{a.valor:.2f}")


def _dec2(valor: Any, nome: str) -> str:
    """Percentual com 2 casas (TSDec3V2). Ausente/não numérico levanta — escrever 0.00 no lugar
    seria declarar um tributo que ninguém informou."""
    v = percentual(valor)
    if v is None:
        raise ValueError(f"{nome}: percentual ausente ou não numérico ({valor!r})")
    return f"{v:.2f}"


def _ind_dest(ibs: Any) -> str:
    """indDest: 0 = o destinatário é o próprio tomador (o único que esta lib emite; o 1, que exige
    o grupo dest, o validar() recusa). Lido do servico.ibscbs, onde a config o guarda."""
    return str((ibs if isinstance(ibs, dict) else {}).get("indDest", "0")).strip() or "0"


def _fin_nfse(ibs: dict[str, Any]) -> str:
    """finNFSe: 0 = NFS-e regular. As notas de ajuste (1 crédito, 2 débito) o validar() recusa."""
    return str((ibs or {}).get("finNFSe", "0")).strip() or "0"


def _montar_ibscbs(
    inf: etree._Element, ibs: dict[str, Any], leiaute: str = LEIAUTE_PRODUCAO,
    imovel: _imovel.Imovel | None = None,
) -> None:
    """Grupo IBSCBS na ordem do XSD (TCRTCInfoIBSCBS). Os opcionais não cobertos (tpOper,
    gRefNFSe, tpEnteGov, dest, imovel, cCredPres, gTribRegular, gDif) o validar() recusa.

    Leiaute de produção: finNFSe → indFinal? → cIndOp → indDest → valores/trib/gIBSCBS(CST →
    cClassTrib). NT 009 (§19): o finNFSe sai daqui (vai para o infDPS) e o CST e o cClassTrib
    sobem para valores/trib — o gIBSCBS fica só para crédito presumido, regular e diferimento.
    Release 2 (20261124): o indDest também sai daqui (vai para o infDPS, depois do toma)."""
    def obrig(chave: str) -> str:
        v = str(ibs.get(chave) or "").strip()
        if not v:
            raise ValueError(f"servico.ibscbs.{chave} é obrigatório no grupo IBS/CBS")
        return v

    nt009 = leiaute in LEIAUTES_NT009
    g = _el(inf, "IBSCBS")
    if not nt009:
        _el(g, "finNFSe", _fin_nfse(ibs))
    if ibs.get("indFinal") is not None and str(ibs["indFinal"]).strip():
        _el(g, "indFinal", str(ibs["indFinal"]).strip())
    # Opcional nos leiautes da NT 009: com CST de não tributação o SEFIN o recusa (E0859, §8).
    ind_op = str(ibs.get("cIndOp") or "").strip()
    if ind_op or not nt009:
        _el(g, "cIndOp", ind_op or obrig("cIndOp"))
    if leiaute not in LEIAUTES_R2:        # no Release 2 ele está no infDPS (§19)
        _el(g, "indDest", str(ibs.get("indDest", "0")).strip())
    if imovel is not None:
        _montar_imovel(g, imovel, nt009)
    trib = _el(_el(g, "valores"), "trib")
    gi = trib if nt009 else _el(trib, "gIBSCBS")
    _el(gi, "CST", obrig("CST"))
    _el(gi, "cClassTrib", obrig("cClassTrib"))
