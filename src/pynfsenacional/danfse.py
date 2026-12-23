"""Geração local do DANFSe (PDF) a partir do XML da NFS-e. Lib: `BrazilFiscalReport`.

Necessário porque a API de PDF do governo (ADN) é descontinuada em 01/07/2026
(NT-008/2026) — ver docs/conhecimento-fiscal.md §1. Geramos o PDF localmente, a
partir do XML devolvido pelo SEFIN.

Os 2 gotchas do §6 (rótulo "SEM VALIDADE JURÍDICA" por `tpAmb` ≠ `ambGer`; UF do
local da prestação resolvida pelo IBGE) **já vêm corrigidos upstream** na
`BrazilFiscalReport` ≥ 1.0 — não precisamos repetir os patches da referência PHP.

O que ela ainda não faz (até a 1.5.1): a linha dos totais de tributos do ME/EPP, que sai só com
traços. `classe_danfse()` a escreve como a NT 008 manda (nota 12 do item 2.4.5).
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from lxml import etree

NS = "http://www.sped.fazenda.gov.br/nfse"
_TOTAIS = "Totais Aproximados dos Tributos cfe. Lei nº 12.741/2012:"


def totais_do_simples(nfse_xml: str | bytes) -> str | None:
    """A linha dos totais aproximados do ME/EPP do Simples, que declara um percentual só
    (`totTrib/pTotTribSN`). None = a nota não o traz (não optante, MEI) e vale a linha da
    `BrazilFiscalReport`."""
    raiz = etree.fromstring(nfse_xml.encode("utf-8") if isinstance(nfse_xml, str) else nfse_xml)
    texto = (raiz.findtext(f".//{{{NS}}}totTrib/{{{NS}}}pTotTribSN") or "").strip()
    try:
        pct = Decimal(texto)
    except InvalidOperation:
        return None
    percentual = f"{pct:.2f}".replace(".", ",")
    return f"{_TOTAIS} Alíquota no Simples Nacional: {percentual}%"


def classe_danfse() -> Any:
    """A `Danfse` da `BrazilFiscalReport` com a linha dos totais do Simples. Mesma assinatura
    (`xml`, `config`): serve a quem precisa da própria `DanfseConfig`."""
    from brazilfiscalreport.danfse import Danfse

    class DanfseNacional(Danfse):  # type: ignore[misc]
        def __init__(self, xml: str | bytes, *args: Any, **kwargs: Any) -> None:
            self._totais_sn = totais_do_simples(xml)      # o __init__ da base já desenha
            super().__init__(xml, *args, **kwargs)

        def _draw_complementary_info(self) -> None:
            if self._totais_sn:
                self.data["complementary_info"]["approx_taxes"] = self._totais_sn
            super()._draw_complementary_info()

    return DanfseNacional


def render(nfse_xml: str, destino: str | Path) -> str:
    """Gera o PDF do DANFSe a partir do XML da NFS-e; devolve o caminho do PDF.

    `nfse_xml`: o XML da NFS-e devolvido pelo SEFIN (não o da DPS).

    Requer o extra opcional: `pip install PyNFSeNacionalGT[danfse]`.
    """
    try:
        danfse = classe_danfse()
    except ImportError as e:
        raise ImportError(
            "geração do DANFSe requer o extra opcional: pip install PyNFSeNacionalGT[danfse]"
        ) from e

    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    danfse(xml=nfse_xml).output(str(destino))
    return str(destino)
