# CLAUDE.md — PyNFSeNacional

@AGENTS.md

> O `AGENTS.md` acima é para quem **usa** a biblioteca (campos fiscais, dúvida contábil). O restante
> deste arquivo é para quem a **desenvolve**.

> Guia de desenvolvimento deste repositório. **Antes de qualquer tarefa, leia
> [`docs/conhecimento-fiscal.md`](docs/conhecimento-fiscal.md)** — é onde mora a regra fiscal
> (estrutura da DPS, E-codes, numeração, DANFSe). E o [`docs/roadmap.md`](docs/roadmap.md) para o
> escopo e a ordem de build.

## O que é

Pacote Python público (MIT) que emite **NFS-e pela API SEFIN Nacional** (DPS) e gera o **DANFSe
localmente**. Publicado no GitHub e no PyPI. Feito por um contador da **GT Contabilidade**
(https://gtcontabilidade.com) — que emite NFS-e nacional em produção e abriu o conhecimento — para
a comunidade que emite pelo padrão nacional.

## Origem

- Este projeto **porta para Python puro** o conhecimento de uma **implementação de referência em
  PHP** (privada, fora deste repositório) que já emite em produção.
- Essa referência serve de **gabarito**: ao montar/assinar a DPS aqui, a saída é comparada byte a
  byte com a dela (ver `tests/golden/` e o roadmap), desriscando o ponto mais delicado
  (canonicalização XMLDSIG). O mantenedor aponta a referência via env `NFSE_PHP_REF` só ao
  regenerar o gabarito; o CI usa o XML já versionado e não precisa dela.
- Este repo é **autocontido e público** — **nada** de certificado, config real ou segredo entra no
  git (ver `.gitignore`). Dados de exemplo são fictícios.

## Princípio central: integrar, não reinventar

Não reimplementar criptografia. Cada peça tem uma lib madura do ecossistema fiscal Python; nós
costuramos e escrevemos só o que falta (transporte ao SEFIN + acabamento). Mapa no roadmap.

| Peça | Lib | Módulo |
|---|---|---|
| Montar/serializar XML da DPS | `lxml` | `dps.py` |
| Assinar XMLDSIG | `erpbrasil.assinatura` | `assinatura.py` |
| Ler `.pfx` A1 | `cryptography` | `certificado.py` |
| Transporte mTLS SEFIN | `requests` + próprio | `sefin.py` |
| Cancelamento (eventos) | `lxml` + `assinatura.py` | `eventos.py` |
| Distribuição DF-e (ADN) | `requests` + próprio | `dfe.py` |
| DANFSe (PDF) | `BrazilFiscalReport` | `danfse.py` |
| Orquestração + CLI | — | `emissor.py`, `cli.py` |

## Estrutura

```
src/pynfsenacional/  # o pacote (config/cert/dps/assinatura/sefin/danfse/cli — pipeline completo)
docs/                # conhecimento-fiscal.md (regra) + roadmap.md (plano)
examples/            # config-exemplo.jsonc (fictício) + emitir_exemplo.py
tests/               # smoke + (futuro) testes de DPS/assinatura contra gabarito
```

## Como desenvolver

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                     # smoke
ruff check .               # lint
```

## Estado atual

**Lançado (1.x) — pipeline completo, em produção real.** Todas as peças estão implementadas; `Emissor.emitir()` roda
ponta a ponta: **validar → montar DPS → assinar → transporte mTLS → Nota** (+ `nota.danfse()`).

- `config.py` — dataclasses + `validar()` (E-codes) + loader tolerante. ✅
- `certificado.py` — leitura do `.pfx` via `cryptography` (+ fallback cifra legada §9, senha pelo
  stdin; `pkcs12_bytes()` leva o material lido à assinatura e ao mTLS; `tipo_documento`). ✅
- `dps.py` — `montar_dps`/`id_dps`; o C14N do `infDPS` bate **byte-a-byte** com o PHP (golden). ✅
  - **Fix 25/06/2026:** a `<IM>` (Inscrição Municipal) saía DEPOIS do `<regTrib>` dentro de `<prest>`,
    violando a ordem do XSD (AnexoI) → **E1235** para todo prestador COM inscrição municipal. O golden
    (config sem IM) não pegava; pegou o **harness de paridade** do sistema consumidor, que diffa o
    infDPS contra a implementação de referência em PHP. Corrigido (IM antes do regTrib) + regressão
    `test_inscricao_municipal_vem_antes_do_regtrib`. ✅ Publicado na **v0.2.0** (junto com o bloco de
    endereço do tomador); a v0.1.0 do PyPI tem o bug da IM — pinar **≥0.2.0**.
  - **Feature 30/06/2026:** o `<toma>` passou a emitir os campos OPCIONAIS do tomador — `IM`,
    `<end>` (endereço nacional, bloco atômico), `<fone>`, `<email>` — na ordem do XSD (CPF|CNPJ →
    IM → xNome → end → fone → email; `end` = endNac(cMun,CEP) → xLgr → nro → xCpl? → xBairro).
    Aditivo: sem esses campos o XML é idêntico (golden segue bate-byte). Espelha o `buildTomador`
    do PHP de referência. Helper `_montar_end_toma` (atômico: omite o `end` inteiro se incompleto).
    Validado em homologação real (SEFIN aceitou `<toma>` com `<end>`+`<fone>`).
  - **Fix 24/07/2026 (MEI):** `opSimpNac=2` (MEI) tinha a mesma DPS do ME/EPP (`opSimpNac=3`) —
    errado. MEI é **isento** do valor aproximado dos tributos (**Decreto 8.264/2014**): `totTrib` usa
    `indTotTrib=0` (não `pTotTribSN`) e `regTrib` **omite** `regApTribSN`. Chaveamento no motor
    (`dps.py` `regTrib`/`totTrib`) + validador só exige `pTotTribSN` p/ `opSimpNac==3`. Regra em
    `docs/conhecimento-fiscal.md §3 "MEI"`; testes `test_mei_usa_indtottrib_e_omite_regaptribsn` e
    `test_mei_nao_exige_ptottribsn`. Descoberto no XML real do EmissorWeb de um MEI (Ibirité/MG).
  - **v0.5.0 (19/08/2026) — a IM é OPCIONAL de verdade.** Quem decide se a `<IM>` do prestador vai
    na DPS é o **CNC do município, POR CNPJ** (não por cidade): tem IM no CNC → mandar (senão
    **E0116**); não tem → **omitir** (mandar dá **E0120**). Dois prestadores da MESMA cidade podem
    exigir coisas opostas. Bug corrigido no caminho: IM com string em branco (`"   "`) emitia
    `<IM></IM>` **vazio** — agora só entra se sobrar dígito (`test_prestador_sem_im_omite_o_elemento`),
    e o `validar()` **recusa** IM sem dígito significativo (IM de enfeite vira nota real com dado
    falso). A omissão atômica do endereço do tomador passou a **logar WARNING** com os nomes dos
    campos que faltaram (nunca os valores). Regra completa em `docs/conhecimento-fiscal.md` §10–§13.
  - **Regime Regular + ISS retido (18/10/2026, publicado na v1.1.0):** `cNBS`, `tpRetPisCofins`,
    `pTotTrib`, grupo `IBSCBS` (classificação) e `tpRetISSQN=2` com `validar_retencao` (E0204/E0237),
    todos opcionais por config; `regApTribSN` virou exclusivo do ME/EPP (E0162). Alvo: a DPS que o
    PORTAL monta para um prestador do Lucro Presumido e o SEFIN autorizou — `tests/test_regime_regular.py`
    bate o C14N com ela e pina os hashes do Simples/MEI de antes. Regra em `docs/conhecimento-fiscal.md`
    §8, §12, §14 e §15.
- `assinatura.py` — `assinar_dps` via `erpbrasil.assinatura`; mesmo `DigestValue` do gabarito. ✅
- `sefin.py` — transporte mTLS (`requests-pkcs12`, P12 direto), `POST /nfse`, `verificarDps`.
  **mTLS validado ao vivo** em homologação (handshake + `HEAD /dps`, read-only). ✅
  Desde a 1.2.0 confere o certificado do SERVIDOR (cadeia pública; os endpoints de município
  ficam sem conferência por padrão), devolve TODOS os erros e explica o HTTP sem E-code.
- **1.2.0 (31/10/2026) — ciclo de vida da nota:** `Emissor.consultar` (`GET /nfse/{chave}`),
  `Emissor.cancelar` (`eventos.py`, e101101/e101103 — o pedido é byte a byte o da referência PHP)
  e `Emissor.sincronizar_dfe` (`dfe.py`, caixa postal do ADN por NSU). Validados ao vivo em
  homologação. O contador de nDPS deixou de travar no `ja_emitida` (compara valor + tomador da
  nota achada) e o valor passou a `Decimal`. Regra em `docs/conhecimento-fiscal.md` §5, §16–§18.
- **1.13.3 (29/12/2026) — E0859:** nos leiautes da NT 009, com CST de não tributação do IBS/CBS
  (`config.CST_IBSCBS_SEM_CINDOP`, só o 410 medido), o `cIndOp` fica de fora; no de produção
  (`20260209`) ele segue obrigatório. `validar(leiaute=)` recebe o leiaute que a DPS vai usar.
  Regra em `docs/conhecimento-fiscal.md` §8. PR #6.
- **1.13.2 (23/12/2026):** a linha dos totais de tributos do ME/EPP no DANFSe («Alíquota no Simples
  Nacional: x%», NT 008 nota 12), por `danfse.classe_danfse()` — subclasse que troca o texto antes de
  a BFR desenhar. Sai quando a `BrazilFiscalReport` ler o `pTotTribSN`.
- **1.13.1 (23/12/2026):** `mesma_nota(competencia=)` aceita `date` como o `emitir()`
  (`relogio.data_competencia`); na 1.13.0 um `date` dava `False` para a própria nota.
- **1.13.0 (23/12/2026) — teto no `signxml` e competência na emissão:** o `signxml` 5.5.1
  (19/12/2026) recusa SHA-1 e a instalação nova não assinava: `signxml>=4,<5.5.1`. O teto sai quando
  o `erpbrasil.assinatura` contornar a recusa (ele desliga só o `check_deprecated_methods`; a da
  5.5.1 é outra, em `signxml/algorithms.py`) ou o SEFIN aceitar SHA-256. `emitir(competencia=)`/`--competencia` levam o
  `dCompet`; informada, entra no `mesma_nota` (omitida, não se compara). PRs #3, #4 e #5.
- **1.12.0 (09/12/2026) — a v1.02 na PRODUÇÃO, por config:** endpoints novos desde 08/12/2026
  (`https://sefin.nfse.gov.br/v2`, mesmo swagger, outra base; o ADN de contribuintes não tem /v2).
  A versão do leiaute escolhe o endpoint (`sefin.resolver_endpoint(..., versao=)`,
  `SefinClient(versao=)`); o `Emissor` pergunta a idempotência, envia, consulta e cancela no endpoint
  da versão do leiaute da config, e `cancelar(versao=)` leva a nota da outra versão ao dela. O
  `nt009-r3` virou **`20261208`** (pacote oficial, sha256 pinado em `tests/xsd/20261208/`; o nome
  velho segue aceito). Na v1.02 o `gAjusteBCLocImoveis` vai a **10** por unidade
  (`imovel.max_ajustes`). O padrão da produção segue v1.01 byte a byte; `"leiaute": "20261208"` leva
  à v1.02. Regra em `docs/conhecimento-fiscal.md` §19 ("A v1.02 na PRODUÇÃO").
- **1.11.0 (07/12/2026) — a homologação na v1.02:** no mesmo endpoint, a produção restrita
  passou a recusar `versao="1.01"` na DPS e no pedido de evento (E1235 `TVerNFSe`). Leiaute novo
  `nt009-r3` (`LEIAUTE_NT009_R3`, padrão da homologação) = a DPS do Release 2 com `versao="1.02"`
  (`config.versao_do_leiaute`); o `nt009-sn` também vai em 1.02; o `pedRegEvento` leva a versão do
  ambiente (`montar_cancelamento(versao=)` força). A virada reconhece a recusa do `versao` (1.01 →
  `nt009-r3`; 1.02 → produção). XSD de teste NÃO oficial em `tests/xsd/nt009-r3/` (o `20261124`
  com o `TVerNFSe` em `1\.02`: o pacote v1.02 não estava publicado). A produção segue no
  `20260209` com 1.01, byte a byte (golden e hashes intactos). Provado ao vivo em homologação:
  emissão e cancelamento de dois ME/EPP (João Pessoa e São Paulo), chave nova da §2.17. Junto, o id
  da DPS na URL de `/dps/{id}` sem o prefixo `DPS` (E2400). Regra em
  `docs/conhecimento-fiscal.md` §19.
- **1.10.0 (05/12/2026) — Release 2 da NT 009 como leiaute da homologação:** pacote
  `20261124` em `tests/xsd/` e `LEIAUTE_NT009_R2` como padrão da homologação (a produção segue no
  `20260209`, byte a byte: hashes pinados e golden intactos). No Release 2 o `indDest` sai do grupo
  IBSCBS e vira obrigatório no `infDPS`, depois do `toma`, em toda DPS; o `comExt` perde o
  `vServMoeda` e ganha `nFatura`/`vFatura`/`nDUIMP`/`nDUE`/`nContCambio` e o modo 5; a virada
  (`leiaute_recusado`/`outro_leiaute`) reconhece o E1235 do `indDest`; o `nt009-sn` foi refeito sobre
  o `20261124`. Regra em `docs/conhecimento-fiscal.md` §19 e §22.
  **Cronograma real (portal, 04/12/2026):** Releases 1–3 em produção em **07/12/2026**, em
  ENDPOINTS NOVOS com o leiaute **1.02** (URLs só em 07/12); os endpoints v1.01 seguem no
  `20260209`. Os campos do Simples (§8) só no **Release 4, em 24/12/2026**. Pendente para 07/12:
  o pacote v1.02, as URLs novas, `versao="1.02"` e a chave nova (série + 4 alfanuméricos, §2.17 —
  `chave.py` já lê). Pendente para 24/12: trocar o `nt009-sn` pelo pacote oficial do Release 4.
- **1.9.1 (29/11/2026) — margem do E0008 de 5s para 60s:** o relógio do SEFIN ficou 7 a 8,5s
  atrás e a margem de 5s virou E0008 em rajada (§ E0008 causa 3 em `docs/conhecimento-fiscal.md`).
- **1.9.0 (25/11/2026) — tomador no exterior e exportação de serviço:** `nif`/`motivo_sem_nif`
  + `endExt` no tomador, `comercio_exterior` por nota (`serv/comExt`) e `tribISSQN=3` com
  `cPaisResult`, validados pelo Anexo I v1.01; sequência conferida contra duas notas reais do Emissor
  Web. Módulo `exterior.py`, regra em `docs/conhecimento-fiscal.md` §22, `tests/test_exterior.py`.
- **1.9.0 (25/11/2026, preparação para a NT 009, então anunciada para a produção em 01/12 — o real é 07/12, em endpoints novos) — locação de imóvel e virada de leiaute:** `imovel=` em `emitir`/`montar_dps`
  monta o `IBSCBS/imovel` (locação 99.03 com copropriedade, unidades por CIB ou endereço e os ajustes da
  base, entre eles o redutor social), com as RN do Anexo I da NT 009 (E0928–E0966, E1547) em `imovel.py`;
  e a virada automática de leiaute (E1235 citando o `finNFSe` → a mesma DPS no outro). Regra em
  `docs/conhecimento-fiscal.md` §19 e §23; testes `tests/test_imovel.py` e `tests/test_virada_leiaute.py`.
- **1.8.0 (17/11/2026) — o Simples no IBS/CBS (NT 009 §2.4):** `regime.regApIBSCBSSN` e
  `servico.cAtvSN`, com as RN 313, 449 e 451–453 do Anexo VI, no leiaute `nt009-sn` (só por config;
  nos outros a DPS não muda). Regra em `docs/conhecimento-fiscal.md` §8 e §19.
- **1.7.0 (06/11/2026) — robustez (revisão adversarial):** o pedido de evento tem `desfecho`
  (`registrado`/`recusado`/`nao_enviado`/`ambiguo`) e não levanta por rede; E0840 no direto = já
  cancelada; teto de relógio (`prazo_s`) no cancelamento e na caixa DF-e (que grava por página,
  nomeia o evento `<chave>_ev<NSU>.xml` e guarda os bytes do XML); `Certificado.tipo_documento`
  (e-CNPJ × e-CPF), CN sem ":" e SAN, senha do fallback legado pelo stdin e `pkcs12_bytes()` até a
  assinatura e o mTLS; E0392 e tamanhos do XSD no evento; 404 do ADN conferido; ADN sempre com
  conferência do servidor; `tzdata` no Windows; pisos que assinam + célula "mínimas" e Windows no
  CI; release só com CI verde, tag no `main` e versão batendo. Versão = constante em `__init__.py`.
- **1.6.0 (05/11/2026) — `pAliq`:** a alíquota do ISS retido do ME/EPP (E0621/E0628/E0625, teto 5%),
  último filho do `tribMun`; sem o campo a DPS não muda. Regra em `docs/conhecimento-fiscal.md` §15.
- **1.5.0 (05/11/2026) — parametrização do município:** `Emissor.consultar_convenio` e
  `Emissor.consultar_aliquota` (ADN, só GET; 404 = não há). Regra em `docs/conhecimento-fiscal.md` §21.
- **1.4.0 (05/11/2026) — Atividade/Evento:** `servico.evento` monta o `serv/atvEvento`, obrigatório no
  item 12 da lista (E0390); `validar_evento` confere antes. Regra em `docs/conhecimento-fiscal.md` §20.
- **1.3.2 (03/11/2026) — o tomador na conferência do `ja_emitida`:** `mesma_nota` lia o documento do
  tomador em `cpf_cnpj`/`documento` e a DPS em `cpf_cnpj`/`cpf`/`cnpj`; com `cnpj`/`cpf`, a própria nota
  já emitida parecia OUTRA e era reenviada em número novo. Uma leitura só: `dps.documento_tomador`.
- **1.3.1 (01/11/2026) — a recusa da caixa DF-e:** `dfe.sincronizar` lia `REJEICAO` como caixa vazia
  (`parcial=False`, `erro=None`); hoje devolve `rejeitada=True`, `parcial=True`, `erros` e o motivo em
  `erro` ("[E2245] Não há procuração…", HTTP 400 medido em produção). Campos novos, nada removido.
- **1.3.0 (31/10/2026) — NT 009, os dois leiautes do XSD (em testes até a produção virar):** a homologação aplica o pacote da
  NT 009 (20/10/2026) e a produção o de 09/02/2026 — mesma `versao="1.01"`. `montar_dps` escolhe
  pelo ambiente (`config.leiaute_do_ambiente`; a config força com `"leiaute"`), e a DPS de produção
  saiu idêntica byte a byte (hashes pinados + golden com `leiaute=LEIAUTE_PRODUCAO`, que é o que a
  referência PHP monta). Os XSDs oficiais estão em `tests/xsd/` e `tests/test_leiaute.py` valida
  toda variante contra o do seu leiaute. Validado ao vivo em homologação, inclusive o Simples COM o
  grupo IBS/CBS. Regra em `docs/conhecimento-fiscal.md` §19 (e §8: E0322, Anexo VIII, Simples na integral `000001`).
- `danfse.py` — DANFSe local via `BrazilFiscalReport` ≥ 1.0 (validado com XML de NFS-e real). ✅
- `cli.py` — `nfse-nacional emitir` (`--pdf`/`--xml-out`/`--verbose`); logging com redação. ✅

**Emissão real VALIDADA em homologação** (24/06): com um certificado A1 real (Simples Nacional, RJ) o
SEFIN devolveu o `nNFSe` + a chave de 50 díg e o DANFSe foi gerado localmente. (No caminho, corrigido o
**E1229**: faltava o prolog `<?xml encoding="UTF-8"?>` no XML assinado.)

**DANFSe é dependência OPCIONAL** (`pip install PyNFSeNacionalGT[danfse]`): o núcleo de emissão usa só
deps permissivas; a `BrazilFiscalReport` (LGPL-3.0 pelo LICENSE/README upstream — o classifier AGPL do
pyproject deles parece engano) só entra para gerar o PDF. Import lazy em `danfse.py`.

**Publicado:** repo em github.com/Gomes343/PyNFSeNacional e pacote no PyPI (`PyNFSeNacionalGT`) —
release por tag `vX.Y.Z` (PyPI via Trusted Publishing + Release do GitHub, sem token no repo).
**Em aberto:** (1) endurecimento a partir de mais emissões reais; (2) grupo IBS/CBS do **Simples**
(01/01/2027): os campos `regApIBSCBSSN`/`cAtvSN` da NT 009 estão no leiaute `nt009-sn` (só por
config, com XSD de teste NÃO oficial em `tests/xsd/nt009-sn/` = o `20261124` + os dois campos);
falta o pacote oficial do **Release 4 (24/12/2026)** (trocar a pasta e dar ao leiaute a data dele),
o optante pendente (`opSimpNac=4`) e os casos não cobertos do grupo; (3) reportar o classifier de
licença errado upstream; (4) a **v1.02 na produção** (1.12.0, por config `"leiaute": "20261208"`):
1ª emissão real em `/v2` + cancelamento direto PROVADOS em 09/12/2026 (§19); o `/v2` também cancela
a nota 1.01 (medido em 23/12/2026; o contrário não: E1235). Falta tornar o `20261208` o padrão da produção antes da descontinuação da v1.01 (sem data;
adequar até 01/01/2027); (5) evento de substituição.

Tooling: `pip install -e ".[dev]"` (deps instalam no 3.10–3.14), lock com hashes
(`requirements-dev.txt`), CI (`.github/workflows/ci.yml`), release por tag (`release.yml`).
Testes: `pytest` (passa inteiro, +2 skip locais), `ruff check .`, `mypy --strict` — tudo verde.

## Regras

- **Nunca** commitar `.pfx`, `config/` real, `.env`, XML/PDF de nota real.
- Toda regra fiscal nova vai **primeiro** para `docs/conhecimento-fiscal.md`, depois para o código.
- Ao implementar DPS/assinatura: **diffar contra o gabarito PHP** antes de mandar pro SEFIN.
- Mensagem de commit termina com a linha de co-autoria do Claude Code quando aplicável.
