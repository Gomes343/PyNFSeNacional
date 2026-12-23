"""Relógio único do pacote — fuso **America/Sao_Paulo** e margem de segurança (E0008).

Por que existe: o SEFIN roda no horário de Brasília; se `dhEmi` for gerado em UTC
(ou no fuso da máquina), a nota cai em **E0008** ("data de emissão posterior ao
processamento"). Toda data/hora fiscal da DPS passa por aqui.

⚠️ **E0008 tem uma SEGUNDA causa, e ela não é o fuso** (achada em 30/08/2026, em
produção). Fixar o fuso resolve o erro grosseiro de 3 horas, mas deixa a margem em ZERO:
`dhEmi` era o PISO do segundo corrente (`.replace(microsecond=0)`), então a única folga
era a fração de segundo já decorrida — entre 0 e 1s, sorteada a cada nota. Prova, nos
XMLs devolvidos pelo SEFIN nas 16 notas daquela noite: em **12 delas o `dhProc` caiu no
MESMO segundo do `dhEmi`**, e nas outras 4 apenas +1s. Estávamos sempre na fronteira.

E o relógio do SEFIN não é o nosso: medindo o header `Date` do IIS deles, o pool de
front-end aparece espalhado de ~0 a ~1s ATRÁS de nós. Quando a DPS é montada logo depois
da virada do segundo e cai num backend uns décimos atrasado, `dhEmi` fica no futuro DELES
→ E0008. É corrida, não erro determinístico: naquela noite bateu em 1 de 16 notas (~6%),
e a nota seguia perfeita — bastou o cliente reenviar. Por isso `dhEmi` agora nasce
**recuado de `MARGEM_E0008_S`**, em vez de depender da sorte do truncamento.

Além disso, este módulo é o **ponto de injeção** de tempo: a montagem da DPS aceita
`dh_emi`/`d_comp` opcionais; quando ausentes, vêm daqui. Os testes e o *golden harness*
(byte-diff contra o PHP) passam valores FIXOS — sem isso `dhEmi` varia a cada execução e
`DigestValue`/`SignatureValue` nunca batem. Um `momento` explícito é respeitado
LITERALMENTE, sem recuo, justamente para o golden continuar determinístico.

Formato de `dh_emi`: ISO 8601 com offset, igual ao `date('c')` da referência PHP
(ex.: ``2026-06-23T14:05:00-03:00`` — segundos, sem microssegundos).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _fuso_brasilia() -> tzinfo:
    """America/Sao_Paulo da base de fusos; sem a base (Windows sem o pacote `tzdata`), UTC-3
    fixo — que é o mesmo fuso desde 2019, quando o horário de verão acabou. Até a 1.6.0, sem a
    base, `import pynfsenacional` levantava `ZoneInfoNotFoundError`."""
    try:
        return ZoneInfo("America/Sao_Paulo")
    except (ZoneInfoNotFoundError, ValueError):
        return timezone(timedelta(hours=-3), "America/Sao_Paulo")


#: Fuso oficial do SEFIN Nacional (horário de Brasília).
FUSO_BRASILIA = _fuso_brasilia()

#: Segundos de recuo do `dhEmi` para não empatar com o relógio do SEFIN (E0008).
#: Era 5s, medidos contra um pool que andava de ~0 a ~1s atrás de nós. Em 29/11/2026 o
#: relógio do SEFIN amanheceu **7 a 8,5s ATRÁS** (header `Date` de sefin.nfse.gov.br e
#: www.nfse.gov.br; Google e gov.br batendo com o NTP) e a folga `dhProc − dhEmi`, que foi
#: ≥ +5s em TODAS as notas de 04 a 28/11, caiu para 0 a −2s: 10 de 45 notas de um lote e 3 de 4
#: pedidos avulsos em E0008, e a retentativa de 10s caía de novo — com o atraso FIXO, esperar
#: não ajuda, o `dhEmi` novo nasce tão "no futuro" quanto o anterior. 60s cobre um relógio
#: deles vários segundos fora sem depender de medida, e segue fiscalmente irrelevante: a
#: competência é MENSAL e a trava de meia-noite do `recuar` nunca deixa o dia mudar.
MARGEM_E0008_S = 60


def agora() -> datetime:
    """`datetime` *aware* no fuso de Brasília, sem microssegundos (como `date('c')`).

    É o "agora" honesto, SEM recuo — quem precisa da margem do E0008 é o `dh_emi`.
    """
    return datetime.now(FUSO_BRASILIA).replace(microsecond=0)


def recuar(momento: datetime, segundos: int = MARGEM_E0008_S) -> datetime:
    """Recua `momento` de `segundos` (truncando microssegundos) **sem cair no dia anterior**.

    A trava de meia-noite não é preciosismo: `dCompet` sai do mesmo dia que `dhEmi`, e
    recuar 5s às 00:00:02 do dia 1º jogaria a nota para o último dia do mês ANTERIOR —
    trocaria a COMPETÊNCIA (erro fiscal, que ninguém vê) para evitar um E0008 (que é só
    reenviar). Nesses poucos segundos por dia preferimos o risco antigo: `dhEmi` volta a
    ser 00:00:00, com margem zero.
    """
    recuado = (momento - timedelta(seconds=segundos)).replace(microsecond=0)
    meia_noite = momento.replace(hour=0, minute=0, second=0, microsecond=0)
    return max(recuado, meia_noite)


def dh_emi(momento: datetime | None = None) -> str:
    """Formata `dhEmi` (ISO 8601 com offset).

    `momento=None` → agora em Brasília **recuado de `MARGEM_E0008_S`**. Um `momento`
    explícito é usado LITERALMENTE (sem recuo): é assim que o golden fixa o valor.
    """
    if momento is None:
        return recuar(datetime.now(FUSO_BRASILIA)).isoformat()
    dt = momento if momento.tzinfo else momento.replace(tzinfo=FUSO_BRASILIA)
    return dt.replace(microsecond=0).isoformat()


def d_comp(momento: datetime | None = None) -> str:
    """Formata `dCompet` (`AAAA-MM-DD`). `momento=None` → hoje em Brasília.

    NÃO leva o recuo do `dh_emi`: a trava de meia-noite do `recuar()` garante que os dois
    nunca discordem do DIA, então a competência sai sempre do dia corrente.
    """
    dt = momento or agora()
    return dt.date().isoformat()


def data_competencia(competencia: date | str) -> str:
    """`date`, `datetime` ou "AAAA-MM-DD" → o texto do `dCompet`. Outra coisa é `ValueError`."""
    if isinstance(competencia, datetime):
        if competencia.tzinfo:          # 01/12 à 01:00 UTC ainda é 30/11 em Brasília
            competencia = competencia.astimezone(FUSO_BRASILIA)
        competencia = competencia.date()
    if not isinstance(competencia, date):
        try:
            competencia = datetime.strptime(competencia, "%Y-%m-%d").date()
        except (TypeError, ValueError):
            raise ValueError(
                f"competência deve ser uma data AAAA-MM-DD; recebido {competencia!r}") from None
    return competencia.isoformat()


def ler_competencia(competencia: date | str | None) -> tuple[str | None, str | None]:
    """A competência pedida pelo chamador → (`dCompet`, problema). None = sem pedido: vale a
    regra de sempre (`d_comp`). A competência pode ser passada, nunca depois de hoje."""
    if competencia is None:
        return None, None
    try:
        texto = data_competencia(competencia)
    except ValueError as e:
        return None, str(e)
    if texto > d_comp():                # AAAA-MM-DD: a ordem do texto é a das datas
        return None, f"competência {texto} está no futuro"
    return texto, None
