"""Orquestração da emissão: junta config → DPS → assinatura → transporte → DANFSe.

É a API pública (`Emissor`) e o resultado (`Nota`). O pipeline está completo; cada
etapa delega ao módulo especializado (config/dps/assinatura/sefin/danfse). Também
consulta a nota pela chave, cancela (eventos) e lê a caixa postal DF-e do CNPJ.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from lxml import etree

from . import assinatura, dfe, documentos, dps, eventos, exterior, relogio, sefin
from . import chave as _chave
from . import imovel as _imovel
from .certificado import Certificado
from .config import (
    LEIAUTE_NT009_R3,
    LEIAUTE_NT009_SN,
    LEIAUTES_NT009,
    LEIAUTES_OFICIAIS,
    LEIAUTES_R2,
    ClienteConfig,
    ConfigError,
    leiaute_do_ambiente,
    leiaute_recusado,
    normalizar_leiaute,
    outro_leiaute,
    validar_retencao,
    validar_tomador,
    versao_do_leiaute,
)

# A lib só EMITE logs; quem configura handler/nível é a aplicação (a CLI faz no --verbose).
# Nunca logamos a senha do .pfx nem o XML com dados do tomador — só Id, ambiente, E-code, nNFSe.
logger = logging.getLogger("pynfsenacional.emissor")

# Quantos nDPS o contador pode pular, numa emissão, por estarem tomados por OUTRAS notas.
MAX_NUMEROS_PULADOS = 20

# Teto de relógio do pedido de cancelamento (conexão + envio + resposta). Estourado, o
# desfecho é AMBÍGUO — o mesmo teto de 90 s da implementação de referência.
PRAZO_CANCELAMENTO_S = 90.0


@dataclass
class Nota:
    """Resultado de uma emissão (compatível em espírito com o ResultadoEmissao da
    referência). `emitida` é a fonte da verdade."""
    status: str                       # "ok" | "ja_emitida" | "erro"
    emitida: bool
    id_cliente: str
    numero_nfse: str | None = None
    chave_acesso: str | None = None
    nfse_xml: str | None = None
    xml_path: str | None = None
    pdf_path: str | None = None
    id_dps: str | None = None
    erro_msg: str | None = None
    erros: list[dict[str, str | None]] = field(default_factory=list)   # todos os E-codes
    alertas: list[str] = field(default_factory=list)

    def danfse(self, destino: str | Path) -> str:
        """Gera o PDF do DANFSe a partir do XML desta nota."""
        from . import danfse as _danfse
        if not self.nfse_xml:
            raise ValueError("nota sem XML da NFS-e — nada para renderizar")
        self.pdf_path = _danfse.render(self.nfse_xml, destino)
        return self.pdf_path


@dataclass
class ResultadoEvento:
    """Resultado de um pedido de cancelamento. `ok` = a SEFIN registrou o evento (ou, no
    direto, ele JÁ estava registrado: `ja_estava_cancelada`)."""
    ok: bool
    chave_acesso: str
    modo: str                         # "direto" (e101101) | "analise" (e101103)
    cancelada: bool = False           # True só no direto: a análise espera o município
    evento_xml: str | None = None
    erro_codigo: str | None = None
    erro_msg: str | None = None
    erros: list[dict[str, str | None]] = field(default_factory=list)
    # o que aconteceu com o pedido: sefin.REGISTRADO | RECUSADO | NAO_ENVIADO | AMBIGUO.
    # O E0840 do direto é REGISTRADO só se a consulta dos eventos achar o cancelamento.
    desfecho: str = sefin.RECUSADO
    # direto que voltou E0840 e a consulta dos eventos achou o cancelamento: a nota JÁ estava
    # cancelada — típico da 2ª tentativa depois de uma resposta perdida.
    ja_estava_cancelada: bool = False
    # no E0840 do direto: o que a consulta dos eventos achou (sefin.CANCELADA, EM_ANALISE,
    # INDEFERIDA, SEM_CANCELAMENTO) ou None (não houve E0840, ou a consulta falhou).
    situacao: str | None = None

    @property
    def ambiguo(self) -> bool:
        """☠️ Não é "falhou": o pedido saiu e a resposta não veio. A SEFIN PODE ter registrado
        o cancelamento — confira a nota (consulta, caixa DF-e ou portal) antes de repetir."""
        return self.desfecho == sefin.AMBIGUO


def _dica_leiaute(msg: str | None, codigo: str | None, leiaute: str) -> str | None:
    """E1235 que cita o `finNFSe`, o `indDest` ou o `versao` é o SEFIN aplicando OUTRO pacote do
    XSD (§19) — o sinal de que o ambiente virou de leiaute antes da lib. A dica diz qual
    configurar; o `[E1235]` fica na frente, porque é por ele que quem chama classifica o erro."""
    if codigo != "E1235" or not msg:
        return msg
    # O leiaute nt009-sn (§8) leva regApIBSCBSSN/cAtvSN: num SEFIN cujo esquema ainda não os tem,
    # o E1235 cita um dos dois — a config forçou o leiaute antes de o ambiente aplicá-lo.
    if leiaute == LEIAUTE_NT009_SN and ("regApIBSCBSSN" in msg or "cAtvSN" in msg):
        return (f"{msg} — o SEFIN deste ambiente ainda não aplica os campos do Simples da NT 009 "
                f"(leiaute {LEIAUTE_NT009_SN}). Configure \"leiaute\": \"{LEIAUTE_NT009_R3}\" "
                f"até o pacote de esquemas com eles entrar no ar (docs §8)")
    if not leiaute_recusado(codigo, msg):
        return msg
    outro = outro_leiaute(leiaute, msg)
    return (f"{msg} — o SEFIN deste ambiente parece aplicar o leiaute {outro} do XSD; a DPS foi no "
            f"{leiaute}. Configure \"leiaute\": \"{outro}\" (docs §19)")


def _doc(tomador: dict[str, Any] | None) -> str:
    """O documento do tomador como a DPS o escreve (`dps.documento_tomador`). Até a 1.3.1 lia
    `cpf_cnpj`/`documento`, e a DPS lê `cpf_cnpj`/`cpf`/`cnpj`: com o tomador em `cnpj` ou
    `cpf`, a própria nota achada na SEFIN parecia OUTRA e o contador pulava o número dela (a
    nota saía de novo, duplicada); com `documento`, a DPS saía sem `<toma>` e comparava um
    documento que ela não tinha."""
    return dps.documento_tomador(tomador)


def mesma_nota(nfse_xml: str | None, valor: Any, tomador: dict[str, Any] | None,
               competencia: date | str | None = None) -> bool | None:
    """A NFS-e de `nfse_xml` é a nota que se está pedindo agora? Compara VALOR e DOCUMENTO
    do tomador — descrição fica de fora de propósito (reescrevê-la num reenvio não faz dela
    outra nota). None = não deu para conferir.

    `competencia` (os formatos de `emitir()`: `date` ou "AAAA-MM-DD"), quando informada, entra na
    comparação: a mensalidade de novembro e a de dezembro têm o mesmo valor e o mesmo tomador.
    Omitida, não se compara — um reenvio sem ela, feito no dia seguinte, continua sendo a mesma
    nota. Malformada, é `ValueError`: um False aqui diria "a nota não saiu"."""
    pedida = None if competencia is None else relogio.data_competencia(competencia)
    if not nfse_xml:
        return None
    try:
        raiz = etree.fromstring(nfse_xml.encode("utf-8"))
    except etree.XMLSyntaxError:
        return None
    v = raiz.find(".//{*}vServ")
    if v is None or not (v.text or "").strip():
        return None
    if Decimal(v.text.strip()) != dps.valor_decimal(valor):
        return False
    comp = (raiz.findtext(".//{*}dCompet") or "").strip()
    if pedida and comp and comp != pedida:
        return False
    toma = raiz.find(".//{*}toma")
    doc_xml = ""
    if toma is not None:
        for tag in ("CNPJ", "CPF"):
            el = toma.find(f"{{*}}{tag}")
            if el is not None and el.text:
                doc_xml = documentos.norm_documento(el.text)
                break
        el = toma.find("{*}NIF")
        if not doc_xml and el is not None and el.text:
            # Tomador do exterior (§22): o NIF se compara como a DPS o escreve (aparado), não
            # normalizado como CPF/CNPJ — e nunca contra um CPF/CNPJ.
            doc_xml = f"NIF:{el.text.strip()}"
    return doc_xml == (_doc(tomador) or exterior.identificacao(tomador))


class Emissor:
    """Ponto de entrada. `Emissor("config/cliente.json").emitir(...)`."""

    def __init__(self, config: str | Path | ClienteConfig, ambiente: str | None = None,
                 out_dir: str | Path = "out"):
        self.cfg = config if isinstance(config, ClienteConfig) else ClienteConfig.from_json(config)
        self.ambiente = ambiente or self.cfg.ambiente
        self.out_dir = Path(out_dir)

    def emitir(self, *, valor: Decimal | float | int | str, descricao: str,
               tomador: dict[str, Any] | None = None,
               numero: str | None = None, serie: str = "1",
               comercio_exterior: dict[str, Any] | None = None,
               imovel: dict[str, Any] | None = None,
               competencia: date | str | None = None) -> Nota:
        """Emite uma NFS-e. Pipeline (cada etapa é um módulo):
            1. montar a DPS (dps.montar_dps)        — lógica fiscal
            2. assinar (assinatura.assinar_dps)     — XMLDSIG
            3. idempotência + envio (sefin)         — mTLS
            4. (opcional) nota.danfse(path)         — PDF local
        `valor`: Decimal (recomendado), str ("1.262,90" ou "1262.90"), int ou float.
        `numero` (nDPS): se None, usa o contador do ambiente.
        `comercio_exterior`: o grupo comExt desta nota e a exportação (§22; ver `montar_dps`).
        `imovel`: o grupo IBSCBS/imovel desta nota — a locação 99.03 com as unidades e os
        ajustes da base, como o redutor social (§23; ver `montar_dps`).
        `competencia`: o `dCompet` da nota — `date` ou "AAAA-MM-DD". None = hoje em Brasília. Serve
        para a nota do mês anterior emitida depois da virada; no futuro, é recusada.

        Antes de montar a DPS, valida config + tomador (E-codes determinísticos) e
        levanta `ConfigError` — não adianta assinar/enviar uma DPS que o SEFIN vai rejeitar.
        """
        problemas = (self.cfg.validar(self._leiaute()) + validar_tomador(tomador)
                     + validar_retencao(self.cfg, tomador)    # E0204/E0237 (§15)
                     + exterior.validar_comercio_exterior(     # §22
                         comercio_exterior, tomador, self.cfg.servico.tributos,
                         self.cfg.servico.cNBS, r2=self._leiaute() in LEIAUTES_R2)
                     + _imovel.validar_imovel(                 # §23
                         imovel, self.cfg.servico, valor,
                         nt009=self._leiaute() in LEIAUTES_NT009,
                         max_ajustes=_imovel.max_ajustes(self._leiaute())))
        if self.ambiente not in ("homologacao", "producao"):
            problemas.append(
                f"ambiente inválido: {self.ambiente!r} (use 'homologacao' ou 'producao')"
            )
        d_comp, erro_comp = relogio.ler_competencia(competencia)
        if erro_comp:
            problemas.append(erro_comp)
        try:
            if dps.valor_decimal(valor) <= 0:
                problemas.append("valor do serviço deve ser maior que zero")
        except ValueError as e:
            problemas.append(str(e))
        if problemas:
            raise ConfigError("config inválida para emissão:\n  - " + "\n  - ".join(problemas))

        do_contador = numero is None
        numero = numero or self._proximo_numero()
        leiaute = self._leiaute()
        # Na produção a versão do leiaute escolhe o endpoint (§19: 1.01 → /SefinNacional,
        # 1.02 → /v2), e a idempotência pergunta ao mesmo endpoint que vai receber a DPS.
        clientes: dict[str, sefin.SefinClient] = {}

        def cliente_de(lei: str) -> sefin.SefinClient:
            v = versao_do_leiaute(lei)
            if v not in clientes:
                clientes[v] = self._sefin_client(v)
            return clientes[v]

        cliente = cliente_de(leiaute)

        # Idempotência: se a DPS já foi emitida, não reemite — recupera a nota (§5).
        for _ in range(MAX_NUMEROS_PULADOS + 1):
            idd = dps.id_dps(self.cfg, numero, serie)
            logger.info("emitindo id_cliente=%s ambiente=%s nDPS=%s idDps=%s",
                        self.cfg.id, self.ambiente, numero, idd)
            if not cliente.verificar_dps(idd):
                break
            chave = cliente.consultar_dps(idd)
            xml = self._buscar_xml(cliente, chave)
            if do_contador:
                # ☠️ Até a 1.1.0 o contador NÃO andava aqui: depois de um envio sem resposta,
                # toda emissão seguinte caía nesta DPS e voltava "já emitida", para sempre.
                self._commit_numero(numero)
                if mesma_nota(xml, valor, tomador, d_comp) is False:
                    # O número está tomado por OUTRA nota (contador atrasado) → o próximo.
                    logger.warning("nDPS %s já é de outra nota (chave=%s) — pulando", numero, chave)
                    numero = self._proximo_numero()
                    continue
            return self._nota_recuperada(idd, chave, xml)
        else:
            raise ConfigError(f"o contador de nDPS está {MAX_NUMEROS_PULADOS}+ números atrás das "
                              f"notas já emitidas — ajuste {self._contador_path()}")

        def enviar(leiaute: str) -> sefin.RespostaSefin:
            xml = dps.montar_dps(self.cfg, numero=numero, valor=valor, descricao=descricao,
                                 tomador=tomador, ambiente=self.ambiente, serie=serie,
                                 comercio_exterior=comercio_exterior, imovel=imovel,
                                 leiaute=leiaute, d_comp=d_comp)
            xml_assinado = assinatura.assinar_dps(
                xml, pkcs12_data=self._pkcs12(), senha=self.cfg.certificado.senha,
            )
            return cliente_de(leiaute).emitir(xml_assinado)

        resp = enviar(leiaute)
        # A VIRADA DE LEIAUTE (§19): o SEFIN trocou de pacote do XSD antes da lib. A recusa de
        # esquema não cria nota, então a mesma DPS (mesmo nDPS, mesmo Id) vai de novo no outro
        # leiaute (`outro_leiaute`, que lê a recusa) — uma vez só. Leiaute forçado na config não
        # vira: quem forçou decide.
        if not resp.ok and not self.cfg.leiaute and leiaute_recusado(resp.erro_codigo,
                                                                     resp.erro_msg):
            outro = outro_leiaute(leiaute, resp.erro_msg)
            logger.warning("idDps=%s: o SEFIN de %s recusou o leiaute %s (E1235 citando o "
                           "finNFSe/indDest/versao) — reenviando no %s", idd, self.ambiente,
                           leiaute, outro)
            segunda = enviar(outro)
            if segunda.ok or not leiaute_recusado(segunda.erro_codigo, segunda.erro_msg):
                # O esquema passou (mesmo que uma regra de negócio recuse a nota): é ele que o
                # SEFIN aplica agora. As próximas emissões já saem nele.
                self._gravar_leiaute(outro)
                resp, leiaute = segunda, outro

        if resp.ok:                       # incrementa o contador SÓ após emissão confirmada
            self._commit_numero(numero)
            logger.info("emitida: nNFSe=%s chave=%s", resp.numero_nfse, resp.chave_acesso)
        else:
            logger.warning("falha na emissão idDps=%s: [%s] %s",
                           idd, resp.erro_codigo, resp.erro_msg)
        return Nota(
            status="ok" if resp.ok else "erro",
            emitida=resp.ok,
            id_cliente=self.cfg.id,
            numero_nfse=resp.numero_nfse or (_chave.numero_da_chave(resp.chave_acesso)
                                             if resp.ok else None),
            chave_acesso=resp.chave_acesso,
            nfse_xml=resp.nfse_xml,
            id_dps=idd,
            erro_msg=_dica_leiaute(
                f"[{resp.erro_codigo}] {resp.erro_msg}" if resp.erro_codigo else resp.erro_msg,
                resp.erro_codigo, leiaute),
            erros=resp.erros,
            alertas=resp.alertas,
        )

    def consultar(self, chave: str) -> Nota | None:
        """A NFS-e da `chave`, com o XML (para o DANFSe); None se a chave não existe."""
        ch = _chave.limpar(chave)
        xml = self._sefin_client(self._versao()).consultar_nfse(ch)
        if xml is None:
            return None
        return Nota(status="ok", emitida=True, id_cliente=self.cfg.id, chave_acesso=ch,
                    nfse_xml=xml, numero_nfse=self._numero(xml, ch))

    def cancelar(self, chave: str, *, justificativa: str, motivo: int = 1,
                 modo: str = "direto",
                 prazo_s: float | None = PRAZO_CANCELAMENTO_S,
                 conferir_emitente: bool = True,
                 versao: str | None = None) -> ResultadoEvento:
        """Cancela a NFS-e (`modo="direto"`, e101101) ou pede a análise fiscal do
        cancelamento (`modo="analise"`, e101103 — para municípios que não aceitam o direto).

        `motivo`: 1=Erro na Emissão · 2=Serviço não Prestado · 9=Outros. `justificativa`:
        15 a 255 caracteres. Valida antes de assinar e levanta `ConfigError` — inclusive
        quando a chave é de uma nota de OUTRO emitente (não é do prestador da config).

        Um pedido só, sem retentativa. O `desfecho` separa o que a SEFIN recusou
        (`RECUSADO`), o que nem saiu (`NAO_ENVIADO`) e o que saiu sem resposta (`AMBIGUO`,
        também quando passa de `prazo_s` segundos de relógio): no ambíguo, CONFIRA a nota
        antes de repetir. No direto, o E0840 ("já vinculado") é conferido nos eventos da nota
        (`situacao`): com um evento que cancela, `ok=True`, `cancelada=True`,
        `ja_estava_cancelada=True` e `desfecho=REGISTRADO`; só com o pedido de análise (ou a
        análise indeferida), `ok=False` e `desfecho=RECUSADO` — a nota segue válida; sem
        evento nenhum achado ou com a consulta falhando, `desfecho=AMBIGUO` (a consulta de
        evento da produção não acha, logo depois, um cancelamento recém-registrado).

        `conferir_emitente=False` aceita a chave de outro emitente (pedido por procuração,
        autor ≠ emitente) — se a SEFIN aceita, decide ela.

        `versao`: a do pedido de evento e a do endpoint (§19) — None = a do leiaute desta config
        (na produção, 1.02 vai a /v2). Para a nota emitida na OUTRA versão, informe a dela."""
        if self.ambiente not in ("homologacao", "producao"):
            raise ConfigError(f"ambiente inválido: {self.ambiente!r}")
        ch = _chave.limpar(chave)
        versao = versao or self._versao()
        xml = eventos.montar_cancelamento(
            chave=ch, autor=self.cfg.prestador.cnpj, motivo=motivo,
            justificativa=justificativa, ambiente=self.ambiente, modo=modo,
            conferir_emitente=conferir_emitente, versao=versao,
        )
        assinado = assinatura.assinar_xml(xml, "infPedReg", pkcs12_data=self._pkcs12(),
                                          senha=self.cfg.certificado.senha)
        logger.info("cancelando id_cliente=%s ambiente=%s modo=%s", self.cfg.id,
                    self.ambiente, modo)
        cliente = self._sefin_client(versao)
        r = (cliente.registrar_evento(ch, assinado, prazo_s=prazo_s) if prazo_s is not None
             else cliente.registrar_evento(ch, assinado))
        erro_msg = f"[{r.erro_codigo}] {r.erro_msg}" if r.erro_codigo else r.erro_msg
        if not r.ok and modo == "direto" and r.ja_vinculado:
            sit, explicacao = sefin.conferir_e0840(cliente, ch)
            logger.info("cancelamento: E0840, situação conferida = %s", sit)
            if sit == sefin.CANCELADA:
                return ResultadoEvento(ok=True, chave_acesso=ch, modo=modo, cancelada=True,
                                       ja_estava_cancelada=True, erro_codigo=r.erro_codigo,
                                       erro_msg=erro_msg, erros=r.erros,
                                       desfecho=sefin.REGISTRADO, situacao=sit)
            return ResultadoEvento(ok=False, chave_acesso=ch, modo=modo,
                                   erro_codigo=r.erro_codigo,
                                   erro_msg=f"[{r.erro_codigo}] {explicacao}", erros=r.erros,
                                   desfecho=(sefin.RECUSADO if sit in (sefin.EM_ANALISE,
                                                                       sefin.INDEFERIDA)
                                             else sefin.AMBIGUO),
                                   situacao=sit)
        if not r.ok:
            logger.warning("evento %s: [%s] %s", r.desfecho, r.erro_codigo, r.erro_msg)
        return ResultadoEvento(
            ok=r.ok, chave_acesso=ch, modo=modo, cancelada=r.ok and modo == "direto",
            evento_xml=r.evento_xml, erro_codigo=r.erro_codigo, erro_msg=erro_msg,
            erros=r.erros, desfecho=r.desfecho,
        )

    def sincronizar_dfe(
        self, nsu: int = 0, *, max_paginas: int = 20, prazo_s: float | None = None,
        ao_receber_pagina: Callable[[list[dfe.DocumentoDfe], int], None] | None = None,
    ) -> dfe.RespostaDfe:
        """Lê a caixa postal DF-e do CNPJ do prestador a partir do `nsu` (guarde o
        `ultimo_nsu` da resposta para a próxima vez). `prazo_s` (teto de relógio) e
        `ao_receber_pagina` (gravar à medida): ver `dfe.sincronizar`."""
        return dfe.sincronizar(self._sefin_client(), self.cfg.prestador.cnpj, nsu,
                               max_paginas=max_paginas, prazo_s=prazo_s,
                               ao_receber_pagina=ao_receber_pagina)

    def consultar_convenio(self, codigo_municipio: str | None = None) -> dict[str, Any] | None:
        """Os parâmetros do convênio do município (por padrão, o do prestador) com o
        ambiente nacional — `aderenteAmbienteNacional == 1` quer dizer que ele emite pela
        SEFIN Nacional. None se o município não tem convênio."""
        return self._sefin_client().parametros_convenio(
            codigo_municipio or self.cfg.prestador.codigo_municipio)

    def consultar_aliquota(self, codigo_servico: str, competencia: str | None = None, *,
                           codigo_municipio: str | None = None) -> list[dict[str, Any]]:
        """As alíquotas que o município (por padrão, o do prestador) parametrizou para o
        `codigo_servico` (`00.00.00.000`) na `competencia` (AAAA-MM-DD; sem ela, o
        histórico). Lista vazia = o município não administra esse código."""
        return self._sefin_client().aliquotas(
            codigo_municipio or self.cfg.prestador.codigo_municipio, codigo_servico,
            competencia)

    # ── internos ──────────────────────────────────────────────────────────────
    def _nota_recuperada(self, idd: str, chave: str | None, xml: str | None) -> Nota:
        logger.info("DPS %s já emitida — recuperada chave=%s (não reemite)", idd, chave)
        erro = None
        if not chave:
            erro = ("DPS já emitida, mas a chave não pôde ser recuperada — "
                    "consulte a nota no portal")
            logger.warning("DPS %s já emitida, mas consultar_dps não devolveu a chave", idd)
        return Nota(status="ja_emitida", emitida=True, id_cliente=self.cfg.id,
                    chave_acesso=chave, nfse_xml=xml, numero_nfse=self._numero(xml, chave),
                    id_dps=idd, erro_msg=erro)

    @staticmethod
    def _numero(xml: str | None, chave: str | None) -> str | None:
        return (sefin._tag(xml, "nNFSe") if xml else None) or _chave.numero_da_chave(chave)

    @staticmethod
    def _buscar_xml(cliente: sefin.SefinClient, chave: str | None) -> str | None:
        """O XML da nota recuperada — sem ele não há DANFSe. Melhor esforço: falhar aqui
        não muda o fato de a nota existir."""
        if not chave:
            return None
        try:
            return cliente.consultar_nfse(chave)
        except Exception as e:  # noqa: BLE001
            logger.warning("nota %s existe, mas o XML não veio: %s", chave, e)
            return None

    def _leiaute_path(self) -> Path:
        return self.out_dir / f"leiaute_{self.ambiente}.txt"

    def _leiaute(self) -> str:
        """O leiaute desta emissão (§19): o que a config força; senão o que a última virada
        provou (gravado no `out_dir`); senão o padrão do ambiente."""
        if self.cfg.leiaute:
            return self.cfg.leiaute
        try:
            visto = self._leiaute_path().read_text(encoding="utf-8").strip()
        except OSError:
            visto = ""
        visto = normalizar_leiaute(visto)
        if visto in LEIAUTES_OFICIAIS:
            return visto
        return leiaute_do_ambiente(self.ambiente)

    def _versao(self) -> str:
        """A versão do leiaute desta config (§19) — a do pedido de evento e a do endpoint."""
        return versao_do_leiaute(self._leiaute())

    def _gravar_leiaute(self, leiaute: str) -> None:
        """Guarda o leiaute que o SEFIN aceitou. Melhor esforço: sem gravar, a próxima emissão
        só paga de novo uma recusa de esquema antes de sair."""
        try:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            tmp = self._leiaute_path().with_suffix(".tmp")
            tmp.write_text(leiaute, encoding="utf-8")
            tmp.replace(self._leiaute_path())
        except OSError as e:
            logger.warning("não consegui gravar o leiaute %s em %s: %s", leiaute,
                           self._leiaute_path(), e)

    def _contador_path(self) -> Path:
        return self.out_dir / f"numero_{self.cfg.id}_{self.ambiente}.txt"

    def _proximo_numero(self) -> str:
        """Próximo nDPS por ambiente (docs/conhecimento-fiscal.md §5). nDPS é só um
        contador INTERNO (≠ nNFSe, que o SEFIN atribui). Lê o contador persistido ou,
        na primeira vez, a semente `dados_nota.numero`. O incremento só acontece após
        emissão confirmada ou DPS achada na SEFIN (`_commit_numero`)."""
        arq = self._contador_path()
        if arq.exists():
            txt = arq.read_text(encoding="utf-8").strip()
            if txt:
                return txt
        return str(self.cfg.dados_nota.get("numero", "1"))

    def _commit_numero(self, numero: str) -> None:
        """Persiste o PRÓXIMO nDPS (numero+1), sem nunca recuar o contador."""
        self.out_dir.mkdir(parents=True, exist_ok=True)
        try:
            proximo = int(numero) + 1
            atual = self._proximo_numero()
            if atual.isdigit():
                proximo = max(proximo, int(atual))
            texto = str(proximo)
        except ValueError:
            texto = numero
        self._contador_path().write_text(texto, encoding="utf-8")

    def _pkcs12(self) -> bytes:
        """O PKCS#12 do certificado da config, lido pelo `Certificado` — o mesmo
        material na assinatura e no mTLS. Com cifra legada (§9), é o reembalado pelo
        fallback: até a 1.6.0 a assinatura e o mTLS reliam o arquivo original, e um .pfx que
        o `Certificado` abria dava "senha inválida" na emissão. Relido a cada chamada: um
        certificado renovado no disco vale na próxima operação."""
        return Certificado(self.cfg.certificado).carregar().pkcs12_bytes()

    def _sefin_client(self, versao: str | None = None) -> sefin.SefinClient:
        """`versao`: a do leiaute (§19) — escolhe o endpoint. None = o de sempre (o ADN e as
        consultas de parametrização não mudam de endereço)."""
        return sefin.SefinClient(
            ambiente=self.ambiente,
            pkcs12_data=self._pkcs12(),
            senha=self.cfg.certificado.senha,
            codigo_municipio=self.cfg.prestador.codigo_municipio,
            versao=versao,
        )
