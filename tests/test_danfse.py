"""Fase 6: geração local do DANFSe (danfse.py).

CI: mocka a `BrazilFiscalReport` (a render real precisa de um XML de NFS-e completo,
que carrega dado de cliente — não vai para o git). Local: se PYNFSE_TEST_NFSE_XML
apontar para um XML de NFS-e real, renderiza de verdade e checa o PDF.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from pynfsenacional import danfse
from pynfsenacional.emissor import Nota


def test_render_wira_a_lib(monkeypatch, tmp_path):
    capturado = {}

    class FakeDanfse:
        def __init__(self, xml):
            capturado["xml"] = xml

        def output(self, path):
            capturado["out"] = path
            Path(path).write_bytes(b"%PDF-1.4 fake")

    monkeypatch.setattr("brazilfiscalreport.danfse.Danfse", FakeDanfse)
    destino = tmp_path / "sub" / "nota.pdf"        # subdir inexistente: render deve criar
    out = danfse.render("<NFSe>conteudo</NFSe>", destino)

    assert capturado["xml"] == "<NFSe>conteudo</NFSe>"
    assert Path(out).read_bytes().startswith(b"%PDF")


def test_nota_danfse_sem_xml_levanta():
    nota = Nota(status="ok", emitida=True, id_cliente="x", nfse_xml=None)
    with pytest.raises(ValueError, match="sem XML"):
        nota.danfse("/tmp/x.pdf")


def test_nota_danfse_usa_render(monkeypatch, tmp_path):
    monkeypatch.setattr(danfse, "render", lambda xml, dest: f"RENDER({dest})")
    nota = Nota(status="ok", emitida=True, id_cliente="x", nfse_xml="<NFSe/>")
    assert nota.danfse(tmp_path / "n.pdf") == f"RENDER({tmp_path / 'n.pdf'})"
    assert nota.pdf_path is not None


@pytest.mark.skipif(not os.environ.get("PYNFSE_TEST_NFSE_XML"),
                    reason="defina PYNFSE_TEST_NFSE_XML p/ renderizar um DANFSe real")
def test_render_real(tmp_path):
    xml = Path(os.environ["PYNFSE_TEST_NFSE_XML"]).read_text(encoding="utf-8")
    pdf = danfse.render(xml, tmp_path / "real.pdf")
    data = Path(pdf).read_bytes()
    assert data[:4] == b"%PDF" and len(data) > 2000


# ── A linha dos totais aproximados (Lei 12.741; NT 008, nota 12 do item 2.4.5) ──────────────
GABARITO = Path(__file__).parent / "golden" / "gabarito_dps_assinado.xml"      # dados fictícios
TOTAIS = "Totais Aproximados dos Tributos cfe. Lei nº 12.741/2012: "


def _nfse(tot_trib: str) -> str:
    dps = GABARITO.read_text(encoding="utf-8").split("?>", 1)[1].strip()
    dps = dps.replace("<pTotTribSN>6.00</pTotTribSN>", tot_trib)
    assert tot_trib in dps
    return ('<NFSe xmlns="http://www.sped.fazenda.gov.br/nfse" versao="1.01">'
            f'<infNFSe Id="NFS{"3304557" + "2" * 43}"><nNFSe>1</nNFSe><ambGer>2</ambGer>'
            f"<valores><vLiq>150.00</vLiq></valores>{dps}</infNFSe></NFSe>")


@pytest.mark.parametrize("tot_trib, linha", [
    ("<pTotTribSN>13.50</pTotTribSN>", TOTAIS + "Alíquota no Simples Nacional: 13,50%"),
    ("<pTotTribSN>6</pTotTribSN>", TOTAIS + "Alíquota no Simples Nacional: 6,00%"),
    # o MEI não informa (indTotTrib) e o não optante traz as três esferas: a linha da BFR
    ("<indTotTrib>0</indTotTrib>", TOTAIS + "Federais: - ; Estaduais: - ; Municipais: -"),
    ("<pTotTrib><pTotTribFed>13.45</pTotTribFed><pTotTribEst>0.00</pTotTribEst>"
     "<pTotTribMun>4.18</pTotTribMun></pTotTrib>",
     TOTAIS + "Federais: 13,45% ; Estaduais: 0,00% ; Municipais: 4,18%"),
])
def test_linha_dos_totais_impressa_no_pdf(monkeypatch, tmp_path, tot_trib, linha):
    """Com a BrazilFiscalReport de verdade: se ela mudar por dentro, é aqui que aparece."""
    bfr = pytest.importorskip("brazilfiscalreport.danfse")
    escritos = []
    original = bfr.Danfse.multi_cell

    def espiao(self, *a, **k):
        escritos.append(k.get("text") or "")      # a medição (dry_run) passa por aqui também
        return original(self, *a, **k)

    monkeypatch.setattr(bfr.Danfse, "multi_cell", espiao)
    pdf = danfse.render(_nfse(tot_trib), tmp_path / "n.pdf")
    assert Path(pdf).read_bytes().startswith(b"%PDF")
    assert {t for t in escritos if TOTAIS in t} == {linha}


def test_classe_danfse_aceita_a_config_da_bfr(tmp_path):
    bfr = pytest.importorskip("brazilfiscalreport.danfse")
    pdf = danfse.classe_danfse()(xml=_nfse("<pTotTribSN>6.00</pTotTribSN>"),
                                 config=bfr.DanfseConfig(watermark_cancelled=True))
    assert pdf.data["complementary_info"]["approx_taxes"].endswith("Simples Nacional: 6,00%")
