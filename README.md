<div align="center">

# PyNFSeNacional

**Emissão de NFS-e pela API do Sistema Nacional (SEFIN) e geração do DANFSe — em Python.**

Feito por um contador da **[GT Contabilidade](https://gtcontabilidade.com)**, para contadores e
desenvolvedores que precisam emitir nota fiscal de serviço no **padrão nacional** sem depender de
robô de navegador nem da API de PDF do governo.

[![CI](https://github.com/Gomes343/PyNFSeNacional/actions/workflows/ci.yml/badge.svg)](https://github.com/Gomes343/PyNFSeNacional/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/PyNFSeNacionalGT?color=blue&cacheSeconds=3600)](https://pypi.org/project/PyNFSeNacionalGT/)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Ruff](https://img.shields.io/badge/lint-ruff-261230)](https://github.com/astral-sh/ruff)
[![Checked: mypy](https://img.shields.io/badge/types-mypy%20strict-blue)](https://mypy-lang.org/)
[![Status](https://img.shields.io/badge/status-lan%C3%A7ado-brightgreen)](CHANGELOG.md)

</div>

> ✅ **Lançado — v1.x.** Em **produção real desde junho de 2026**: é o motor que emite as NFS-e de um
> escritório de contabilidade, mês após mês, para prestadores de vários municípios — **centenas de
> notas autorizadas** pelo SEFIN Nacional. O pipeline completo (`config → certificado → DPS →
> assinatura → transporte mTLS → DANFSe`) é validado **byte a byte** contra uma implementação de
> referência e coberto por testes. A responsabilidade pela nota é sempre do emitente: **valide cada
> emissão**.

> 🗓️ **Reforma tributária: a NT 009 já está implementada (v1.3.0), pensada para 01/01/2027.** O
> leiaute novo da DPS, que a homologação do SEFIN aplica desde 31/10/2026, já emite pela lib —
> inclusive o grupo **IBS/CBS do Simples Nacional**, autorizado em homologação. Fica **em fase de
> testes** até a produção virar de pacote; até lá a produção segue no leiaute atual, sem mudar um
> byte, e a lib escolhe sozinha pelo ambiente. Detalhes em
> [`docs/conhecimento-fiscal.md` §19](docs/conhecimento-fiscal.md).
>
> 🔀 **NT 009 em produção desde 08/12/2026, em endpoints novos (v1.02).** Os endpoints de sempre
> (v1.01) seguem no pacote de 09/02/2026 durante a transição, e são o padrão da lib na produção.
> Para emitir na v1.02 (`https://sefin.nfse.gov.br/v2`), ponha `"leiaute": "20261208"` na config:
> a lib monta a DPS no esquema oficial da v1.02 e fala com o endpoint dela, inclusive nos eventos.
> A homologação exige a 1.02 desde 07/12/2026 e é o padrão da lib nela. Se o SEFIN de um ambiente trocar de pacote, a
> lib percebe a recusa de esquema e manda a mesma DPS no leiaute certo, uma vez só e sem duplicar
> nota. A 1.9.0 trouxe a **locação de imóvel** no IBS/CBS (redutor social, IPTU, condomínio) e o
> **tomador no exterior**.

---

## Por que existe

Com o **Sistema Nacional NFS-e** virando o padrão do país — e a reforma tributária (IBS/CBS) passando
por ele —, todo escritório de contabilidade precisa emitir NFS-e pelo padrão nacional. O ecossistema **PHP** já
tem bibliotecas maduras para isso; o **Python**, não — falta uma solução turnkey, ponta a ponta. Este
projeto preenche essa lacuna, **integrando** o que o ecossistema fiscal Python já tem de melhor e
adicionando o que faltava (o transporte ao SEFIN nacional + o acabamento).

### Duas confusões que este projeto já resolve

1. **Existem duas APIs do governo.** A de **emissão** (SEFIN Nacional) recebe a **DPS** assinada e
   devolve a **NFS-e** — é viva e é o futuro. A de **geração de PDF/DANFSe** (ADN) está sendo
   **descontinuada** (NT-008/2026). Por isso, aqui o **DANFSe é gerado localmente**.
2. **`ambGer` não é ambiente.** O indicador Produção/Homologação é o `tpAmb`, **não** o `ambGer`
   (toda nota nacional tem `ambGer=2`). Confundir os dois marca nota de produção como "sem validade".

---

## ✨ Destaques

- 🧾 **Emite NFS-e pela API oficial** (SEFIN Nacional) com certificado A1 — sem robô de navegador.
- 🖨️ **DANFSe gerado localmente** (PDF), antecipando o fim da API de PDF do governo.
- 🔐 **Assinatura XMLDSIG** por biblioteca madura (`erpbrasil.assinatura`), validada byte a byte.
- ✅ **Validação fiscal antes de enviar** — pega E0312/E0712/E1235… e CPF/CNPJ (mód-11) localmente.
- 🔁 **Idempotência nativa** (`verificarDps`) — não duplica nota num reenvio, e a nota recuperada
  volta com o XML (dá para gerar o DANFSe).
- 🔀 **Virada de leiaute automática**: no dia em que o SEFIN trocar o pacote de esquemas, a mesma
  DPS vai no leiaute novo, uma vez só, sem duplicar nota.
- 🏠 **Locação de imóvel no IBS/CBS** (NT 009): unidades por CIB ou endereço, redutor social, IPTU
  e condomínio fora da base.
- 🌎 **Tomador no exterior** e **exportação de serviço** (`comExt`).
- ❌ **Cancelamento** direto (e101101) ou por análise fiscal (e101103), para os municípios que não
  aceitam o direto.
- 🔎 **Consulta pela chave** e 📬 **caixa postal DF-e**: as notas emitidas, as recebidas como
  tomador e os eventos do CNPJ, por NSU.
- 💰 Valor em **`Decimal`** (também aceita `"1.262,90"`), sem erro de arredondamento binário.
- 🔒 Certificado do servidor **conferido** (mTLS nos dois sentidos).
- 🧩 **Núcleo enxuto e MIT-limpo**; a geração de PDF é uma dependência **opcional**.
- 🐍 Tipado (`mypy --strict`), testado (incl. *golden* contra a referência) e com CLI turnkey.

---

## 📦 Instalação

```bash
# núcleo: emite a NFS-e (sem gerar PDF)
pip install PyNFSeNacionalGT

# + geração local do DANFSe (PDF) — dependência opcional
pip install "PyNFSeNacionalGT[danfse]"
```

> Requer **Python 3.10+**. No PyPI o pacote se chama **`PyNFSeNacionalGT`** (o nome `PyNFSeNacional`
> esbarra na proteção do PyPI por semelhança com outro projeto); o **import continua `pynfsenacional`**.
> Pin recomendado: **`PyNFSeNacionalGT>=1.6.0`** — a 1.2.0 corrige o contador de nDPS que travava
> depois de uma resposta perdida (toda emissão seguinte voltava "já emitida") e traz cancelamento,
> consulta pela chave e a caixa postal DF-e; a 1.3.1 faz a caixa DF-e distinguir a RECUSA (ex.:
> consulta por procuração sem a procuração, E2245) de uma caixa vazia; a 1.3.2 faz a conferência do `ja_emitida` ler o tomador
> como a DPS o escreve (`cnpj`/`cpf`), sem reenviar a própria nota em número novo; a 1.4.0 traz o grupo Atividade/Evento, obrigatório no item 12 (E0390); a 1.5.0 consulta o convênio e as alíquotas do município; a 1.6.0 emite o `pAliq` do ISS retido do ME/EPP; a 1.7.0 separa o cancelamento recusado do ambíguo, põe prazo na caixa DF-e e diz se o certificado é e-CNPJ ou e-CPF. O histórico de cada versão está no [CHANGELOG](CHANGELOG.md).

---

## 🚀 Quickstart

### Em Python

```python
from decimal import Decimal
from pynfsenacional import Emissor

emissor = Emissor("config/cliente.json")          # certificado A1 + dados do prestador

nota = emissor.emitir(                              # monta DPS → assina → envia ao SEFIN
    valor=Decimal("150.00"),                        # também aceita "150,00", 150 ou 150.0
    descricao="Sessão de psicoterapia",
    tomador={"cpf_cnpj": "00000000000", "nome": "Fulano de Tal"},
    # competencia="2026-11-30",                     # opcional: a nota do mês anterior (default: hoje)
)

print(nota.emitida, nota.numero_nfse, nota.chave_acesso)
nota.danfse("nota.pdf")                             # gera o PDF do DANFSe localmente
```

Depois da emissão:

```python
nota = emissor.consultar(chave)                     # a NFS-e (e o XML) pela chave; None se não existe

r = emissor.cancelar(chave, justificativa="Erro na emissão da nota fiscal", motivo=1)
# motivo: 1=Erro na Emissão · 2=Serviço não Prestado · 9=Outros
# município que não aceita o cancelamento direto (E0823): modo="analise"
print(r.ok, r.cancelada, r.erro_msg)
# r.desfecho: "registrado" | "recusado" | "nao_enviado" | "ambiguo"
if r.ambiguo:          # o pedido saiu e a resposta não veio: PODE ter cancelado
    ...                # confira a nota antes de repetir (repetido, volta E0840)
# no direto, o E0840 ("já vinculado") é a nota que já estava cancelada: r.ja_estava_cancelada

caixa = emissor.sincronizar_dfe(nsu=0, prazo_s=120)  # emitidas, recebidas e eventos do CNPJ
for doc in caixa.documentos:
    print(doc.nsu, doc.classificar(emissor.cfg.prestador.cnpj), doc.nome_arquivo())
    doc.gravar("caixa/")                            # bytes do XML, gravação atômica
proximo_nsu = caixa.ultimo_nsu                      # guarde: a próxima leitura parte daqui
```

Locação de imóvel (IBS/CBS, NT 009 — config com `cTribNac` 99.03.01, NBS 1.1002.10.00,
`cIndOp` 020201, CST 200 e `cClassTrib` 200027):

```python
nota = emissor.emitir(
    valor=Decimal("1500.00"),
    descricao="Aluguel de novembro",
    tomador={"cpf_cnpj": "00000000000", "nome": "Fulano de Tal"},
    imovel={
        "codigo_municipio": "3550308",
        "locacao": {"copropriedade": "100"},          # um locador só; total = valor da nota
        "unidades": [{
            "endereco": {"cep": "01001000", "logradouro": "Praça da Sé", "numero": "1",
                         "bairro": "Sé"},             # ou "cib": "..." quando a prefeitura já tiver
            "ajustes": [{"tipo": "04", "valor": "600.00"},   # redutor social
                        {"tipo": "01", "valor": "100.00"}],  # IPTU
        }],
    },
)
# o SEFIN calcula: base 800,00 e alíquota reduzida em 70% (§23)
```

### Pela linha de comando

```bash
nfse-nacional emitir config/cliente.json \
    --valor 150,00 --descricao "Sessão de psicoterapia" \
    --tomador-doc 00000000000 --tomador-nome "Fulano de Tal" \
    --ambiente homologacao \
    --pdf nota.pdf
```

```bash
nfse-nacional consultar config/cliente.json <chave> --pdf nota.pdf
nfse-nacional cancelar  config/cliente.json <chave> --justificativa "Erro na emissão da nota fiscal"
nfse-nacional dfe       config/cliente.json --nsu 0 --destino xmls/
```

| Saída | Significado |
|---|---|
| `✅ emitida — nNFSe 13 · chave 3304…` | nota emitida; o `nNFSe` é atribuído pelo SEFIN |
| `❌ não emitida: [E0312] …` | rejeitada pelo SEFIN, com o código do erro |
| `❌ config inválida: …` | barrada **antes** do envio pela validação local |

> Os `00000000000` acima são **placeholders**: o tomador precisa de CPF/CNPJ **válido** (a lib
> confere o dígito mód-11 localmente). Sem tomador, a nota sai como **consumidor final** (omite `<toma>`).

> **Operação:** o `nDPS` é um contador **interno** por prestador+ambiente, persistido em
> `out/numero_<id>_<ambiente>.txt` — quem atribui o `nNFSe` é o SEFIN. Reenviar a mesma DPS é
> **idempotente** (`verificarDps`): não duplica. Se a DPS daquele número já existe, a lib busca a
> nota e compara valor e tomador (e a `competencia`, se informada): é a mesma → devolve `ja_emitida` com o XML; é outra (contador
> atrasado) → pula o número. Duas notas de mesmo valor e tomador em meses diferentes: informe a
> `competencia` **nas duas**, senão a segunda pode voltar como `ja_emitida`. Quem passa `numero=` explícito controla a numeração. Para acompanhar o passo a passo, rode
> `nfse-nacional -v emitir …` (o `-v` vem **antes** do subcomando).

---

## 🔧 Configuração (passo a passo)

Cada prestador é descrito por um **JSON puro**. Comece copiando o exemplo anotado:

- 📄 [`examples/config-exemplo.json`](examples/config-exemplo.json) — pronto para copiar (JSON puro).
- 📝 [`examples/config-exemplo.jsonc`](examples/config-exemplo.jsonc) — o mesmo, **comentado** campo a campo.
- 📚 Schema completo em [`docs/conhecimento-fiscal.md`](docs/conhecimento-fiscal.md) (§3).

```jsonc
{
  "id": "exemplo",
  "nome_cliente": "EMPRESA EXEMPLO LTDA",
  "ambiente": "homologacao",            // homologacao (teste) | producao (nota real)

  "certificado": {                      // ★ certificado A1 do PRÓPRIO prestador (.pfx)
    "path": "certs/exemplo.pfx",        //   NUNCA versionar — fica fora do git
    "senha": "0000"
  },

  "prestador": {
    "cnpj": "00000000000000",           // ★ 14 dígitos
    "codigo_municipio": "0000000",      // ★ IBGE 7 díg do município do emitente
    "inscricao_municipal": null,        //   OPCIONAL — quem decide é o CNC, POR CNPJ (E0116 ×
                                        //   E0120). Sem IM no CNC: deixe null. Nunca "de enfeite"
    "regime": {                         // ★ regime tributário
      "opSimpNac": 3,                   //   1=Não Optante · 2=MEI · 3=Optante ME/EPP
      "regApTribSN": 1,                 //   só ME/EPP (Não Optante e MEI: omitido, E0162)
      "regEspTrib": 0
    }
    // nome/endereço do prestador NÃO entram aqui: o SEFIN puxa do cadastro (E0128/E0121)
  },

  "servico": {
    "codigo_municipio_prestacao": "0000000",  // ★ IBGE do local da prestação
    "cTribNac": "041601",               // ★ Código de Tributação NACIONAL (6 díg, LC116)
    "cTribMun": "001",                  //   desdobro municipal — obrigatório onde o município
                                        //   usa desdobro (senão E0312); município sem desdobro
                                        //   REJEITA o campo (E0315): deixe "" e ele é omitido
    "descricao_padrao": "Serviço Prestado",
    "tributos": {
      "pTotTribSN": "6.00",             // ★ se Simples ME/EPP: % NOMINAL da faixa do Simples (Anexo × RBT12) — FAQ NFS-e 20.5: nunca a efetiva
      "piscofins_cst": "08"             //   CST do PIS/COFINS: "08"=sem incidência (default),
                                        //   "00"=nenhum. Confira no XML do próprio contribuinte
      // "tpRetISSQN": 2,               //   ISS retido pelo tomador (por NOTA — §15)
      // "tpRetPisCofins": "0",         //   tipo de retenção do PIS/COFINS (NT 007 — §12)
      // "pTotTrib": {"pTotTribFed": "11.33", "pTotTribEst": "0", "pTotTribMun": "3"}
                                        //   Não Optante: % aproximado em 3 parcelas (§14)
    }
    // "cNBS": "120015000",             //   Item da NBS (9 díg) — Regime Regular (§14)
    // "ibscbs": {"cIndOp": "050101", "CST": "000", "cClassTrib": "000001", "indFinal": "0"}
                                        //   grupo IBS/CBS — obrigatório no Regime Regular (§8);
                                        //   exige o cNBS (E0322)
    // "cAtvSN": "07"                   //   atividade do Simples (ME/EPP, NT 009 — §8); vai
                                        //   na DPS só no leiaute "nt009-sn"
  }
  // "leiaute": "20261124"              //   pacote do XSD (§19). Vazio = o do ambiente:
                                        //   homologação 20261124 (NT 009), produção 20260209;
                                        //   "nt009-sn" = NT 009 com o Simples (§8), só forçado
}
```

### O que cada prestador precisa fornecer

| Dado | Onde obter |
|---|---|
| **Certificado A1 (.pfx) + senha** | do próprio prestador (anuência); renove antes de vencer |
| **CNPJ** | cadastro |
| **Código do município (IBGE)** | município de atuação do prestador |
| **Regime** (`opSimpNac`/`regApTribSN`) | contabilidade (é Simples? MEI ou ME/EPP?) |
| **`cTribNac`** (6 díg) | item da LC116 da atividade (mesmo código do portal) |
| **`cTribMun`** (desdobro) | o que o município administra p/ aquele `cTribNac` (alguns não usam) |
| **Inscrição Municipal** | **o CNC do município, por CNPJ** — não é "por cidade" ([§10](docs/conhecimento-fiscal.md)) |
| **`pTotTribSN`** (% Simples) | alíquota **nominal** da faixa do Simples (Anexo × RBT12; FAQ NFS-e 20.5 — nunca a efetiva) |

### Dúvidas contábeis e fiscais

A biblioteca resolve a parte técnica da emissão. Código de serviço, retenção de ISS, regime tributário
e faixa do Simples dependem de cada empresa: não adivinhe, nem deixe o seu assistente de IA adivinhar.
Confira nas notas que a empresa já emitiu ([§13](docs/conhecimento-fiscal.md)) e confirme com o seu
contador.

Não tem um contador? A **[GT Contabilidade](https://gtcontabilidade.com/?utm_source=github&utm_medium=referral&utm_campaign=pynfse&utm_content=readme-duvidas)**,
que mantém este projeto, atende MEI, Simples Nacional e Lucro Presumido em todo o Brasil. Responsável:
Murilo Gomes Teixeira, contador, CRC 1SP311864/O-1. Usar a biblioteca não exige contratar a GT, e ela
não envia nenhum dado à GT.

Erro da biblioteca é outra coisa: [abra uma issue](https://github.com/Gomes343/PyNFSeNacional/issues).

> 🔒 **Nada sensível vai para o git.** O `.pfx`, as configs reais (`config/`) e os XML/PDF de notas são
> ignorados por padrão (ver [`.gitignore`](.gitignore)). Os dados de exemplo são **fictícios**.

---

## 🧩 Como funciona

Este pacote **integra** as libs maduras do ecossistema fiscal Python e escreve só o que faltava
(o transporte ao SEFIN nacional + o acabamento). Ver [`docs/roadmap.md`](docs/roadmap.md).

```
config (JSON)  →  montar DPS (XML)  →  assinar (XMLDSIG)  →  gzip+base64 → POST /nfse (mTLS)
                       │                     │                                    │
                    lxml            erpbrasil.assinatura                    SEFIN Nacional
                                                                                  │
                                                                            NFS-e (XML)
                                                                                  │
                                                                  render DANFSe local (PDF)
                                                                                  │
                                                                          BrazilFiscalReport
```

| Peça | Biblioteca | Módulo |
|---|---|---|
| Montar/serializar o XML da DPS | [`lxml`](https://lxml.de/) | `dps.py` |
| Assinatura digital XMLDSIG | [`erpbrasil.assinatura`](https://github.com/erpbrasil/erpbrasil.assinatura) | `assinatura.py` |
| Ler o certificado A1 `.pfx` | [`cryptography`](https://cryptography.io) | `certificado.py` |
| Transporte mTLS ao SEFIN | `requests` + `requests-pkcs12` + **código próprio** | `sefin.py` |
| Gerar o DANFSe (PDF) | [`BrazilFiscalReport`](https://github.com/Engenere/BrazilFiscalReport) | `danfse.py` |
| Validação fiscal + CLI | — | `config.py`, `cli.py` |

---

## 🗺️ Status e roadmap

✅ Implementado e validado · ⏳ próximo

- ✅ Config + validação fiscal (E-codes, CPF/CNPJ mód-11)
- ✅ Leitura do certificado A1 (`.pfx`)
- ✅ Montagem da DPS — **C14N idêntico, byte a byte, à referência PHP** (golden)
- ✅ Assinatura XMLDSIG (mesmo `DigestValue` do gabarito)
- ✅ Transporte mTLS + idempotência — **emissão real validada em homologação e produção**
- ✅ DANFSe local (PDF)
- ✅ CLI turnkey + logging
- ✅ Publicado no PyPI (`PyNFSeNacionalGT`)
- ✅ Tomador completo: `IM`, endereço, telefone e e-mail no `<toma>` (v0.2.0)
- ✅ Leiaute **RTC 1.01** da DPS (NT 004 v2.0 / NT 007) — alinhado à revisão oficial do XSD (defensivo p/ o endurecimento das validações RTC)
- ✅ **MEI** (`opSimpNac=2`) com DPS própria e **CNPJ alfanumérico** (NT 2025.001) — v0.4.0
- ✅ **Inscrição Municipal opcional** (regra do CNC por CNPJ) e `cTribMun` omitido onde o município não usa — v0.5.0
- ✅ **Margem anti-E0008** no `dhEmi` e **informações complementares** (`xInfComp`) — v1.0.0
- ⏳ Endurecimento a partir de mais emissões reais
- ✅ **Regime Regular** (Não Optante — Lucro Presumido/Real): `pTotTrib`, `tpRetPisCofins`, Item da NBS
  e o **grupo IBS/CBS** (classificação: `cIndOp`, `CST`, `cClassTrib`) — v1.1.0
- ✅ **ISS retido pelo tomador** (`tpRetISSQN=2`), com a recusa local de E0204/E0237 — v1.1.0
- ✅ **NT 009 — os leiautes do XSD** (produção 09/02/2026; NT 009 Release 1 de 20/10/2026 e
  Release 2 de 24/11/2026, que a homologação aplica), escolhidos pelo ambiente; o grupo IBS/CBS do **Simples** autorizado em
  homologação — v1.3.0, em testes até a produção virar
- ✅ Os campos do Simples da NT 009 (`regApIBSCBSSN`, `cAtvSN`), com as regras de negócio do
  Anexo VI — no leiaute `nt009-sn`, só por config, até o pacote oficial de esquemas os trazer
  (Release 4, anunciado para 24/12/2026)
  (o grupo IBS/CBS do Simples é obrigatório a partir de 01/01/2027 — 01/03/2027 em 1.03, 1.05,
  1.09, 16.01 e plataformas digitais —, Ato Conjunto RFB/CGIBS nº 4/2026 e nº 7/2026)
- ⏳ Optante pendente (`opSimpNac=4`) e os casos ainda não cobertos do grupo: destinatário ≠
  adquirente, compra governamental
- ✅ **Tomador no exterior** (NIF ou motivo, `endExt`) e **exportação de serviço** (`comExt`,
  `cPaisResult`) — v1.9.0
- ✅ **Locação de imóvel no IBS/CBS** (`IBSCBS/imovel`: unidades por CIB ou endereço, redutor
  social e ajustes da base, regras do Anexo I) — autorizada em homologação, v1.9.0
- ✅ **Virada automática de leiaute** (E1235 citando o `finNFSe` → a mesma DPS no outro pacote) —
  v1.9.0; o `indDest` do Release 2 e o leiaute de 24/11/2026 na homologação, na próxima versão
- ⏳ Descontos da locação (`vDescIncondTot`/`vDescCondTot`)
- ✅ **Cancelamento** (e101101 direto / e101103 análise fiscal), **consulta pela chave** e
  **distribuição DF-e** por NSU; valor em `Decimal`; certificado do servidor conferido — v1.2.0
- ⏳ Evento de **substituição** (e105102) e manifestação do tomador
- ✅ DANFSe com o **total aproximado de tributos** do Simples (`pTotTribSN`, Lei 12.741), no texto da NT 008

Detalhes em [`docs/roadmap.md`](docs/roadmap.md) e [`CHANGELOG.md`](CHANGELOG.md).

---

## 🧪 Desenvolvimento

```bash
git clone https://github.com/Gomes343/PyNFSeNacional.git
cd PyNFSeNacional
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"        # dev já inclui o extra [danfse]

pytest                          # testes (inclui o golden contra a referência)
ruff check .                    # lint
mypy                            # tipos (strict)
```

Como contribuir: [`CONTRIBUTING.md`](CONTRIBUTING.md). Reportar vulnerabilidades: [`SECURITY.md`](SECURITY.md).

---

## 🏛️ Origem

Esta biblioteca nasceu dentro da **[GT Contabilidade](https://gtcontabilidade.com)** — escritório
contábil que emite NFS-e pelo padrão nacional, mês após mês, para empresas espalhadas por municípios
com regras diferentes entre si. Cada regra de [`docs/conhecimento-fiscal.md`](docs/conhecimento-fiscal.md)
foi **paga com nota real**: emissão travada, mensagem críptica do SEFIN, distância entre o que a
documentação diz e o que o município de fato aceita.

Esse conhecimento é vantagem competitiva e poderia ter ficado guardado. A GT preferiu **publicá-lo
sob licença MIT** — a obrigatoriedade do Sistema Nacional chega para todo mundo ao mesmo tempo, e
ninguém deveria precisar pagar duas vezes pela mesma descoberta. O que está aqui é a **regra fiscal
destilada** e o código que a implementa; **nunca** dado de contribuinte.

*É dev e trabalha como PJ? A GT também cuida da contabilidade de quem é de TI, com Fator R e Anexo III
na ponta do lápis: [gtcontabilidade.com/ti](https://gtcontabilidade.com/ti/?utm_source=github&utm_medium=referral&utm_campaign=pynfse).*

---

## ⚖️ Aviso legal

Biblioteca para emissão de NFS-e. **Use por sua conta e risco e valide cada emissão** — a responsabilidade pela nota é sempre do contribuinte/emitente. **Não é um produto
fiscal homologado/certificado e não substitui orientação contábil.** Sem garantia de qualquer tipo
(ver [LICENSE](LICENSE)).

## 📄 Licença

**MIT** — ver [LICENSE](LICENSE). O núcleo usa só dependências permissivas. A geração do DANFSe
(opcional, `[danfse]`) usa a **BrazilFiscalReport** (LGPL-3.0), empregada **como dependência** — quem
só emite não a instala.

## 🙏 Créditos

Construído sobre o trabalho da comunidade fiscal Python brasileira — **Akretion/erpbrasil**
(`erpbrasil.assinatura`) e **Engenere** (`BrazilFiscalReport`).

Mantido pela **[GT Contabilidade](https://gtcontabilidade.com)**, que bancou as emissões reais em
que cada regra deste repositório foi descoberta e validada.
