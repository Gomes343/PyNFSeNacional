# Conhecimento fiscal — NFS-e Nacional (DPS) + DANFSe

> Este documento é o **coração** do projeto: o conhecimento fiscal ganho a sangue emitindo notas
> reais no Sistema Nacional NFS-e. A implementação Python muda de linguagem, mas **estas regras
> não mudam** — são do SEFIN, não da linguagem.
>
> Cada regra aqui foi **paga com nota real**: nasceu na operação diária da
> [**GT Contabilidade**](https://gtcontabilidade.com), escritório contábil que emite NFS-e pelo
> padrão nacional para clientes em municípios diferentes, e que decidiu publicar o que aprendeu em
> vez de guardar. Nenhum dado de contribuinte aparece aqui — só a regra, que serve a todo mundo.

---

## 1. As duas APIs do governo (a confusão da NT-008/2026)

Existem **duas APIs distintas**, sempre confundidas:

1. **API de emissão (SEFIN Nacional)** — *viva, é o futuro.* Recebe a **DPS** (Declaração de
   Prestação de Serviço) assinada e devolve a **NFS-e**. É por aqui que se emite.
2. **API de geração do DANFSe/PDF (ADN)** — **descontinuada em 01/07/2026** pela NT-008/2026
   (renderizar PDF no servidor do governo é pesado/instável, vive dando 502). A partir daí cada
   emitente **gera o PDF localmente** (layout DANFSe v2.0).

**Decisão deste projeto:** emitir por API **e** gerar o DANFSe **localmente** (antecipando o prazo).

### Ambientes
| Workflow | SEFIN | `tpAmb` | Validade |
|---|---|---|---|
| 🧪 Homologação (teste) | `sefin.producaorestrita.nfse.gov.br` | 2 | sem validade jurídica |
| 🟢 Produção (nota real) | `sefin.nfse.gov.br` | 1 | nota real |

> **O certificado do SERVIDOR é conferido.** Os dois endpoints da SEFIN usam cadeia pública
> (GlobalSign, emitida pelo SERPRO; o ADN usa Let's Encrypt) — medido em 31/10/2026. A lib confere
> por padrão desde a 1.2.0 (antes ia com `verify=False`, herdado da referência PHP). Só os
> endpoints próprios de município ficam sem conferência por padrão: o de Catanduva é um IP cru.
> Se a cadeia mudar um dia, `SefinClient(verificar_servidor="caminho/do/ca-bundle.pem")`.

> ⚠️ **Homologação à frente da produção (31/10/2026).** Neste dia a homologação passou a recusar
> a DPS do leiaute atual com **E1235** — *"invalid child element 'cLocEmi' … expected
> 'cMotivoEmisTI, finNFSe'"*: ela aplica o pacote de esquemas da **NT 009** (20/10/2026), e a
> produção segue no de 09/02/2026. Os dois pacotes coexistem; a lib escolhe pelo ambiente — §19.

> **`ambGer` ≠ ambiente.** `ambGer` (1=Prefeitura, 2=Sistema Nacional) — **toda** nota nacional tem
> `ambGer=2`. O indicador Produção/Homologação é o **`tpAmb`** (1/2). Confundir os dois faz o DANFSe
> rotular nota de produção como "SEM VALIDADE JURÍDICA" (ver §6).

---

## 2. Fluxo de emissão (pipeline)

```
config do cliente (JSON)
   │
   ▼
montar DPS (XML, leiaute AnexoI)         ← toda a lógica fiscal mora aqui (§4)
   │
   ▼
assinar (XMLDSIG) com o certificado A1   ← assinatura enveloped no nó infDPS
   │
   ▼
gzip + base64  →  POST /nfse  (mTLS, cert do emitente)
   │
   ▼
SEFIN Nacional  →  NFS-e (XML)           ← nNFSe (número fiscal) atribuído pelo SEFIN (§5)
   │
   ▼
render DANFSe local (PDF)                ← a partir do XML da NFS-e (§6)
```

**Idempotência nativa:** consultar a DPS por `Id` (`verificarDps` / `GET /dps/{id}`) **antes** de
reemitir evita duplicar — substitui qualquer guard caseiro.

**O `{id}` da URL são os 42 números, sem o prefixo `DPS`** (07/12/2026). O `Id` do XML é
`DPS` + 42 números, mas a homologação passou a recusar o prefixo no caminho: `HEAD` volta
**HTTP 400** sem corpo e o `GET` explica — **E2400** "Identificador mal formado. O ID da DPS deve
conter 42 números." A produção aceita as duas formas e acha a mesma DPS (conferido com uma nota
real: 200 nos dois). Mandar só os números vale nos dois ambientes (`sefin._id_dps_na_url`).

---

## 3. ★ Schema de configuração do cliente

Cada prestador é descrito por um JSON. Campos marcados ★ são **obrigatórios**. Exemplo anotado
(dados **fictícios** — o real nunca vai para o git):

```jsonc
{
  "id": "exemplo",
  "nome_cliente": "EMPRESA EXEMPLO LTDA",
  "ambiente": "homologacao",          // default p/ execução manual

  "certificado": {                    // ★ certificado A1 ICP-Brasil do PRÓPRIO prestador
    "path": "certs/exemplo.pfx",      //   (.pfx — gitignored)
    "senha": "0000"
  },

  "prestador": {
    "cnpj": "00000000000000",         // ★ 14 dígitos
    "codigo_municipio": "0000000",    // ★ IBGE 7 díg do município do EMITENTE
    "uf": "RJ",                        //   referência
    "inscricao_municipal": null,      //   só se o município exigir na DPS

    "regime": {                        // ★ regime tributário
      "opSimpNac": 3,                  //   1=Não Optante · 2=MEI · 3=Optante ME/EPP (Simples)
      "regApTribSN": 1,                //   apuração do SN, só ME/EPP (MEI omite): 1=fed+mun
                                       //   pelo SN · 2=fed SN, ISSQN fora · 3=fed+mun fora do SN
      "regEspTrib": 0                  //   regime especial (0=Nenhum)
    }
    // NÃO enviar endereço/nome do prestador quando ele é o emitente (tpEmit=1): E0128/E0121 (§4)
  },

  "servico": {
    "codigo_municipio_prestacao": "0000000",  // ★ local da prestação (IBGE; geralmente = emitente)
    "cTribNac": "041601",             // ★ Código de Tributação NACIONAL — 6 díg (LC116)
    "cTribMun": "001",                // ★ Código de Tributação MUNICIPAL (desdobro do município)
    "descricao_padrao": "Serviço Prestado",
    "tributos": {
      "pTotTribSN": "6.00"            // ★ se Simples: % NOMINAL da faixa do Simples (Anexo × RBT12) — FAQ NFS-e 20.5: nunca a efetiva
      // "tribISSQN": 1,             //   opcional (default 1 = tributável)
      // "tpRetISSQN": 1             //   opcional (default 1 = não retido)
    }
  },

  "dados_nota": {                      // bloco de EXEMPLO p/ teste manual; em produção é
    "serie": "1",                      //   sobrescrito pelos dados da emissão (valor/desc/tomador)
    "numero": "1",                     //   semente do contador nDPS (§5)
    "valor": 1.00,
    "descricao": "Serviço de exemplo",
    "tomador": { "tipo": "CPF", "cpf_cnpj": "00000000000", "xNome": "TOMADOR EXEMPLO" }
  }
}
```

### O que cada cliente precisa fornecer
| Dado | Origem |
|---|---|
| Certificado A1 (.pfx) + senha | do cliente (anuência); validade conta — renovar antes de vencer |
| CNPJ | cadastro do cliente |
| Código do município (IBGE) | município de atuação do prestador |
| Regime: `opSimpNac` / `regApTribSN` | contabilidade (Simples? MEI ou ME/EPP? qual apuração?) |
| `cTribNac` (6 díg) | item da LC116 da atividade (mesmo código usado no portal hoje) |
| `cTribMun` (desdobro municipal) | o que o município administra p/ aquele `cTribNac` (§4) |
| `pTotTribSN` (% Simples) | alíquota **nominal** da faixa do Simples (Anexo × RBT12; FAQ NFS-e 20.5 — nunca a efetiva) |
| Inscrição Municipal | **o CNC decide, por CNPJ** — não é "por município" (§10) |

### Pego automaticamente pelo SEFIN (NÃO enviar)
- **Nome e endereço do prestador** (do cadastro nacional) → enviar dá **E0128/E0121**.
- **Número fiscal `nNFSe`** — o SEFIN atribui, continuando a sequência real do prestador (§5).

### ★ MEI (`opSimpNac=2`) — rotina de emissão DIFERENTE do ME/EPP
O MEI é optante do Simples, mas **não** segue a mesma DPS do ME/EPP (`opSimpNac=3`). O motor precisa
**chavear pelo `opSimpNac`** (validado contra a nota real do EmissorWeb do governo — um MEI de Ibirité/MG):

| Elemento | ME/EPP optante (`opSimpNac=3`) | **MEI (`opSimpNac=2`)** |
|---|---|---|
| `regTrib/regApTribSN` | presente (ex.: `1`) | **omitido** — não se aplica ao MEI |
| `valores/trib/totTrib` | `pTotTribSN` (% do Simples) | **`indTotTrib=0`** — MEI é **isento** de declarar o valor aproximado dos tributos (**Decreto 8.264/2014**) |
| `cServ/cTribMun` | conforme o município (senão E0312) | frequentemente **ausente** (o município pode não usar desdobro para o serviço do MEI) |

- **Por que `indTotTrib` e não `pTotTribSN`:** o E0712 proíbe `indTotTrib` para **ME/EPP**, mas o MEI
  é justamente o caso de **não informar** (Decreto 8.264/2014). Usar `pTotTribSN` num MEI destoa da
  nota real e informa um percentual que não se aplica.
- **Não Optante (`opSimpNac=1`)** usa `indTotTrib` — ou, quando configurado, o **`pTotTrib`**
  (percentuais federal/estadual/municipal, §14); só o **ME/EPP (3)** usa `pTotTribSN`.
- **`regApTribSN` é exclusivo do ME/EPP (3).** Para o Não Optante **e** para o MEI ele é
  **proibido** (**E0162**). O motor o omite por `opSimpNac`, sem depender da config (o default
  `regApTribSN=1` da dataclass não vaza para quem não é ME/EPP).
- O motor implementa esse chaveamento em `dps.py` (`regTrib` e `totTrib`) e o validador só exige
  `pTotTribSN` quando `opSimpNac==3`. Regressão: `test_mei_usa_indtottrib_e_omite_regaptribsn`.

---

## 4. ★ Tabela de erros do SEFIN (a jornada — todos resolvidos)

A regra de cada erro é **fiscal**, vale para qualquer linguagem. A "Solução" descreve o que mandar
(ou deixar de mandar) na DPS.

| Código | Sintoma | Causa | Solução |
|---|---|---|---|
| **E0008** *(causa 1)* | data de emissão "posterior ao processamento", em **toda** nota | máquina em UTC × SEFIN em Brasília (erro de 3h) | fixar fuso **America/Sao_Paulo** antes de gerar `dhEmi` |
| **E0008** *(causa 2)* | idem, mas **intermitente** — a mesma nota passa no reenvio | **margem zero**: `dhEmi` era o PISO do segundo (`date('c')` / `.replace(microsecond=0)`), e o pool do SEFIN corre de ~0 a ~1s ATRÁS do nosso. Provado em 30/08/2026 (48 notas de um prestador numa noite): `dhProc` caiu no MESMO segundo do `dhEmi` em 12 de 16 notas; 1 delas estourou | recuar `dhEmi` de **`MARGEM_E0008_S`** (5s até a 1.9.0; 60s desde a 1.9.1), com trava de meia-noite p/ não trocar a competência — `relogio.recuar()` |
| **E0008** *(causa 3)* | idem, em **rajada**, e a retentativa segundos depois cai de novo | **o relógio do SEFIN atrasado mais do que a margem**: em 29/11/2026 o header `Date` de sefin/www.nfse.gov.br estava **7 a 8,5s atrás** do horário oficial (outros servidores em dia). A folga `dhProc − dhEmi`, ≥ +5s em todas as notas do mês, caiu para 0 a −2s: 10 de 45 notas de um lote. Com o atraso fixo, esperar não cura — o `dhEmi` novo nasce tão adiante quanto o velho | `MARGEM_E0008_S` = **60s** (1.9.1). Medir: a folga `dhProc − dhEmi` nas notas devolvidas (deve ficar perto da margem) ou o header `Date` do SEFIN contra um relógio com NTP |
| **E0312** | "código não administrado pelo município" | mandava só `cTribNac` | enviar **`cTribNac` + `cTribMun`** (o município administra a COMBINAÇÃO) |
| **E0128** | "endereço do prestador não deve ser informado" | prestador=emitente (`tpEmit=1`) | **omitir** o endereço do prestador (SEFIN puxa do cadastro) |
| **E0121** | "nome/razão do prestador não deve ser informado" | idem | **omitir** o nome — bloco do prestador = só CNPJ + regime |
| **E0712** | "ME/EPP: `indTotTrib` não pode ser informado" | **ME/EPP** (`opSimpNac=3`) não usa `indTotTrib` | ME/EPP → **`totTrib/pTotTribSN`** (% nominal da faixa do SN, FAQ 20.5). ⚠️ **MEI (`opSimpNac=2`) é o oposto**: usa `indTotTrib=0` (Decreto 8.264/2014) — ver §3 "MEI" |
| **E1235** | "trib sem `totTrib`" | `totTrib` é obrigatório | sempre enviar `totTrib` (`pTotTribSN` p/ Simples; `indTotTrib` p/ não optante) |
| **E1235** | "Pattern TSCodTribNac" | `cTribNac` com 9 díg | `cTribNac` é **6 díg**; o desdobro vai em `cTribMun` |
| **E1235** | "Falha no esquema (verAplic)" | `verAplic` > 20 chars | **`verAplic` ≤ 20** caracteres |
| **E1235** | "`toma` incompleto (expected CAEPF, IM, xNome)" | tomador só com CPF/CNPJ | tomador identificado **EXIGE nome** (`xNome`); ver §7 |
| **E0116** | "a IM deve ser informada… conforme CNC do município emissor" | o CNPJ **tem** Inscrição Municipal no CNC e a DPS foi sem ela | informar a IM do prestador — ver §10 |
| **E0120** | "IM não deve ser informada, pois não existem informações complementares no CNC" | mandou IM onde o CNC **não** tem esse CNPJ (ou o município não usa CNC) | **omitir** a IM (vazio/`null`) — ver §10 |
| **E0315** | "não é permitido informar 000" (`cTribMun`) | município **sem desdobro** municipal | **omitir** `cTribMun` (é `minOccurs=0`) |
| **E0676** | "não é permitido preencher os tributos federais quando o emitente é MEI" | bloco `tribFed` numa DPS de **MEI** | MEI recolhe no DAS-SIMEI → **omitir `tribFed`** (§3) |
| **E0240** | "o CEP informado para o endereço nacional do tomador não existe ou não pertence ao município" | quase nunca é digitação: é o **CEP geral do município** (`xxxxx-000`) herdado de cadastro automático | §11 |
| **E0162** | "não é permitido ao não optante e ao MEI preencherem o regime de apuração" | `regApTribSN` numa DPS de `opSimpNac` 1 ou 2 | `regApTribSN` **só** para ME/EPP (`opSimpNac=3`) — o motor omite (§3) |
| **E0204** | "CNPJ ou CPF do tomador não foi informado, mas existe indicação de retenção do ISSQN" | `tpRetISSQN=2` sem `<toma>` identificado | retenção pelo tomador exige o tomador com documento (§15) |
| **E0237** | "o endereço nacional do tomador deve ser informado quando o ISSQN for retido pelo tomador" | `tpRetISSQN=2` com o `<end>` do tomador ausente (ou omitido por estar incompleto) | endereço nacional **completo** do tomador (§7, §15) |
| **E0583** · **E0588** · **E0580** | retenção do ISSQN não permitida | `tpRetISSQN` 2/3 com prestador **MEI** (E0583), com **regime especial** `regEspTrib≠0` (E0588), ou com `tribISSQN` imune/exportação/não incidência (E0580) | sem retenção (`tpRetISSQN=1`) nesses casos (§15) |
| **E0617** | "não é permitido informar alíquota" (não optante) | `pAliq` numa DPS de **Não Optante** em município com convênio **ativo** — a alíquota é parametrizada pelo município e o SEFIN a aplica | **omitir `pAliq`** (§15) |
| **E0698** | "se o CST for diferente de 00, 08 ou 09, o tipo de retenção do PIS/COFINS deve ser informado" | `piscofins/CST` tributável sem `tpRetPisCofins` | informar `tpRetPisCofins` (§12) |
| **E0859** | "não é permitido informar cIndOp quando houver indicação de não tributação IBS/CBS conforme consulta à calculadora IBS/CBS, segundo tabela CST" | grupo IBS/CBS com CST de não tributação (medido com o **410**, imunidade e não incidência) **e** `cIndOp` | **omitir** o `cIndOp` (só nos leiautes da NT 009, onde ele é `minOccurs=0`) — §8 |
| **E0316** | "código da lista NBS inexistente" | `cNBS` fora da tabela NBS (Anexo B do Manual Integrado) | usar o Item da NBS que o portal oferece para aquele serviço (§14) |

### Código de serviço: `cTribNac` + `cTribMun`
O código do portal no formato `00.00.00.000` decompõe em:
- **`cTribNac`** = os 6 primeiros dígitos (2 item + 2 subitem + 2 desdobro), ex.: `04.16.01` → `041601`.
- **`cTribMun`** = o desdobro municipal, ex.: o `.001` final → `001`.

O município administra a **combinação**. Há uma consulta de alíquota/serviço administrado (por
município + código + data) para descobrir/confirmar o `cTribMun` — confirmar sempre com a contabilidade.

---

## 5. Numeração: nDPS × nNFSe (importante)

- **nNFSe** (número fiscal da NFS-e) é **atribuído pelo SEFIN**, continuando a sequência REAL do
  prestador. **Não controlamos nem enviamos.** (Prova real: nDPS 118 → o SEFIN devolveu nNFSe 147.)
- **nDPS** (número da DPS, nosso documento) é **obrigatório** (faz parte do `Id` assinado), mas é só
  um **contador interno** — pode auto-incrementar livremente, sem relação com o número fiscal.
- Implementação: **contador por ambiente** (`numero_<id>_<homologacao|producao>.txt`), incrementa só
  quando a nota foi de fato emitida. Testes em homologação **não** consomem a numeração de produção.
- **A DPS já existe na SEFIN** (o `HEAD /dps/{id}` volta 200): ou é a MESMA nota, que saiu e a
  resposta se perdeu, ou o contador está atrasado e o número é de OUTRA nota. A lib busca o XML
  pela chave e compara **valor + documento do tomador** (a descrição fica fora — reescrevê-la num
  reenvio não faz dela outra nota) e, quando `emitir(competencia=)` a informa, também o `dCompet`:
  a mensalidade de novembro e a de dezembro só diferem nele. Mesma nota → `ja_emitida` com o XML; outra nota → pula o
  número; sem XML para conferir → `ja_emitida` (o ambíguo conta como feito). O contador avança
  nos três casos. Até a 1.1.0 ele não avançava, e toda emissão seguinte caía na mesma DPS.
  Quem passa o `numero=` explícito controla a numeração: a lib só recupera a nota, **sem
  conferir** — e a nota achada pode ser de outro emissor que usou a mesma série. Confira com
  `emissor.mesma_nota(nota.nfse_xml, valor, tomador, competencia)` (`False` = outra nota, a pedida não saiu;
  `None` = sem XML para conferir).
- O documento do tomador é lido **como a DPS o escreve** (`dps.documento_tomador`: `cpf_cnpj`,
  `cpf` ou `cnpj`). Até a 1.3.1 a comparação lia `cpf_cnpj`/`documento`: com o tomador em
  `cnpj`/`cpf`, a própria nota parecia outra e o contador pulava o número dela, enviando-a de
  novo. A DPS ainda não monta `<NIF>` (tomador do exterior): o tomador só com NIF sai sem
  `<toma>`, e é assim que ele é comparado.

### ★ Quando o prestador JÁ emitia por outro sistema — use uma série dedicada

O `Id` da DPS é `município + CNPJ + **série** + nDPS`. Se o CNPJ já emitiu pelo portal do governo (ou
por outro software) com **série 1, nDPS 1..N**, começar nosso contador em 1 na mesma série **repete um
`Id` que já existe** — e o SEFIN, corretamente, devolve a nota **já emitida** em vez de uma nova. Não é
erro: é a idempotência funcionando contra você. E é traiçoeiro porque *parece* que emitiu.

Duas coisas a fazer antes da primeira nota de um prestador que já emitia:

1. **Descobrir as séries que ele já usa** — a caixa **DF-e** do prestador entrega os XMLs das notas
   emitidas, com série e número reais (§13). Na prática aparecem séries "de sistema" bem fora do óbvio
   (900, 70000…), não só a 1.
2. **Escolher uma série DEDICADA** que ele não use, e fixá-la na config. Assim a numeração da sua
   emissão fica **independente** da que o contribuinte gera por fora, para sempre — inclusive se ele
   voltar a emitir pelo portal no meio do mês.

> O contador local é por **(prestador, ambiente)** — ele **não** sabe de série. Trocar a série sem
> zerar/segregar o contador é outra forma de colidir.

---

## 6. DANFSe local (PDF) — gerado do XML da NFS-e

A API de PDF do governo (ADN) morre em 01/07/2026 → geramos o PDF localmente, a partir do XML
devolvido pelo SEFIN. Em Python a peça é a `BrazilFiscalReport` (DANFSE). Dois gotchas conhecidos
(da implementação de referência — verificar se a lib Python os reproduz):

1. **Rótulo de ambiente:** o teste de "sem validade jurídica" deve usar **`tpAmb===2`**, NÃO
   `ambGer===2`. Como toda nota nacional tem `ambGer=2`, usar `ambGer` marca **toda** nota como
   homologação/sem validade — inclusive as de produção. Regra: `homologacao = (tpAmb == 2)`.
2. **UF do "Local da Prestação":** resolver a sigla da UF pelo código IBGE do município de prestação
   (`cLocPrestacao`); sem isso o campo sai como `{município} / BR` (UF vazia).

3. **Totais aproximados de tributos (Lei 12.741/2012):** a linha é obrigatória nas informações
   complementares (NT 008 v1.03.01, nota 12 do item 2.4.5) — *"Federais: R$ ou % ; Estaduais: … ;
   Municipais: …"* ou, para quem declara o `pTotTribSN` (ME/EPP), *"Alíquota no Simples Nacional: %"*.
   A `BrazilFiscalReport` (até a 1.5.1) não lê o `pTotTribSN`; `danfse.classe_danfse()` o escreve.

Conteúdo do DANFSe: cabeçalho NFS-e + QR Code, chave de acesso, blocos Prestador / Tomador /
Serviço / ISSQN / Federal / IBS-CBS / Valores / Informações Complementares. A4 retrato.

---

## 7. Tomador — quando exige nome (E1235)

O SEFIN rejeita `<toma>` que tenha só CPF/CNPJ (**E1235**: `incomplete content ... expected
'CAEPF, IM, xNome'`). O portal-navegador preenchia o nome pela Receita; a **API não** (a consulta de
contribuinte é operação de município — o prestador recebe 404). Consequências para o pipeline:

- **Tomador identificado → precisa do `xNome`.** Obter de cadastro próprio (o usuário informa) ou,
  para CNPJ, da razão social pública (ex.: BrasilAPI) para não precisar perguntar.
- **Endereço do tomador é opcional** (`0-1`) — não exigido, mas **emitido quando fornecido**
  (desde 30/06/2026). O `<toma>` aceita, além de CPF/CNPJ + xNome, os campos OPCIONAIS na ordem
  do XSD: **`IM → end → fone → email`** (trocar a ordem = E1235). O `<end>` nacional é **bloco
  atômico** (tudo-ou-nada): `endNac(cMun 7díg, CEP 8díg) → xLgr → nro → xCpl? → xBairro`; faltando
  qualquer obrigatório (cMun/CEP/logradouro/bairro), omite o endereço inteiro. `fone` = só dígitos;
  `email` ≤ 80. O tomador do **exterior** (`NIF`/`cNaoNIF` + `endExt`) está no §22.
- **Consumidor final / não identificado** → omitir o bloco `<toma>` por completo.

---

## 8. IBS/CBS (reforma tributária)

O **leiaute** da DPS já está em **1.01** (RTC — NT 004 v2.0 / NT 007); ver `VERSAO_DPS` em `dps.py`.
O grupo `IBSCBS` é **opcional no schema** (`minOccurs=0`) e o montador o emite **só quando a
config pede** (`servico.ibscbs`, §14). Sem o bloco, a DPS sai exatamente como antes.

### O que a DPS leva — e o que ela NÃO leva

A DPS carrega só a **classificação** da operação; **nenhum valor** de IBS/CBS. Base de cálculo,
alíquotas e valores são **calculados pelo SEFIN** e voltam na NFS-e (`infNFSe/IBSCBS`). Medido numa
NFS-e de Regime Regular autorizada em produção (cStat 100, competência 10/2026): serviço de
R$ 180,00 com ISS de 3% → a NFS-e trouxe `vBC` 174,60 (o serviço **menos o ISSQN**), IBS UF 0,10%
(R$ 0,17), IBS municipal 0% e CBS 0,90% (R$ 1,57) — as alíquotas de teste de 2026.

Ordem do XSD (`TCRTCInfoIBSCBS`), depois de `<valores>`, como último filho do `infDPS`:

```
<IBSCBS>
  finNFSe        1      0 = NFS-e regular (única opção do leiaute)
  indFinal       0-1    operação de uso ou consumo pessoal (art. 57 da LC 214): 0 = Não, 1 = Sim
  cIndOp         1      código indicador da operação (tabela "INDOP", Anexo C) — 6 dígitos
                        (0-1 na NT 009: omitido com CST de não tributação, E0859)
  (tpOper, gRefNFSe, tpEnteGov)   0-1   não cobertos
  indDest        1      0 = o destinatário é o próprio tomador/adquirente; 1 = outro (exige <dest>)
  (dest, imovel)                  0-1   não cobertos
  <valores><trib><gIBSCBS>
    CST          1      situação tributária do IBS/CBS — 3 dígitos (ex.: 000 = tributação integral)
    cClassTrib   1      classificação tributária — 6 dígitos (ex.: 000001)
  </gIBSCBS></trib></valores>
</IBSCBS>
```

Esse é o grupo do leiaute de **produção**. Na NT 009 o `finNFSe` sobe para o `infDPS` e o
`CST`/`cClassTrib` sobem para `valores/trib`; no **Release 2** (pacote de 24/11/2026) também o
`indDest` sai do grupo e vira obrigatório no `infDPS`, logo depois do `toma`, em **toda** DPS
(§19).

O portal do governo (EmissorWeb), para o caso comum (destinatário = adquirente, compra **não**
governamental), emite exatamente esse mínimo: `finNFSe 0`, `indFinal 0`, `cIndOp`, `indDest 0` e
`gIBSCBS` com `CST` + `cClassTrib`. É o que este montador reproduz.

**Cronograma** (Ato Conjunto RFB/CGIBS nº 4, de 30/07/2026, na redação do
[nº 7, de 11/11/2026](https://cgibs.gov.br/upload/arquivos/202611/13061456-ato-conjunto-7-rfb-cgibs-alteracao-ato-4.pdf),
art. 1º, III — contado pelo **fato gerador**, que na
NFS-e é o `dCompet`, não o dia da emissão):

| Quem | Grupo IBS/CBS na NFS-e |
|---|---|
| **Regime Regular** (Lucro Presumido/Real), serviços da lista da LC 116 em geral | obrigatório desde **01/10/2026** |
| Regime Regular — condomínio, locação e serviços fora da LC 116 (alíneas "e" a "h") | obrigatório a partir de **01/01/2027** |
| Regime Regular — software/dados/streaming (1.03, 1.05, 1.09), transporte municipal (16.01) e plataformas digitais (alíneas "a" a "c") | obrigatório a partir de **01/03/2027** |
| **Simples Nacional** — alíneas "d" a "h": os serviços em geral | obrigatório a partir de **01/01/2027** (§ 1º, I) |
| **Simples Nacional** — alíneas "a" a "c": 1.03, 1.05, 1.09, 16.01 e plataformas digitais | obrigatório a partir de **01/03/2027** (§ 1º, II) |

O nº 7 adiou as datas que o nº 4 fixava em 01/12/2026.

⚠️ **Obrigatório não é o mesmo que rejeitado:** até 31/12/2026 o SEFIN **autoriza** a DPS sem o
grupo (medido em 01/10/2026: nota de um optante do Simples, competência 01/10/2026, autorizada sem o
grupo). A nota passa e fica em **desconformidade** — teste que passa não prova conformidade. Para o
Regime Regular isso custa dinheiro: a dispensa do recolhimento de 2026 é condicionada à obrigação
acessória (art. 348, § 1º). A data de 03/08/2026, citada em versões antigas deste
documento, vale para **NF-e/NFC-e**, não para a NFS-e.

Para o **Simples**, emite-se **sem** o grupo **até 31/12/2026** — ou até 28/02/2027 nos subitens
1.03, 1.05, 1.09 e 16.01 e nas plataformas digitais (sem `servico.ibscbs`, nada muda).
Para o **Regime Regular**, configure o grupo (§14) — nos serviços em geral ele já é obrigatório.

**Medido em homologação (31/10/2026, leiaute da NT 009):** um ME/EPP (psicologia, Rio de Janeiro)
emitiu com o grupo — `cIndOp 030101`, `CST 000`, `cClassTrib 000001`, `indFinal 1` — e o SEFIN
autorizou (cStat 100), devolvendo `vBC` igual ao serviço (o Simples não destaca ISS), IBS UF
0,10%, IBS municipal 0% e CBS 0,90%: as mesmas alíquotas de teste do Regime Regular. A NFS-e
ainda não traz o grupo `gTribSN` da NT 009 (ver §19).

**E0322 — o grupo exige o Item da NBS.** Sem `cNBS`, o SEFIN recusa **qualquer** DPS com IBS/CBS,
de qualquer regime (*"É obrigatório informar na DPS um item da NBS se for declarada qualquer
informação de IBS/CBS"*). O `validar()` recusa a config antes.

**E0859 — CST de não tributação recusa o `cIndOp`.** Medido em homologação (28/12/2026, leiaute
`20261208`): ME/EPP com exportação de serviço, grupo com `cIndOp`, `CST 410` (imunidade e não
incidência) e `cClassTrib 410004` → recusa *"Não é permitido informar cIndOp quando houver
indicação de não tributação IBS/CBS conforme consulta à calculadora IBS/CBS, segundo tabela CST"*.
Nos leiautes da NT 009 o `cIndOp` é opcional (`minOccurs=0`), e a DPS sai só com o `CST` e o
`cClassTrib`. No de produção (`20260209`) ele é obrigatório no XSD com qualquer CST, e a regra não é
aplicada: o SEFIN autorizou ali notas com CST de não tributação (820) **e** `cIndOp` até dez/2026.
Por isso o `validar()` só recusa o `cIndOp` nos leiautes da NT 009, e quem passa do v1.01 para o
v1.02 tem de tirá-lo da config.
O texto oficial (Anexo VI v1.04.02) vale para todo CST com `ind_gIBSCBS = 0` na calculadora do
IBS/CBS, e o **E0860** exige o `cIndOp` quando o indicador é 1. A lib aplica a exceção só ao 410, o
único medido na v1.02 (`CST_IBSCBS_SEM_CINDOP`); outro CST entra quando for medido. Com os demais
CST o `cIndOp` segue obrigatório.
A mesma DPS sem o `cIndOp` (leiaute `20261208`, homologação, dez/2026): **aceita**, e a NFS-e
devolve o grupo da DPS com o `CST` e o `cClassTrib` pedidos, sem `cIndOp`. A NFS-e traz ainda
um segundo `IBSCBS`, em `infNFSe`, só com os totais (`totCIBS/vTotNF`): quem confere o grupo
emitido procura o de `infDPS`.

**De onde tirar os códigos:** o **Anexo VIII** (tabela de correlação, gov.br/nfse › documentação
técnica › RTC) liga cada item da LC 116 ao NBS, ao `cIndOp` e ao `cClassTrib` — psicologia (04.16):
NBS 1.2301.98.00, `cIndOp` 030101 (prestado no estabelecimento do fornecedor). O `cClassTrib`
vem **em branco** para vários itens, entre eles os de profissão regulamentada, que podem ter
redução de alíquota: é a decisão que a contabilidade tem de tomar, não a lib.

**No Simples, a regra de partida é a tributação integral (`cClassTrib 000001`, `CST 000`).** O
optante que recolhe pelo DAS não paga o IBS/CBS pela nota — o grupo informa, não cobra à parte —,
então a classificação começa pela integral e a redução de cada item (profissão regulamentada etc.)
entra depois, se e quando a contabilidade decidir lançá-la. A lib não escolhe: o `cClassTrib` vem
da config.

### O Simples no IBS/CBS: `regApIBSCBSSN` e `cAtvSN` (NT 009 §2.4, leiaute `nt009-sn`)

A NT 009 (v1.01, 11/09/2026; leiaute no Anexo VI v1.04.01, hoje v1.04.02) criou dois campos para o
optante do Simples. **Nenhum pacote de esquemas os publicou até 05/12/2026** — nem o de produção
(09/02) nem os da produção restrita (20/10 e 24/11): mandá-los hoje é E1235. O cronograma oficial os
põe no **Release 4, em 24/12/2026** (produção restrita e produção). Por isso a lib os emite só no
leiaute **`nt009-sn`** — o pacote do Release 2 (24/11) mais os dois campos, **não oficial** —, que
**nenhum ambiente aplica sozinho** e entra quando a config o força (`"leiaute": "nt009-sn"`). Quando
o pacote oficial sair, o leiaute ganha a data dele e passa a ser o do ambiente que o aplicar.

| Campo | Onde | Domínio | Linha do Anexo VI |
|---|---|---|---|
| `regApIBSCBSSN` | `prest/regTrib`, depois do `regApTribSN` e antes do `regEspTrib` | 1 = IBS e CBS pelo SN · 2 = CBS pelo SN e IBS pelo regime regular (quem passou do sublimite) · 3 = os dois pelo regime regular | 153 (v1.04.01) · 157 (v1.04.02) |
| `cAtvSN` | `serv/cServ`, depois do `cNBS` e antes do `cIntContrib` (e do `xDescServ`) | 07 a 14 e 90 (a numeração da LC 123, só o que cabe numa NFS-e) | 231 (v1.04.01) · 235 (v1.04.02) |

Na config: `prestador.regime.regApIBSCBSSN` (inteiro) e `servico.cAtvSN` (texto; `"7"` sai `07`).

As regras de negócio (Anexo VI, aba RN DPS_NFS-e):
- **RN 313 e 449** — os dois são **obrigatórios** para o ME/EPP (`opSimpNac=3`) e o optante
  pendente (`4`). MEI e Não Optante não os informam. A lib cobra os dois no `nt009-sn` (no
  `validar()`, quando a config força o leiaute, e no `montar_dps`).
- **RN 451–453** — a atividade é **amarrada ao item**, nos dois sentidos: 16.01 ↔ `10`;
  99.04.01 ↔ `11`; 7.02 e 7.05 ↔ `12` (Anexo III) ou `13` (Anexo IV). O `validar()` recusa a
  quebra antes do SEFIN.
- O que o SEFIN **calcula e devolve na NFS-e** (não vai na DPS): `vReceitaBrutaSN`, o grupo
  `gTribSN` (`pIBSSN`/`vIBSSN`/`pCBSSN`/`vCBSSN`, quando o regime é 1 ou 2) e o `tpRBSN` da
  classificação tributária.

**Config preparada antes da virada:** nos leiautes de hoje os dois campos ficam de fora da DPS,
byte a byte — dá para gravá-los já e só trocar o leiaute no dia (`tests/test_simples_ibscbs.py`).
Se o leiaute for forçado num ambiente que ainda não o tem, o E1235 cita um dos dois e a lib diz
para voltar ao `20261124`.

O **optante pendente** (`opSimpNac=4`) ainda não é coberto: o validador o recusa.

Ainda **não cobertos** (o validador recusa a config em vez de emitir pela metade): destinatário
diferente do adquirente (`indDest=1` → grupo `<dest>`), compra governamental (`tpEnteGov`), nota
de ajuste/referência (`gRefNFSe`), imóvel, redução/diferimento (`gTribRegular`, `gDif`) e crédito
presumido (`cCredPres`).

---

## 9. Dependências de sistema (cripto e PDF)

- **Leitura do `.pfx` ICP-Brasil:** certificados A1 ICP-Brasil usam cifras legadas (RC2/3DES) que o
  OpenSSL 3 desabilita por padrão. Na referência PHP isso exigiu `openssl-legacy.cnf` +
  `OPENSSL_CONF` (o SDK reportava "senha incorreta", enganoso). **Em Python**, validar se a
  `cryptography` (`load_key_and_certificates`) lê o `.pfx` direto; se topar com o mesmo bloqueio de
  cifra legada, é o ponto a tratar (não é "senha errada"). O `Certificado` tenta o `openssl
  pkcs12 -legacy` como fallback, com a senha pela **entrada padrão** (nunca no argv, que qualquer
  processo lê em `/proc`) e o PEM pela saída padrão (a chave em claro não toca o disco), e
  reembala num PKCS#12 moderno: `Certificado.pkcs12_bytes()` é o que a assinatura e o mTLS usam
  (`pkcs12_data=`). Antes da 1.7.0 eles reliam o arquivo original — o objeto abria e a emissão
  dava "senha inválida".
- **Quem é o titular:** `Certificado.tipo_documento` diz `"CNPJ"` (e-CNPJ) ou `"CPF"` (e-CPF) —
  o `cnpj` (nome antigo) devolve o CPF de um e-CPF. Fontes, em ordem: depois do `:` do CN
  ICP-Brasil; sem `:`, um CNPJ com DV válido dentro do CN; sem ele, a SAN (otherName
  `2.16.76.1.3.3` = CNPJ; `2.16.76.1.3.1` = nascimento + CPF da pessoa física).
- **QR Code / PNG** no DANFSe: garantir as deps da lib de PDF.

---

## 10. ★ Inscrição Municipal do prestador: quem decide é o **CNC**, por **CNPJ**

Esta é a regra que mais custou tempo — e a que quase toda documentação erra, porque a intuição diz
"o município X exige IM". **Não existe isso.** Quem responde é o **CNC** (Cadastro Nacional de
Contribuintes) e ele responde **por CNPJ**: dois prestadores da **mesma cidade** podem exigir coisas
**opostas**.

São **três** situações, e todas as três aparecem na prática:

| Situação | `inscricao_municipal` | Se errar |
|---|---|---|
| Município **sem** cadastro no CNC | **vazio / `null`** — não mandar | **E0120** — "IM não deve ser informada, pois não existem informações complementares no CNC" |
| Município com CNC **e o CNPJ tem IM lá** | **mandar** a IM | **E0116** — "a IM deve ser informada… conforme CNC do município emissor" |
| Município com CNC, **mas aquele CNPJ não tem IM lá** | **vazio / `null`** — não mandar | — (emite limpo) |

A terceira linha é a que quebra a intuição: o município está anotado como "exige IM", e mesmo assim
**aquele** CNPJ emite sem. Por isso a config trata a IM como **opcional** e o montador **omite** o
elemento quando ela vem vazia (regressão `test_prestador_sem_im_omite_o_elemento`).

### Como descobrir sem chutar
1. **Leia o XML que o próprio contribuinte já emitiu** para aquele CNPJ (§13). Se o `<prest>` das
   notas dele leva `<IM>`, mande; se não leva, não mande. O portal é o espelho do CNC — isso é fato
   sobre o que o município **aceitou**, não suposição.
2. Só então, se ainda houver dúvida, a **nota canário** (§13).

> ⚠️ **Homologação MENTE sobre IM/CNC.** O ambiente de produção restrita chega a devolver **E0116
> com e sem** a IM, o que parece "bloqueio externo" e manda você caçar o problema no lugar errado.
> E o contrário também acontece: um prestador cujas notas de **produção** saem **sem** IM (DPS
> montada pelo próprio portal do governo, autorizada) levou **E0116** em homologação sem ela — e
> foi autorizado lá só com a IM antiga do sistema da prefeitura. O CNC de homologação não é o de
> produção.
> Para **IM, CNC e adesão do município**, o único ambiente que responde a verdade é **produção**.
> (No mesmo espírito: **nem todo município existe em homologação** — para muitos, não há teste
> possível antes da nota real.)

> ⚠️ **Nunca preencha a IM "de enfeite"** (`0000`, `ISENTO`, o CNPJ repetido…) só para satisfazer o
> campo. Ou é recusado — ou, muito pior, **passa**, e você acaba de emitir uma nota fiscal **real com
> dado falso**. Omitir é sempre mais seguro que inventar; a validação desta biblioteca **recusa**
> IM sem dígito significativo justamente por isso. Se vier E0116 de verdade, peça a IM à prefeitura.

---

## 11. E0240 — o CEP que passa em toda validação e **não existe**

> `[E0240] O CEP informado para o endereço nacional do tomador do serviço não existe ou não pertence
> ao município do endereço do tomador`

O reflexo é procurar erro de digitação na mensagem que originou a nota. Quase nunca é isso —
**ninguém digitou CEP**. O caminho real costuma ser este:

1. O tomador é novo e o cadastro dele é criado **automaticamente** a partir da consulta de CNPJ.
2. A Receita guarda, para muitas empresas, o **CEP geral do município** (o `xxxxx-000`) em vez do CEP
   da rua.
3. Esse CEP **não existe** como CEP de logradouro: serviços de consulta (ViaCEP e afins) devolvem
   erro para ele, e a **SEFIN recusa** a DPS.
4. Como o cadastro só é reconsultado quando o tomador está **sem** endereço, o valor ruim fica
   gravado e a nota falha **de novo** a cada tentativa — sem nada de útil na mensagem original.

**Confirmar em 10 segundos:** consultar o CEP (ex.: `https://viacep.com.br/ws/<cep>/json/`) — se
voltar erro, é isso. **Achar o certo:** busca por UF + cidade + logradouro que a própria Receita
informou, casando pelo **bairro**; com mais de um candidato em bairros diferentes, **não chute**.

**Por que a validação local não pega:** a validação desta biblioteca é de **formato** (CEP com 8
dígitos, `cMun` com 7, logradouro e bairro não vazios) — e o CEP geral passa em todos esses testes.
Validar **existência** exigiria rede, o que uma lib de emissão não deve fazer no meio do envio. A
contramedida é de operação: **varrer os CEPs cadastrados** contra um serviço de consulta e corrigir
**antes** de precisar emitir.

> Relacionado: o endereço do tomador é **bloco atômico** (§7) — faltando um obrigatório, a biblioteca
> **omite o endereço inteiro** e **registra um WARNING** dizendo quais campos faltaram (nunca os
> valores). Guarda silenciosa é bug com cara de sucesso.

---

## 12. PIS/COFINS: o CST default e o que o portal do contribuinte emite

No bloco `valores/trib/tribFed/piscofins/CST`:

| CST | Significado |
|---|---|
| `00` | Nenhum |
| `08` | Operação sem Incidência |

O default desta biblioteca é **`08`**, e ele **é aceito** pelo SEFIN — há muita nota real em produção
emitida assim. Mas existem contribuintes cujo **próprio portal** emite **`00`** em centenas de notas.
Nenhum dos dois é "o certo" universal: **o critério é o XML que aquele contribuinte já emitiu** (§13).

Configurável por prestador em `servico.tributos.piscofins_cst` (`"00"` ou `"08"`). Não propague o
valor de um contribuinte para os outros — cada um pede a sua conferência.

### `tpRetPisCofins` — o tipo de retenção (NT 007)

Depois do `CST`, o `piscofins` aceita `tpRetPisCofins`. A NT 007 ampliou o domínio para **0 a 9**
(`0` = PIS/COFINS/CSLL não retidos, `1` = PIS/COFINS retidos, `3` = PIS/COFINS/CSLL retidos…); a
revisão antiga do XSD só tinha `1`/`2`. O SEFIN de produção aceita a nova (nota do Regime Regular
autorizada com `CST 00` + `tpRetPisCofins 0`, emitida pelo próprio portal do governo).

- **Obrigatório** quando o CST é tributável — qualquer um **fora** de `00`, `08` e `09` (**E0698**).
- Opcional nos outros; o portal manda `0` junto do `CST 00` no Regime Regular.

Configurável em `servico.tributos.tpRetPisCofins` (um dígito). Sem ele, o elemento é omitido e a
DPS do Simples sai idêntica à de sempre.

> **MEI é exceção total:** não emite o bloco `tribFed` (nem PIS/COFINS), sob pena de **E0676** — ele
> recolhe os federais no DAS-SIMEI (§3).

---

## 13. ★ Método: o XML que o contribuinte **já emitiu** é a fonte da verdade

A maior parte dos erros de configuração some quando se para de perguntar "qual código a atividade
dele usa?" e se passa a **ler as notas que ele já emitiu**. A caixa **DF-e** (distribuição de
documentos fiscais eletrônicos) entrega esses XMLs para o próprio contribuinte.

De um punhado de XMLs antigos saem, prontos e provados, quase todos os campos que travam a primeira
emissão:

| Campo | O que o XML antigo prova |
|---|---|
| `cTribNac` + `cTribMun` | a combinação que **aquele município administra** (evita E0312/E0315) |
| `<IM>` no `<prest>` | se o CNC tem IM para aquele CNPJ (§10) |
| `serie` / `nNFSe` | quais séries ele já usa — para escolher uma **dedicada** (§5) |
| `piscofins/CST` | `00` × `08` conforme o próprio emitente (§12) |
| `regTrib` | `opSimpNac` / `regApTribSN` / `regEspTrib` reais |

Isso vale mais que a resposta de qualquer pessoa envolvida: é o que o município **aceitou**, não o
que alguém acredita. Quando o dado do XML contradisser o que foi informado, **o XML vence** — já
aconteceu de o desdobro municipal "de cabeça" estar errado e o correto vir das próprias notas.

### A nota canário (quando não há homologação)
Para município que **não existe em homologação** (§10), o único teste possível é uma nota **real**:
valor mínimo, tomador conhecido, **uma só**. Se emitir, você aprendeu a verdade sobre IM/CNC/adesão
com a autoridade que importa. Ela é **documento fiscal**: cancele pelo caminho que o município aceita
(direto ou por pedido de análise) e **registre** o que foi feito. Antes de qualquer canário, valide
a DPS localmente e compare-a **campo a campo** com uma nota antiga do mesmo contribuinte — o canário
é para confirmar o que você já acha que sabe, não para descobrir no escuro.

---

## 14. ★ Regime Regular (Não Optante — Lucro Presumido/Real): a DPS é outra

O prestador **fora do Simples** (`opSimpNac=1`) não monta a DPS do ME/EPP com um número trocado.
Cinco pontos mudam, e cada um custa uma rejeição ou uma nota em desconformidade. Fonte da verdade:
uma NFS-e de Lucro Presumido **emitida pelo próprio portal do governo** (EmissorWeb) e autorizada
em produção (cStat 100) — o mesmo método do §13.

| Elemento | ME/EPP (`opSimpNac=3`) | **Não Optante (`opSimpNac=1`)** |
|---|---|---|
| `regTrib/regApTribSN` | presente | **omitido** — informar dá **E0162** (§3) |
| `prest/IM` | conforme o CNC (§10) | conforme o CNC (§10) — o portal omitiu num município que tinha IM no sistema antigo da prefeitura, e a SEFIN aceitou |
| `cServ/cNBS` | opcional | o portal manda (o **Item da NBS** é obrigatório na tela do Regime Regular) |
| `tribMun/pAliq` | ver §15 | **omitido** em município com convênio ativo (**E0617**): a alíquota vem da parametrização municipal |
| `tribFed/piscofins` | `CST` (default `08`, §12) | `CST 00` + `tpRetPisCofins 0` no portal (§12) |
| `totTrib` | `pTotTribSN` | **`pTotTrib`** (federal/estadual/municipal) — ou `indTotTrib` |
| grupo `IBSCBS` | a partir de 01/01/2027 ou 01/03/2027, conforme o serviço (§8) | **obrigatório** desde 01/10/2026 nos serviços em geral (§8) |

### `totTrib/pTotTrib` — o valor aproximado dos tributos (Lei 12.741/2012)

O Não Optante pode declarar `indTotTrib=0` (não informar), mas o portal emite o **percentual
aproximado** em três parcelas, cada uma de 0 a 100% (**E0706–E0708**):

```xml
<totTrib><pTotTrib>
  <pTotTribFed>11.33</pTotTribFed>   <!-- PIS 0,65 + COFINS 3,00 + IRPJ 4,80 + CSLL 2,88 -->
  <pTotTribEst>0.00</pTotTribEst>
  <pTotTribMun>3.00</pTotTribMun>    <!-- a alíquota do ISS do serviço -->
</pTotTrib></totTrib>
```

O exemplo é o de um serviço no **Lucro Presumido** (presunção de 32%: IRPJ 15% × 32% = 4,80%;
CSLL 9% × 32% = 2,88%; PIS/COFINS cumulativos 0,65% + 3%). Os números são da **contabilidade** do
prestador — não há fórmula universal: atividade com presunção diferente, adicional de IRPJ ou ISS
de outra alíquota mudam a soma. Configurável em `servico.tributos.pTotTrib` (as três chaves do
XSD). Esta biblioteca só o aceita para o Não Optante: para o ME/EPP o caminho é o `pTotTribSN` e
o MEI é isento (Decreto 8.264/2014, §3).

### `cNBS` — o Item da NBS

`serv/cServ/cNBS` (9 dígitos, tabela NBS do Anexo B do Manual Integrado), **depois** do `xDescServ`.
É opcional no XSD que o SEFIN aplica em produção (DPS do Simples sem ele é autorizada), mas o
portal o exige do Regime Regular e ele classifica o serviço para o IBS/CBS. Código fora da tabela
dá **E0316**. Configurável em `servico.cNBS`; vazio omite o elemento.

### O grupo IBS/CBS

Configurável em `servico.ibscbs` (§8): `CST`, `cClassTrib` (obrigatórios no bloco), `cIndOp`
(obrigatório, exceto na NT 009 com CST de não tributação: E0859), `indFinal` (opcional), `finNFSe` e
`indDest` (só `0` é suportado). O exemplo do portal para
manutenção de máquinas de um adquirente PJ: `cIndOp 050101`, `CST 000`, `cClassTrib 000001`,
`indFinal 0`, `indDest 0`. Os códigos são **decisão da contabilidade**, por operação — não copie
de outro prestador.

---

## 15. ★ ISS retido pelo tomador (`tpRetISSQN=2`)

A retenção é propriedade da **operação** (de quem é o tomador), não do prestador: o mesmo prestador
emite notas retidas para os tomadores que a lei municipal obriga a reter e não retidas para os
outros. A config desta biblioteca é **por prestador** — quem emite para os dois tipos de tomador
monta a config da nota com `servico.tributos.tpRetISSQN = 2` só naquela emissão.

`tpRetISSQN`: `1` = não retido (default) · `2` = retido pelo tomador · `3` = retido pelo
intermediário (exige o grupo `<interm>`, **não coberto**).

### O que a retenção exige — e proíbe

| Regra | E-code |
|---|---|
| o tomador tem de estar **identificado** (CPF/CNPJ) | **E0204** |
| o **endereço nacional** do tomador é **obrigatório** (o `<end>` deixa de ser opcional) | **E0237** |
| MEI não sofre retenção | **E0583** |
| prestador com regime especial (`regEspTrib≠0`) não sofre retenção | **E0588** |
| serviço imune, exportado ou sem incidência (`tribISSQN` 2/3/4) não tem retenção | **E0580** |

⚠️ O E0237 é o que pega de surpresa: o `<end>` do tomador é bloco **atômico** (§7) — se faltar um
campo, ele some inteiro, e a nota que sairia "sem o endereço" com ISS não retido passa a ser
**rejeitada** com retenção. O validador desta biblioteca confere os dois (E0204/E0237) antes do
envio.

### `pAliq` — quando a alíquota vai na DPS

Quem decide é o regime, o convênio do município de incidência e a retenção:

| Prestador | Convênio do município | Retenção | `pAliq` |
|---|---|---|---|
| Não Optante (`opSimpNac=1`) | **ativo** | qualquer | **proibido** (E0617) — o SEFIN aplica a alíquota parametrizada |
| Não Optante | não ativo (e `regEspTrib=0`) | qualquer | obrigatório (E0619) |
| ME/EPP, ISS pelo SN (`regApTribSN=1`) | qualquer | **sim** (`tpRetISSQN` 2/3) | **obrigatório** (E0621/E0628), mínimo 1,8% |
| ME/EPP, ISS pelo SN | qualquer | não | proibido (E0625/E0631) |
| ME/EPP, ISS fora do SN (`regApTribSN` 2/3) | ativo | — | proibido (E0635) |
| ME/EPP, ISS fora do SN | não ativo | — | obrigatório (E0640) |

Desde a 1.6.0 a biblioteca **emite `pAliq` quando a config informa** (`servico.tributos.pAliq`,
o ÚLTIMO filho do `tribMun`, depois de `tpRetISSQN`; `TSDec1V2`, ex. `2.01`). Sem o campo, nada
muda. O validador cobre a linha do ME/EPP com ISS pelo SN: retido **sem** `pAliq` = E0621, abaixo
de 1,8% = E0628, `pAliq` **sem** retenção = E0625; e qualquer `pAliq` acima de 5% (teto do ISS,
LC 116/2003, art. 8º, II). As linhas que dependem do convênio do município (E0617/E0619/E0635/
E0640) ficam com quem chama — o convênio se consulta com `Emissor.consultar_convenio()` (§21).

### Na NFS-e

Medido em homologação (Regime Regular, serviço de R$ 100,00, ISS 3%, mesma DPS com
`tpRetISSQN` 1 e 2): com a retenção a NFS-e devolve `vTotalRet` = o ISSQN (3,00) e `vLiq` =
97,00 — o valor que o prestador recebe; sem ela, `vTotalRet` some e `vLiq` = 100,00. A base do
IBS/CBS foi 97,00 **nos dois casos** (o serviço menos o ISSQN, retido ou não — §8). O DANFSe
imprime "Retenção do ISSQN: Retido pelo Tomador".

---

## 16. ★ Cancelamento — direto (e101101) × análise fiscal (e101103)

O cancelamento é um **evento**: um `pedRegEvento` assinado no `infPedReg` (mesmo perfil da DPS:
RSA-SHA1, `<Signature>` depois do nó assinado) e enviado em `gzip+base64` no campo
`pedidoRegistroEventoXmlGZipB64` de `POST /nfse/{chave}/eventos`.

| Modo | Evento | Quando | Efeito |
|---|---|---|---|
| `direto` | e101101 | o município aceita o cancelamento pelo contribuinte | nota cancelada na hora |
| `analise` | e101103 | o município **não** aceita o direto (ele volta **E0823**) | nota "em análise" até o fisco municipal deferir |

O que muda de um município para outro é só o modo — e não há como saber antes de tentar: o
direto recusado com E0823 diz que ali é análise. Mesmo pelo portal web é assim.

**A estrutura** (validada em homologação e idêntica, byte a byte, à da implementação de referência
que cancela em produção): `Id = "PRE" + chave + tipo do evento`; `tpAmb` → `verAplic` →
`dhEvento` → `CNPJAutor` (ou `CPFAutor`) → `chNFSe` → `e1011xx { xDesc, cMotivo, xMotivo }`.

- ☠️ **`xDesc` é enumeração e a SEFIN exige o texto ACENTUADO.** O XSD publicado (v1.01) lista
  `Solicitacao de Analise Fiscal…` sem acento; enviado assim volta **E1235**. Aceito:
  `Cancelamento de NFS-e` e `Solicitação de Análise Fiscal para Cancelamento de NFS-e`.
- `cMotivo`: **1** Erro na Emissão · **2** Serviço não Prestado · **9** Outros.
- `xMotivo` (justificativa): **15 a 255 caracteres** — o `TSMotivo` do XSD de eventos v1.01
  (`minLength 15`, `maxLength 255`). Até a 1.6.0 a lib parava em 200, sem fonte que o sustentasse;
  o limite que a SEFIN aplica de fato não foi medido ao vivo (uma recusa acima de 200 viria como
  E-code, sem nota cancelada à toa).
- **O autor é o emitente.** A chave traz o CNPJ/CPF de quem emitiu (§17): a lib recusa, antes de
  assinar, o cancelamento de uma chave de OUTRO emitente (`conferir_emitente=False`, no
  `montar_cancelamento` e no `Emissor.cancelar`, desliga, para quem pede por procuração — se a
  SEFIN aceita o pedido por procuração não foi medido).
- `dhEvento` leva o mesmo recuo do `dhEmi` (§4, E0008).
- Cancelar de novo uma nota já cancelada volta **E0840** ("o evento de Cancelamento já está
  vinculado à NFS-e") — medido em homologação. ☠️ **Mas o E0840 não prova o cancelamento:** o
  e101101 de uma nota que só tem o **pedido de análise** (e101103) volta o MESMO E0840, e a nota
  segue válida (medido em homologação: depois do e101103 registrado, `GET
  /nfse/{chave}/eventos/101101/1` deu 404 e `.../101103/1` deu 200). Por isso o `Emissor.cancelar`
  pergunta à SEFIN (`situacao_cancelamento`): só com um evento que cancela (101101, 105102,
  105104, 305101) a nota "JÁ estava cancelada"; com o pedido de análise é recusa; sem evento
  achado ou com a consulta falhando, ambíguo.
- ☠️ **A consulta de evento atrasa em PRODUÇÃO:** um cancelamento registrado deu 404 em
  `GET .../eventos/101101/1` cerca de 1 minuto depois e 200 cerca de 2 minutos depois (medido).
  "Não achei evento" não prova que a nota segue válida.
- Consulta de evento: `GET /nfse/{chave}/eventos/{tipo}/{seq}` → 200 com a lista `eventos` (o
  `arquivoXml` vem em base64 de base64+gzip); evento inexistente = **404 com corpo JSON**; rota sem
  o tipo ou o sequencial = 404 em HTML (rota errada, não "não existe"); `GET .../eventos` = 405.
- ☠️ **O ambíguo não é "falhou".** O pedido é UM POST, sem retentativa. Tempo esgotado depois do
  envio, conexão caída no meio, 5xx sem corpo, 2xx sem o evento: a SEFIN **pode** ter registrado.
  `RespostaEvento.desfecho` separa `registrado` · `recusado` (a SEFIN respondeu e não registrou) ·
  `nao_enviado` (a conexão nem abriu) · `ambiguo`. No ambíguo, confira a nota antes de repetir.
  Teto de relógio do pedido inteiro: `prazo_s` (90 s no `Emissor.cancelar`, como a referência PHP)
  — sem ele, uma resposta que goteja segura a chamada, porque o `timeout` vale entre bytes.
- **Substituição** é outro evento (e105102, com motivos próprios) e ainda não está na lib.

## 17. Consulta da NFS-e pela chave

`GET /nfse/{chave}` devolve `nfseXmlGZipB64` — o mesmo XML da emissão, de onde sai o DANFSe.
404 = a chave não existe. Qualquer outro status é "não deu para saber", **nunca** "não existe".
É o que permite à nota recuperada (`ja_emitida`) chegar com o XML, e não só com a chave.

O XML da NFS-e **não traz `<chNFSe>`**: a chave mora no `Id` do `infNFSe` (`NFS` + 50 posições).
E o `nNFSe` está dentro da própria chave (posições 24 a 36), o que serve de reserva quando o XML
não veio. Layout: cMun 7 · **ambGer 1** · tpInsc 1 · CNPJ/CPF 14 · nNFSe 13 · AAMM 4 · código 9 · DV 1
(conferido contra 325 NFS-e autorizadas). A 8ª posição é o ambiente **gerador** (2 = Sistema
Nacional em toda nota nacional), não produção/homologação: a chave não diz o ambiente. A 9ª é o
tipo da inscrição do emitente (1 = CPF, 2 = CNPJ — o 2 conferido em notas reais) e as 14 seguintes,
a inscrição (o CPF completado com zeros à esquerda, por dedução: falta uma nota real de prestador
pessoa física para conferir). `chave.emitente_da_chave` / `chave.chave_do_emitente`.

## 18. Distribuição DF-e — a caixa postal do CNPJ (ADN)

`GET https://adn.nfse.gov.br/contribuintes/DFe/{NSU}?cnpjConsulta={CNPJ}&lote=true`, com o mesmo
certificado (homologação: `adn.producaorestrita.nfse.gov.br`). Traz tudo o que está ligado ao
CNPJ: as notas que ele **emitiu**, as que **recebeu** como tomador e os **eventos**.

- Resposta: `StatusProcessamento` + `LoteDFe[]`; cada item tem `NSU`, `TipoDocumento` (`NFSE` |
  `EVENTO`), `ChaveAcesso`, `TipoEvento` (texto, ex. `CANCELAMENTO`), `DataHoraGeracao` e
  `ArquivoXml` (o XML em `gzip+base64` — com `lote=true` ele já vem embutido).
- ~50 itens por página. A próxima página parte do **maior NSU recebido**; guarde-o para a
  sincronização seguinte (o NSU só cresce).
- O fim vem como `StatusProcessamento` de "nenhum documento" — e a grafia muda: já veio
  `NenhumDocumentoLocalizado` e, em 31/10/2026, `NENHUM_DOCUMENTO_LOCALIZADO`. Compare sem caixa
  nem `_`. O HTTP pode ser 404 nesse caso, com o corpo JSON normal.
- **Limite de taxa (HTTP 429):** pausa de ~1 s entre páginas e, no 429, a MESMA página de novo
  com espera crescente (3, 6, 9… s) — é o que a implementação de referência faz em produção para
  baixar caixas de centenas de notas.
- **Emitida × recebida:** o XML não diz de que lado o CNPJ está — compare o CNPJ do `<prest>` da
  DPS (sem ele, o do `<emit>`) com o do certificado.
- ☠️ **O `ChaveAcesso` de um EVENTO é a chave da própria nota.** Gravar tudo como `<chave>.xml` faz
  o evento apagar a nota (ou outro evento dela) na pasta e num ZIP. O NSU é único na caixa:
  `DocumentoDfe.nome_arquivo()` dá `<chave>.xml` à nota e `<chave>_ev<NSU>.xml` ao evento (o
  sequencial do evento não serve: repete entre tipos). `DocumentoDfe.gravar(pasta)` grava assim, de
  forma atômica (temporário + `os.replace`).
- **O XML embutido pode não ser UTF-8** (prefeitura conveniada com `encoding="ISO-8859-1"`). A lib
  guarda os bytes (`xml_bytes`, que é o que se grava), decodifica pela codificação declarada e
  lista em `RespostaDfe.ilegiveis` o NSU que não deu para ler — o NSU passa por ele, então alguém
  decide. Até a 1.6.0 o item sumia calado.
- **Tempo contado:** `sincronizar(..., prazo_s=…)` é o teto de relógio da sincronização inteira —
  estourado, devolve as páginas completas (`tem_mais`, `prazo_esgotado`), com o `ultimo_nsu`
  consistente; `ao_receber_pagina` grava à medida. Quem roda dentro de um processo que outro mata
  (timeout de subprocesso) precisa dos dois: sem eles, nada ficava em disco e o NSU não andava.
- **Certificado do servidor:** o ADN é sempre conferido, mesmo para o prestador de município com
  endpoint próprio sem conferência (§1).

## 19. ★ Os leiautes do XSD: produção (09/02/2026) × NT 009 (Release 1: 20/10/2026 · Release 2: 24/11/2026)

Os pacotes oficiais de esquemas da DPS publicados até 07/12/2026 têm a **mesma** `versao="1.01"` —
o atributo não diz qual vale. Quem diz é o **ambiente** (e o endpoint). Desde 07/12/2026 a
homologação exige `versao="1.02"` (abaixo):

| Pacote | Leiaute na lib | Onde vale |
|---|---|---|
| `nfse-esquemas_xsd-v1-01-20260209.zip` | `20260209` (`LEIAUTE_PRODUCAO`) | produção — os endpoints v1.01, inclusive depois de 07/12/2026 |
| `esquemas_prod_restrita_20261020.zip` (Release 1 da NT 009) | `20261020` (`LEIAUTE_NT009`) | produção restrita de 31/10 a 24/11/2026; hoje, nenhum ambiente |
| `esquemas-xsd-producao-restrita-20261124.zip` (Release 2 da NT 009) | `20261124` (`LEIAUTE_NT009_R2`) | produção restrita (homologação) de 24/11 a 07/12/2026 |
| `esquemas-xsd-v1.02-20261208.zip` (v1.02, Releases 1–3) | `20261208` (`LEIAUTE_NT009_R3` = `LEIAUTE_V102`; até 09/12/2026 chamado `nt009-r3`) | homologação desde 07/12/2026 e endpoints `/v2` da produção desde 08/12/2026 |

Uma DPS que passa num é **E1235** nos outros. A lib escolhe pelo ambiente — homologação no
`20261208` (desde 07/12/2026; antes, `20261124`), produção no `20260209` — e a config pode forçar
(`"leiaute": "20261208"`, que na produção vai aos endpoints `/v2`; abaixo). O `20261020` e o `20261124` seguem aceitos (por config, ou gravados por
uma virada antiga, que a recusa do `versao` vira sozinha), mas nenhum ambiente os aplica mais.

**O cronograma real (aviso do portal de 04/12/2026).** Os Releases 1, 2 e 3 da NT 009 entram em
produção em **07/12/2026** — não em 01/12, como o portal anunciara em 29/10 —, e entram em
**endpoints NOVOS** da Sefin Nacional e do ADN, com os leiautes da **versão 1.02** (as URLs só
saem no portal em 07/12). Os endpoints de hoje (v1.01) **continuam** no pacote de 09/02/2026
durante a transição, com descontinuação ainda sem data; a recomendação é adequar-se até
01/01/2027. O Release 3 entra também na produção restrita em 07/12. Os campos do Simples (§8:
`regApIBSCBSSN`, `cAtvSN`, `opSimpNac=4`, `gTribSN`) só vêm no **Release 4, em 24/12/2026**.
Consequência para a lib: na produção v1.01 nada troca de pacote em 07/12; a v1.02 é um leiaute
novo, num endpoint novo, que entra aqui quando o pacote e as URLs saírem.

**A homologação virou a v1.02 no MESMO endpoint (medido em 07/12/2026).** Neste dia a produção
restrita (`sefin.producaorestrita.nfse.gov.br/SefinNacional`, o endereço de sempre) passou a
recusar **toda** DPS com `versao="1.01"`: **E1235** *"The 'versao' attribute is invalid - The value
'1.01' is invalid according to its datatype 'TVerNFSe' - The Pattern constraint failed"*. Não há
endpoint novo na homologação. O que ela aceita:

- a DPS **do Release 2** (a mesma estrutura do `20261124`: `indDest` no `infDPS`, `finNFSe`
  obrigatório) com **`versao="1.02"`** — autorizada para um ME/EPP de João Pessoa e para um de
  São Paulo (as duas canceladas em seguida pelo evento 1.02), sem mudar nada no `infDPS`. O `versao` fica na raiz `<DPS>`, fora do assinado;
- o **pedido de evento** (`pedRegEvento`) também com `versao="1.02"`: o cancelamento em `1.01`
  volta o mesmo E1235 do `TVerNFSe`, e em `1.02` é registrado;
- a **chave nova** da §2.17: as 9 posições do código aleatório viram a **série da DPS (5)** + um
  **código alfanumérico (4)** — ex. `…2612` `00002A7Z2` `0` para a série 2. As 36 primeiras posições
  (até o AAMM) não mudam: o número e o emitente se leem igual (`chave.py`);
- a NFS-e devolvida vem com `<NFSe versao="1.02">` e `verAplic` `SefinNacional_1.8.0`.

*(Histórico — resolvido em 09/12/2026 pelo pacote oficial `20261208` e pelos endpoints `/v2`, ver
"A v1.02 na PRODUÇÃO" abaixo.)* O pacote OFICIAL de esquemas da v1.02 e as URLs dos endpoints novos de produção **não estavam no
portal** em 07/12/2026 (Documentação Técnica e APIs conferidas à noite). Até saírem, a lib trata
a v1.02 da homologação como o leiaute **`nt009-r3`** (`LEIAUTE_NT009_R3`): a DPS do Release 2 com
`versao="1.02"`. O esquema que a suíte usa para ele (`tests/xsd/nt009-r3/`) **não é oficial**: é o
`20261124` com o `TVerNFSe` trocado para `1\.02` (a única diferença que o SEFIN acusou). O
`nt009-sn` passa a ser o `nt009-r3` mais os dois campos do Simples (também `1.02`): só será aceito
num endpoint v1.02.

| Leiaute | `versao` da DPS | Onde vale |
|---|---|---|
| `20260209` | `1.01` | produção, endpoints v1.01 (os de hoje) |
| `20261020` / `20261124` | `1.01` | nenhum ambiente desde 07/12/2026 |
| `nt009-r3` | `1.02` | homologação, desde 07/12/2026 (mesmo endpoint) |
| `nt009-sn` | `1.02` | só por config (Release 4, 24/12/2026) |

O pedido de evento segue o **ambiente**, não o leiaute: `1.02` na homologação, `1.01` na produção
(o cancelamento vai ao endpoint, e o endpoint v1.01 da produção é o único de produção conhecido).
A produção v1.02 (endpoints novos) entra quando as URLs saírem: ali a DPS e o evento vão em `1.02`.

A **virada automática** (abaixo) reconhece também esta recusa: E1235 citando o `TVerNFSe` (ou o
atributo `versao`) troca de `versao` — de um leiaute `1.01` para o `nt009-r3`; do `nt009-r3` (ou do
`nt009-sn`) para o de produção, o único `1.01` que algum endpoint ainda aplica.

**A virada é automática (desde a 1.9.0).** No dia em que o SEFIN de um ambiente trocar de pacote,
a DPS no leiaute antigo volta **E1235 citando o `finNFSe` ou o `indDest`** (as mensagens estão em
`config.leiaute_recusado`). O `Emissor.emitir` então manda **a mesma DPS** (mesmo nDPS, mesmo Id)
de novo, no leiaute que `config.outro_leiaute` tira da recusa, **uma vez só**:

- da produção, vai ao da homologação de hoje (`nt009-r3`);
- com a recusa citando o `TVerNFSe`/`versao` (07/12/2026), troca de `versao`: de um `1.01` ao
  `nt009-r3`, de um `1.02` ao de produção;
- de um da NT 009 com a recusa citando o `finNFSe`, volta à produção;
- de um da NT 009 com a recusa citando **só** o `indDest` (o `finNFSe` passou: o SEFIN aplica a
  NT 009, mas o outro release), vai ao outro release — é o caso de quem gravou o `20261020`;
- recusa de esquema não cria nota, então o reenvio não duplica nada; resposta que não veio (rede)
  **nunca** vira, porque ali a nota pode ter nascido;
- se o esquema passou (autorizada, ou recusada por regra de negócio), o leiaute vale a partir daí e
  fica gravado em `<out_dir>/leiaute_<ambiente>.txt`: a próxima emissão já sai nele, sem a recusa;
- vale nos dois sentidos (se o governo recuar, a lib volta junto);
- leiaute **forçado** na config não vira: a mensagem só ganha a dica de qual configurar.

O que muda na DPS que esta lib monta (o resto do pacote não toca nela):

| | produção (20260209) | NT 009 Release 1 (20261020) | NT 009 Release 2 (20261124) |
|---|---|---|---|
| `finNFSe` | dentro do `IBSCBS`, só quando há o grupo | no `infDPS`, entre `cMotivoEmisTI` e `chNFSeRej` — **obrigatório em toda DPS** | igual ao Release 1 |
| `indDest` | dentro do `IBSCBS`, depois do `cIndOp` | igual à produção | no `infDPS`, entre `toma` e `interm` (com o `dest?` logo depois) — **obrigatório em toda DPS**, com ou sem o grupo IBS/CBS; sai do `IBSCBS` |
| `xDescServ` | depois do `cTribMun` | o último do `cServ`, depois do `cNBS`/`cIntContrib` | igual ao Release 1 |
| `CST` + `cClassTrib` | em `IBSCBS/valores/trib/gIBSCBS` | em `IBSCBS/valores/trib`; o `gIBSCBS` fica só para crédito presumido, tributação regular e diferimento | igual ao Release 1 |
| `cIndOp` | obrigatório no grupo | opcional no esquema (a lib segue exigindo, porque o Anexo VIII o dá por item; com CST de não tributação, o 410, sai sem ele: o SEFIN o recusa, E0859, §8) | igual ao Release 1 |
| `serv/comExt` | `vServMoeda` obrigatório; `nDI?`/`nRE?`; modos 0–4 | igual à produção | sem `vServMoeda`; `nFatura?`/`vFatura?` depois do `tpMoeda`; `nDUIMP?`/`nDUE?` no lugar de `nDI`/`nRE`; `nContCambio?` depois do `mdic`; modo **5** (consumo concomitante) — §22 |
| CNPJ | `[0-9]{14}` | alfanumérico `[0-9A-Z]{14}` | igual ao Release 1 |

O pacote de 24/11 traz ainda o que esta lib não monta: o grupo `condominios` (99.05, item do
Release 3 que já veio no esquema) no `IBSCBS`, o
`cMun` no `atvEvento` (12.13 e 17.10), o `vAjusteBCIBSCBSComExt` nos valores e, só na NFS-e, o
`verCalcIBSCBS`. A chave da NFS-e **não** muda no 20261124 (o código aleatório de 9 dígitos
segue): a troca para série (5) + código alfanumérico (4) é da v1.02 (NT 009 §2.17, Release 3) — a
lib já trata
a chave como `[0-9A-Z]{50}` e lê número e emitente nas mesmas posições (`chave.py`).

O resto da NT 009 que os pacotes de 20/10 e 24/11 **ainda não têm** (conferido no XSD):
`regApIBSCBSSN` e `cAtvSN` (regime de apuração do IBS/CBS e atividade do Simples), `opSimpNac=4`
(optante pendente), `gIBSCBSAjuste` e os tipos das notas de ajuste, e na NFS-e o `gTribSN` e o
`vReceitaBrutaSN`. Quando chegarem num pacote novo, entram aqui antes do código.

O `regApIBSCBSSN` e o `cAtvSN` já estão na lib, no leiaute **`nt009-sn`** (só por config; §8). O
esquema que a suíte usa para ele (`tests/xsd/nt009-sn/`) **não é oficial**: é o pacote OFICIAL de
24/11 (Release 2) com os dois elementos nas posições do Anexo VI v1.04.02, para provar a ordem — ver
o README de lá. A DPS do `nt009-sn` é, portanto, a do Release 2 (com o `indDest` no `infDPS`) mais
os dois campos. Só vira leiaute de verdade com o pacote do Release 4.

**Eventos e DF-e não mudaram** entre os pacotes de 09/02 e 20/10 (`pedRegEvento`, `evento`,
`tiposEventos` iguais): o cancelamento da §16 vale nos dois.

> **Defeito no esquema de PRODUÇÃO:** o padrão da série (`TSSerieDPS`) vem como
> `^0{0,4}\d{1,5}$`. Em XSD, `^` e `$` são caracteres literais, então num validador estrito
> (libxml2/lxml) **nenhuma** série passa — o SEFIN aceita, logo trata os dois como âncoras. Quem
> valida a DPS localmente contra esse pacote precisa tirar os dois caracteres; os pacotes da NT 009
> já corrigiram. Os esquemas que a suíte usa estão em `tests/xsd/` (com esse único ajuste anotado).

**Validado ao vivo em homologação (31/10/2026)**, ME/EPP do Rio de Janeiro, no Release 1: a DPS sem
o grupo IBS/CBS autorizada no leiaute novo (o E1235 sumiu), e com o grupo também (§8). As duas
canceladas. O Release 2 (05/12/2026) está provado **contra o XSD oficial** (toda variante da suíte,
inclusive locação e exportação), ainda **sem** emissão ao vivo na homologação.

### A v1.02 na PRODUÇÃO: endpoints novos (08/12/2026)

As Releases 1, 2 e 3 da NT 009 entraram em produção em **08/12/2026, ~20h**, em **endpoints
novos**, que só aceitam a v1.02; os de sempre seguem na v1.01 (pacote 09/02/2026) durante a
transição, **sem data de descontinuação** (a recomendação do portal é adequar até 01/01/2027).

| | v1.01 (como antes) | v1.02 |
|---|---|---|
| SEFIN produção | `https://sefin.nfse.gov.br/SefinNacional` | `https://sefin.nfse.gov.br/v2` |
| SEFIN homologação | — (recusa 1.01 desde 07/12) | `https://sefin.producaorestrita.nfse.gov.br/SefinNacional` |
| ADN contribuintes (caixa DF-e) | `https://adn.nfse.gov.br/contribuintes` | o mesmo (`/v2/contribuintes` dá 404, 09/12/2026) |
| esquema | `20260209` | `20261208` (o oficial `esquemas-xsd-v1.02-20261208`, o mesmo zip nos dois ambientes) |

- **O contrato é o mesmo**: o swagger de `/v2` é o de `/SefinNacional` com outra `basePath`
  (conferido em 09/12/2026, com mTLS — a página de documentação recusa sem certificado).
- **Quem escolhe o endpoint é a versão do leiaute** (`sefin.resolver_endpoint(..., versao=)`):
  `Emissor` pergunta a idempotência e envia no endpoint da versão do leiaute da config. Na
  produção o padrão segue o `20260209` (v1.01); `"leiaute": "20261208"` leva a config à v1.02.
- **Cancelamento**: o `pedRegEvento` sai na versão do leiaute da config e vai ao endpoint dela.
  Para a nota emitida na OUTRA versão, `Emissor.cancelar(..., versao=)`. **Medido em produção em
  23/12/2026** (duas notas de R$ 1,00, canceladas): a nota 1.01 se cancela pelo `/v2`; a 1.02 **não**
  se cancela pelo endpoint antigo (**E1235** no `Id` do pedido: a chave nova tem letra), que também
  não a consulta (HTTP 400). Config em 1.01 e nota em 1.02 → `versao="1.02"`.
- **Provado em produção em 09/12/2026** (ME/EPP de São Paulo, Simples, tomador CPF, R$ 1,00): a DPS
  `versao="1.02"` no `20261208` foi autorizada pelo `/v2` (cStat 100; a NFS-e volta com
  `versao="1.02"` e a **chave no formato novo** da §2.17, terminando em série + código alfanumérico),
  e o cancelamento direto (e101101, `pedRegEvento` 1.02) foi registrado pelo mesmo `/v2` 19 s depois.
  Sem o grupo IBS/CBS (o Simples só o informa a partir de 2027), sem recusa.
- O leiaute `20261208` é o que a lib chamou de **`nt009-r3`** de 07 a 09/12/2026 (antes do pacote
  sair); o nome velho segue aceito na config e no arquivo da virada.
- O pacote oficial difere do `nt009-r3` de teste só no que a lib não monta — `emitRepres`
  (emissão por representação, opcional), `trib` opcional em `valores`, a ordem
  `xTpDesconto`/`vDesconto` dos condomínios —, nos padrões da chave nova (§2.17: série 5 +
  código alfanumérico 4) e dos Id de evento, e no teto do `gAjusteBCLocImoveis`: **10** por unidade
  (era 1000). A lib aplica o 10 na v1.02 (`imovel.max_ajustes`).
- A série da DPS (`TSSerieDPS`) na v1.02 é `[0-9]{1,4}|[0-8][0-9]{4}`: com 5 dígitos, não começa
  em 9.

## 20. Atividade/Evento (`atvEvento`) — obrigatório no item 12 da lista

O `cTribNac` do **item 12** da lista de serviços (diversões, lazer, entretenimento, competições
esportivas…) exige o grupo `serv/atvEvento` (`TCAtvEvento`); sem ele o SEFIN devolve **E0390**. É
também o item cujo ISS é devido no **local do evento** (LC 116/2003, art. 3º).

- Posição: dentro de `<serv>`, depois de `comExt`/`obra` e antes de `explRod`/`infoCompl`.
- Filhos: `xNome` (1-255) → `dtIni` → `dtFim` (`TSData`, AAAA-MM-DD) → **um dos dois**:
  `idAtvEvt` (identificação que o município dá ao evento) **ou** `end` (`TCEnderecoSimples`:
  `CEP` → `xLgr` → `nro` → `xCpl?` → `xBairro`, endereço nacional).
- Na lib: `servico.evento` = `{nome, inicio, fim, id}` ou `{nome, inicio, fim, endereco: {cep,
  logradouro, numero, complemento?, bairro}}`. Vazio = grupo omitido (a DPS de quem não é do item 12
  não muda). O `validar()` acusa o E0390 antes do envio, datas fora do formato, fim antes do início
  e endereço incompleto.
- **E0392 — o contrário do E0390:** o grupo **não é permitido** fora do item 12, exceto no 99.01.01
  (Anexo I). O `validar()` acusa.
- **E0398:** o CEP do evento tem de ser do município do local da prestação (Anexo I). A lib **não**
  confere (não tem a base de CEPs): é a SEFIN quem recusa.
- **Tamanhos do XSD:** `idAtvEvt` até 30 (o `validar()` recusa acima — identificador não se corta);
  `xLgr` 255, `nro` 60, `xCpl` 156, `xBairro` 60 (o montador corta, como no tomador).
- **Datas só `AAAA-MM-DD` com ano 20xx** (o `TSData`). Do Python 3.11 em diante o
  `date.fromisoformat` aceita também `20261104` e `2026-W45-3`, que o XSD recusa: a lib confere o
  formato antes.

## 21. Parametrização do município no ADN — convênio e alíquotas (só leitura)

Antes de levar um prestador para a API, duas perguntas se respondem pelo ADN, com o certificado de
qualquer CNPJ (é consulta pública de parâmetros, só GET):

- **O município emite pelo Nacional?** `GET {adn}/parametrizacao/{IBGE}/convenio` →
  `parametrosConvenio.aderenteAmbienteNacional == 1`. Município sem convênio volta **HTTP 404** com
  `mensagem` ("Convênio para o município não encontrado").
- **Qual cTribMun o município administra para o serviço, e com que alíquota?**
  `GET {adn}/parametrizacao/{IBGE}/{00.00.00.000}/{AAAA-MM-DDT12:00:00}/aliquota` (ou
  `/historicoaliquotas`, sem competência). O código é **cTribNac (6) + cTribMun (3)** com pontos:
  `07.11.01.000`. Resposta: `aliquotas[código] = [{Incidencia, Aliq, DtIni, DtFim}]`. Código que o
  município não administra volta **HTTP 404** ("Alíquotas não encontradas") — é o que antecede o
  **E0312** na emissão.

Na lib: `Emissor.consultar_convenio()` / `Emissor.consultar_aliquota(codigo, competencia)` (ou
`SefinClient.parametros_convenio` / `.aliquotas`). O 404 **do ADN** (corpo JSON com a chave
esperada ou a `mensagem` dele) vira `None` / lista vazia; um 404 sem esse corpo, um corpo que não é
JSON e qualquer outro status levantam `RuntimeError` — "não deu para saber" nunca vira "não existe".
A entrada é conferida antes do GET (`ValueError`): município com 7 dígitos, código `00.00.00.000`,
competência `AAAA-MM-DD` — um código sem pontos virava "alíquotas não encontradas". A `mensagem` do
ADN fica em `SefinClient.ultima_mensagem_adn`.

## 22. ★ Tomador no exterior, comércio exterior e exportação de serviço

Regras do **Anexo I v1.01 (09/02/2026)**, aba "RN DPS_NFS-e", e a DPS que o Emissor Web monta e o
SEFIN autorizou para dois prestadores do Simples: uma **exportação** (tomador com NIF, modo 4,
`tribISSQN=3`) e um tomador **sem NIF** com o ISS tributável (modo 1). A sequência de elementos que
a lib monta é a dessas duas notas.

**O tomador (`toma`)** — no lugar do CPF/CNPJ (choice do `TCInfoPessoa`):
- `NIF`: o número fiscal do país dele, 1–40 posições, sem normalizar (cada país tem o seu).
- ou `cNaoNIF`: **1** dispensado do NIF · **2** não exigência. O **0** ("não informado na nota de
  origem") é só do compartilhamento município → ADN: na SEFIN é **E0226**.
- `xNome` obrigatório (**E0233**). `IM` não vai (é inscrição municipal brasileira).
- `end/endExt` obrigatório com NIF (**E0242**; na NT 009, também com o `cNaoNIF`):
  `endExt(cPais ISO2 ≠ BR — E0246, cEndPost ≤ 11, xCidade ≤ 60, xEstProvReg ≤ 60) → xLgr → nro →
  xCpl? → xBairro`. O `xBairro` é obrigatório no esquema mesmo fora do Brasil (o ISSNET repete o
  logradouro). A lib **recusa** antes o endereço incompleto, em vez de omitir.

**O grupo `serv/comExt`** — depois do `cServ`, antes de `obra`/`atvEvento`/`infoCompl`.
**Obrigatório** com tomador no exterior ou `tribISSQN=3` (**E0330**), e o `cNBS` também (**E0318**):
`mdPrestacao` (1 transfronteiriço · 2 consumo no Brasil · 3 movimento temporário de PF · 4 consumo
no exterior; 0 é **E0333**) → `vincPrest` (0 sem vínculo) → `tpMoeda` (BACEN, 3 díg: 220 dólar dos
EUA, 978 euro) → `vServMoeda` → `mecAFComexP` (01 nenhum; 00 é **E0341**) → `mecAFComexT` (01; 00 é
**E0343**) → `movTempBens` (1 não; 0 é **E0345**; 1 proíbe `nDI`/`nRE` — **E0354**; 2 exige `nDI` —
**E0352**; 3 exige `nRE` — **E0356**) → `nDI?` → `nRE?` → `mdic` (0 não enviar). O Emissor Web usa
vínculo 0, mecanismos 01, bens 1 e MDIC 0 — são os padrões da lib.
**No Release 2 da NT 009 (pacote de 24/11/2026, leiaute `20261124`) o `comExt` é outro** (NT 009
item 2.12, conferido no XSD):

```
comExt
  mdPrestacao   1    1–4 como antes e 5 = consumo CONCOMITANTE no Brasil e no exterior (o vServ
                     leva só a parcela exportada; a parcela consumida no país sai em NFS-e regular)
  vincPrest     1
  tpMoeda       1    código BACEN vigente na competência
  nFatura       0-1  nº da fatura/documento da transação, 1–20 dígitos (Decreto 12.955/2026,
                     art. 74 § 1º — só quando exigido; aguarda ato conjunto RFB/CGIBS)
  vFatura       0-1  valor total da fatura, na moeda do tpMoeda
  mecAFComexP   1
  mecAFComexT   1
  movTempBens   1    1 não · 2 DUIMP · 3 DU-E
  nDUIMP        0-1  15 posições (no lugar do nDI)
  nDUE          0-1  14 posições (no lugar do nRE)
  mdic          1
  nContCambio   0-1  nº do contrato de câmbio/comprovante do pagamento, 1–20 dígitos
```

O **`vServMoeda` não existe mais** no esquema, e o Anexo I da produção restrita de 24/11 confirma
(as RN E0352/E0356 passam a falar do `nDUIMP`/`nDUE`). A planilha do Anexo VI que acompanha a NT 009
v1.02 o lista de novo, opcional, depois do `vFatura`: conferir no pacote da v1.02 (07/12). Na lib, no
leiaute do Release 2: o `valor_moeda` deixa de ser obrigatório e, se vier, fica fora da DPS com um
aviso no log; entram `numero_fatura`, `valor_fatura`, `numero_duimp`, `numero_due` e
`numero_contrato_cambio` e o modo 5. Nos leiautes de antes esses campos (e o modo 5) são
**recusados** pelo `validar_comercio_exterior` em vez de sumirem calados, e no Release 2 o
`numero_di`/`numero_re` também. Com `mov_temp_bens=1` (o caso do serviço) e sem os opcionais, a
única diferença é o `vServMoeda` que sai.

**A exportação (`tribMun`)** — `tribISSQN=3` e, logo depois, `cPaisResult` (ISO2), o país onde o
resultado se verifica. Com a prestação no Brasil e a incidência no estabelecimento do prestador, o
`cPaisResult` é **obrigatório** (**E0590**) e fora desses cenários é **proibido** (**E0591**). O
tomador do Brasil **também** pode exportar (cenários 2 e 30 da aba EXPORTACAO_EMISSÃO_NFS-e): aí o
país vem declarado. Com a prestação no Brasil e a incidência no LOCAL da prestação, o `tribISSQN=3` é
**E0529**; com a prestação no exterior, o `tribISSQN=1` é **E0530** (o `cPaisPrestacao` a lib não
monta). Exportação não tem ISS retido.

**Na lib:** o tomador leva `nif` ou `motivo_sem_nif` e o `endereco` com `pais`, `codigo_postal`,
`cidade`, `estado`, logradouro, numero, complemento, bairro. A nota leva
`comercio_exterior={"modo_prestacao", "moeda", "valor_moeda", "exportacao": True,
"pais_resultado"?}` em `Emissor.emitir`/`montar_dps` (o país do resultado cai no do endereço do
tomador quando não vem). `tributos.tribISSQN=3` na config dá a mesma DPS que `exportacao=True`.
Leitura única em `exterior.py`; a nota achada na SEFIN se compara pelo NIF (`"NIF:<nif>"`), nunca
contra um CPF/CNPJ de mesmos dígitos. Testes: `tests/test_exterior.py` (os três XSDs).


---

## 23. ★ Operação com bem imóvel e LOCAÇÃO no IBS/CBS (`IBSCBS/imovel`)

Fontes: XSD da produção restrita 20/10/2026 (`TCRTCInfoImovel`) e Anexo I da produção restrita
(`ANEXO_I-SEFIN_ADN-DPS_NFSe-SNNFSe-PRODREST-v1.01-20261020`, abas LEIAUTE e RN). Conferido em
24/11/2026. No pacote de 24/11/2026 (Release 2) o `TCRTCInfoImovel` não mudou — conferido em
05/12/2026; o que muda é a vizinhança, abaixo.

**A classificação da locação** (tabela de vínculos da calculadora da RFB):

| | Residencial | Não residencial |
|---|---|---|
| `cTribNac` | 99.03.01 | 99.03.01 |
| `cNBS` | 1.1002.10.00 | 1.1002.20.00 |
| `cIndOp` | 020201 | 020201 |
| `CST` / `cClassTrib` | 200 / 200027 (alíquota reduzida em 70%) | 200 / 200027 |

A redução de 70% vem do `cClassTrib`: a DPS não leva percentual nenhum, o SEFIN calcula. Locação de
imóvel não é serviço da LC 116: sem ISS (`tribISSQN=4`, não incidência).

**O grupo** fica no `IBSCBS`, depois do `indDest` e antes dos `valores` — no Release 2, em que o
`indDest` sobe para o `infDPS` (§19), logo depois do `cIndOp` (e de `tpOper`/`gRefNFSe`/
`tpEnteGov`, que a lib não monta), e antes de `bensMoveis`/`condominios`/`valores`:

```
imovel
  cMun                       município do imóvel (todas as unidades nele)
  gLocacao?                  OBRIGATÓRIO no 99.03 (E0937), proibido fora dele (E0936)
    pCopropriedade           % (100 = um locador só; 0 < p ≤ 100, E0940)
    vTotOper                 valor TOTAL da operação (vServ = p × vTotOper, E0433)
    vDescIncondTot? vDescCondTot?   (não cobertos pela lib)
    dVencOrig?               vencimento original (informativo)
  gUnidImob*  (até 99)       obrigatório com cIndOp 020101/020201/020301 (E0938)
    inscImobFisc?            inscrição do IPTU (até 30)
    cCIB | end               ★ ESCOLHA do XSD: o CIB (8 = 7 + DV, E0933) OU o endereço
                             (CEP, xLgr, nro, xCpl?, xBairro?)
    gAjusteBCLocImoveis* (até 1000) — o que sai da base do IBS/CBS (só 99.03, E0939)
      tpAjusteBCLocImoveis   01 IPTU/tributos · 02 emolumento · 03 condomínio (os três só com a
                             NBS da locação) · 04 REDUTOR SOCIAL (só residencial, E0944) · 99 outros
      xTpAjusteBCLocImoveis? só no 99 (E0949) e nunca nos outros (E0954)
      vAjusteBCLocImoveis    ≤ vTotOper (E0966); valor INTEIRO, sem a parte do coproprietário
```

O SEFIN soma os ajustes × `pCopropriedade` em `vCalcAjusteBCLocImoveis` (≤ vServ, E1547) e a base é
`vBC = vServ − descIncond − vCalcAjusteBCLocImoveis − vISSQN` (de 2027 a 2032; em 2026 tira também
PIS e COFINS).

**O CIB não é obrigatório**: a unidade se identifica pelo endereço quando a prefeitura ainda não
mandou o cadastro ao Sinter (as que não são capital têm até 31/12/2026). O redutor social vale do
mesmo jeito.

**Regras do grupo para qualquer serviço** (RN 603/604): com `cIndOp` de operação com imóvel
(020101, 020201, 020202, 020301, 020401) o grupo é obrigatório (E0932); sem eles, proibido (E0928).
Os subitens de obra (07.02.01, 07.02.02, 07.04.01, 07.05.01, 07.05.02, 07.06.01, 07.06.02,
07.07.01, 07.08.01, 07.17.01, 07.19.01) ficam fora: a obra se identifica em `serv/obra`.

**Leiaute de produção (09/02/2026):** o `imovel` é só `inscImobFisc? → cCIB | end` de UM imóvel
(com o bairro obrigatório no endereço). Locação e ajustes não existem nele: a lib monta a unidade e
manda ao log o que ficou de fora (2026 não se recolhe). As regras E0932/E0937/E0938 só são
conferidas nos leiautes da NT 009. Os endpoints v1.01 da produção seguem nesse leiaute depois de
07/12/2026 (§19): a locação completa, na produção, depende dos endpoints novos da v1.02.

**Na lib:** `Emissor.emitir(..., imovel={...})` / `montar_dps(imovel=...)`, com
`{"codigo_municipio", "locacao": {"copropriedade", "valor_total", "vencimento_original"},
"unidades": [{"inscricao", "cib" | "endereco", "ajustes": [{"tipo", "valor", "descricao"?}]}]}`.
Sem `valor_total`, vale o da nota (um locador só). A lib **não calcula o redutor** (R$ 600 por
unidade, corrigidos pelo IPCA por ato conjunto RFB/CGIBS): o valor vem de quem chama. Leitura e
regras em `imovel.py`; testes em `tests/test_imovel.py` (os XSDs oficiais).

**Validado ao vivo em homologação (24/11/2026)**, ME/EPP de São Paulo: aluguel residencial de
R$ 1.500,00 (99.03.01, NBS 1.1002.10.00, cIndOp 020201, CST 200, cClassTrib 200027), uma unidade
pelo ENDEREÇO (sem CIB) com redutor social de R$ 600,00 (04) e IPTU de R$ 100,00 (01). Autorizada;
o SEFIN devolveu `vCalcAjusteBCLocImoveis = 700.00`, `vBC = 800.00` e `pRedAliq* = 70.00`.
Cancelada em seguida.

> ☠️ **Município que não aderiu ao emissor nacional (E0039).** A RN 171 da produção restrita exige
> que o município do emitente use os emissores públicos nacionais (`aderenteEmissorNacional = 1`
> em `consultar_convenio`), com exceção só do MEI e do ME/EPP do Simples (competência a partir de
> 01/11/2026). Medido em 24/11/2026: uma PJ do **Lucro Presumido** de município com
> `aderenteEmissorNacional = 0` toma **E0039** na locação. E a RN 336 (E0309) proíbe o município
> de compartilhar nota 99.03 do sistema próprio. Fontes secundárias citam a NT 007 dizendo que o
> item 99 sai pela Sefin Nacional "mesmo sem adesão do município", mas a homologação ainda não
> aplica essa exceção. Conferir o convênio ANTES de prometer a nota.
