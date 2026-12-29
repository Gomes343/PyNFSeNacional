# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/);
versionamento [SemVer](https://semver.org/lang/pt-BR/).

## [Não publicado]

## [1.13.3] - 2026-12-29

### Corrigido
- **Grupo IBS/CBS com CST de não tributação (E0859).** Com o `CST 410` (imunidade e não incidência,
  ex.: exportação de serviço), o SEFIN recusa na NT 009 a DPS que informa o `cIndOp` (medido em
  homologação, 28/12/2026), e a lib o exigia sempre. Agora, com esse CST, o `cIndOp` fica de fora
  nos leiautes da NT 009 (onde é `minOccurs=0`) e o `validar()` recusa a config que o informa. No
  leiaute de produção (`20260209`), que o exige no XSD, nada muda: a DPS segue com ele. Com os demais
  CST nada muda. Regra em `docs/conhecimento-fiscal.md` §4 e §8.
- **`validar(leiaute=)`:** o `Emissor` passa a validar o `cIndOp` pelo leiaute que a DPS vai usar
  (ambiente passado por fora, virada já gravada), e não só pelo da config.

## [1.13.2] - 2026-12-23

### Corrigido
- **DANFSe do Simples (ME/EPP): a linha dos totais aproximados de tributos.** A nota declara um
  percentual só (`pTotTribSN`), que a `BrazilFiscalReport` não lê (até a 1.5.1): o PDF saía com
  *"Federais: - ; Estaduais: - ; Municipais: -"*. Agora sai como a NT 008 manda (v1.03.01, nota 12 do
  item 2.4.5): *"Totais Aproximados dos Tributos cfe. Lei nº 12.741/2012: Alíquota no Simples
  Nacional: 13,50%"*. MEI e não optante não mudam.

### Adicionado
- **`danfse.classe_danfse()`:** a `Danfse` da `BrazilFiscalReport` com essa linha, para quem passa a
  própria `DanfseConfig` (canhoto, tarja de cancelada).

### Documentação
- **Cancelamento entre versões, medido em produção (§19):** o `/v2` cancela a nota emitida na 1.01; o
  endpoint antigo não cancela a da 1.02 (E1235).

## [1.13.1] - 2026-12-23

### Corrigido
- **`mesma_nota(..., competencia=)` com `date`:** a comparação era só com texto, e um `date` (que
  `emitir()` aceita) dava `False` ("outra nota") para a própria nota. Quem a chama direto, com
  `numero=` explícito, podia concluir que a nota não saiu e emitir de novo. Agora aceita os formatos
  de `emitir()`; malformada, levanta `ValueError`. O `emitir()` já convertia e não era afetado.

### Documentação
- README: a competência na idempotência, e quando informá-la.

## [1.13.0] - 2026-12-23

Volta a assinar em instalação nova (o `signxml` 5.5.1 quebrou quem instalou a partir de 19/12/2026)
e aceita a competência da nota. Obrigado a @fabceolin pelos três PRs (#3, #4 e #5).

### Adicionado
- **Competência da nota:** `Emissor.emitir(..., competencia=)` (`date` ou `"AAAA-MM-DD"`) e
  `nfse-nacional emitir --competencia`. Sem o parâmetro, segue a data de hoje, como antes. Data
  futura ou malformada é recusada antes de assinar; `datetime` com fuso vale pelo dia de Brasília.
- **`mesma_nota(..., competencia=)`:** informada em `emitir()`, a competência entra na comparação da
  idempotência. Com a resposta da nota de novembro perdida, a de dezembro (mesmo valor e tomador)
  voltava como `ja_emitida` com a chave da outra. Sem ela, a comparação segue em valor + tomador.

### Corrigido
- **Instalação nova não assinava:** o `signxml` 5.5.1 (19/12/2026) passou a recusar SHA-1 na
  assinatura (*"SHA1-based algorithms are not supported for signing"*), e a DPS sai em `rsa-sha1`.
  A dependência ganhou teto: `signxml>=4,<5.5.1`.

### Documentação
- **Cronograma do IBS/CBS na redação do Ato Conjunto RFB/CGIBS nº 7/2026** (§8): 1.03, 1.05, 1.09,
  16.01 e plataformas digitais passam a 01/03/2027, também no Simples; condomínio, locação e
  serviços fora da LC 116, a 01/01/2027.

## [1.12.0] - 2026-12-09

A **v1.02 chega à produção**. Em 08/12/2026 (~20h) as Releases 1, 2 e 3 da NT 009 entraram em
produção em endpoints NOVOS (`https://sefin.nfse.gov.br/v2`), que só aceitam a v1.02; os de sempre
seguem na v1.01 sem data de descontinuação. O padrão da produção **não muda** (v1.01, byte a byte):
a config passa à v1.02 com `"leiaute": "20261208"`. Provado em produção em 09/12/2026: emissão
autorizada pelo `/v2` (chave no formato novo) e cancelamento direto registrado pelo mesmo endpoint.

### Adicionado
- **`sefin.ENDPOINTS_V102` e `resolver_endpoint(..., versao=)`; `SefinClient(..., versao=)`:** a
  versão do leiaute escolhe o endpoint (produção 1.02 → `/v2`; homologação no de sempre; o endpoint
  próprio do município ganha de tudo).
- **`Emissor.cancelar(..., versao=)`:** o pedido de evento e o endpoint seguem a versão do leiaute
  da config; o parâmetro leva o pedido de uma nota da outra versão ao endpoint dela.
- **`config.normalizar_leiaute`, `LEIAUTE_V102`, `LEIAUTES_ALIAS`.**
- **`imovel.max_ajustes(leiaute)`:** o esquema oficial da v1.02 baixou o `gAjusteBCLocImoveis` de
  1000 para **10** por unidade; `validar_imovel(..., max_ajustes=)` o aplica antes de assinar.

### Alterado
- **O leiaute `nt009-r3` ganhou a data do pacote oficial: `20261208`** (`LEIAUTE_NT009_R3` é o
  mesmo objeto). O nome velho segue aceito na config e no arquivo da virada.
- **`tests/xsd/20261208/`** = o pacote oficial `esquemas-xsd-v1.02-20261208` (sha256 pinado), no
  lugar do `nt009-r3/` não oficial.
- `Emissor` pergunta a idempotência (`/dps/{id}`) e envia no endpoint da versão do leiaute; a
  consulta da nota idem.


## [1.11.0] - 2026-12-07

A **homologação passou à versão 1.02** no mesmo endpoint de sempre. Em 07/12/2026 a produção
restrita começou a recusar **toda** DPS e **todo** pedido de evento com `versao="1.01"` (E1235: *"The
'versao' attribute is invalid … datatype 'TVerNFSe' - The Pattern constraint failed"*) e a aceitar a
mesma DPS do Release 2 com `versao="1.02"`. A DPS de **produção** não muda um byte (hashes pinados e
golden intactos): os endpoints v1.01 seguem no pacote de 09/02/2026.

O pacote oficial de esquemas da v1.02 e as URLs dos endpoints novos de produção **não estavam
publicados** no portal em 07/12/2026; a produção na v1.02 fica para quando saírem.

### Adicionado
- **Leiaute `nt009-r3` (`config.LEIAUTE_NT009_R3`), padrão da homologação (§19):** a DPS do
  Release 2 (`20261124`) com `versao="1.02"`. `config.versao_do_leiaute`/`versao_do_ambiente` e as
  constantes `VERSAO_101`/`VERSAO_102`/`LEIAUTES_102`. O `nt009-sn` também passa a sair em `1.02`.
- **`eventos.montar_cancelamento(..., versao=)`:** o `pedRegEvento` leva a versão do ambiente
  (homologação `1.02`, produção `1.01`); o parâmetro força uma das duas. Só a raiz muda: o
  `infPedReg` assinado é o mesmo.
- **Esquema de teste `tests/xsd/nt009-r3/` (NÃO oficial):** o pacote `20261124` com o padrão do
  `TVerNFSe` em `1\.02`, marcado no arquivo; um teste prova que, desfeita essa linha, é o pacote
  oficial byte a byte.

### Alterado
- **A virada de leiaute reconhece a recusa do `versao` (§19).** `leiaute_recusado` aceita o E1235
  que cita o `TVerNFSe`/atributo `versao`; `outro_leiaute` vai de um leiaute 1.01 ao `nt009-r3` e de
  um 1.02 ao de produção. Da produção, a virada vai ao `nt009-r3`. Continua uma virada só.

### Corrigido
- **O id da DPS na URL de `/dps/{id}` vai sem o prefixo `DPS`.** A homologação passou a recusar o
  prefixo (HTTP 400, E2400 "o ID da DPS deve conter 42 números") e a emissão parava no `HEAD` de
  idempotência. A produção aceita as duas formas; os 42 números servem nos dois ambientes.

### Validado
- Em homologação, 07/12/2026: emissão e cancelamento (evento `1.02`) de dois ME/EPP, um de João
  Pessoa/PB e um de São Paulo/SP. A NFS-e volta com `versao="1.02"` e a **chave nova** da §2.17
  (série da DPS + 4 alfanuméricos), que `chave.py` já lia.

## [1.10.0] - 2026-12-05

O **Release 2 da NT 009** vira o leiaute da homologação. A produção restrita aplica desde 24/11/2026
o pacote `esquemas-xsd-producao-restrita-20261124.zip`, e contra ele toda DPS da lib era E1235. A DPS
de **produção** não muda um byte (hashes pinados e golden intactos).

**O cronograma real** (portal da NFS-e, 04/12/2026): os Releases 1, 2 e 3 da NT 009 entram em
produção em **07/12/2026** — não em 01/12, como anunciado em 29/10 e repetido na 1.9.0 —, e em
**endpoints novos** da Sefin Nacional e do ADN, com os leiautes da **versão 1.02** (as URLs saem no
portal em 07/12). Os endpoints de hoje (v1.01) seguem no pacote de 09/02/2026 durante a transição.
Os campos do Simples (NT 009 §2.4) só no **Release 4, em 24/12/2026**.

### Alterado
- **Homologação no leiaute `20261124` (Release 2) (§19).** `config.LEIAUTE_NT009_R2` é o padrão da
  homologação; o `20261020` (Release 1) segue aceito por config e pela virada, mas nenhum ambiente o
  aplica mais. No Release 2 o **`indDest` sai do grupo `IBSCBS` e é obrigatório no `infDPS`**, logo
  depois do `toma`, em **toda** DPS (com ou sem tomador, com ou sem o grupo IBS/CBS). Novos:
  `LEIAUTES_R2` e `LEIAUTES_OFICIAIS`.
- **`comExt` do Release 2 (§22).** Sem o `vServMoeda` (o `valor_moeda` deixa de ser obrigatório e,
  se vier, fica fora com aviso no log); opcionais novos `numero_fatura`/`valor_fatura`
  (`nFatura`/`vFatura`), `numero_contrato_cambio` (`nContCambio`) e a DUIMP/DU-E
  (`numero_duimp`/`numero_due`) no lugar da DI/RE; o modo de prestação **5** (consumo concomitante).
  `validar_comercio_exterior(..., r2=)` confere pelo leiaute e **recusa** o campo que não existe no
  leiaute da DPS, em vez de deixá-lo sumir calado. Na produção, nada muda.
- **A virada de leiaute reconhece o `indDest` (§19).** `leiaute_recusado` aceita o E1235 que cita o
  `indDest` (Release 1 × Release 2); `outro_leiaute(leiaute, msg)` lê a recusa: da produção vai ao
  `20261124`; da NT 009 com o `finNFSe`, volta à produção; com só o `indDest`, vai ao outro release
  (quem gravou o `20261020` numa virada antiga passa ao `20261124`). Continua uma virada só.
- **Leiaute `nt009-sn` refeito sobre o `20261124`** (`tests/xsd/nt009-sn/` = o pacote oficial de
  24/11 + `regApIBSCBSSN`/`cAtvSN` nas posições do Anexo VI v1.04.02). Segue **não oficial** até o
  pacote do Release 4; um teste prova que, tirados os blocos marcados, a pasta é o pacote oficial.

### Documentado
- `chave.py`: a chave da NT 009 v1.02 (§2.17) troca o código aleatório de 9 dígitos por série da DPS
  (5) + código alfanumérico (4); as 36 primeiras posições não mudam, e a lib já lê a chave como
  `[0-9A-Z]{50}` (teste novo).
- `docs/conhecimento-fiscal.md` §8, §19, §22 e §23 com os três pacotes e o cronograma real;
  `tests/xsd/README.md` com a origem e o sha256 do pacote de 24/11.

## [1.9.1] - 2026-11-29

### Corrigido
- **E0008 em rajada com o relógio do SEFIN atrasado.** Em 29/11/2026 o relógio dos servidores do
  SEFIN Nacional ficou 7 a 8,5 s atrás do horário oficial, e a margem de 5 s do `dhEmi` deixou de
  bastar: a DPS chegava "no futuro" deles e era recusada com E0008, inclusive na retentativa (com o
  atraso fixo, o `dhEmi` novo nasce tão adiante quanto o anterior). `relogio.MARGEM_E0008_S` passa
  de 5 para **60 s**. Fiscalmente irrelevante: a competência é mensal e a trava de meia-noite do
  `recuar` continua impedindo o recuo de trocar o dia. O `dhEvento` do cancelamento usa o mesmo
  recuo (o evento também é recusado "no futuro"); cancelar menos de 1 minuto depois da emissão
  passa a levar um `dhEvento` anterior ao da nota — se o SEFIN um dia recusar por isso, basta
  esperar o minuto ou passar `dh_evento`.

## [1.9.0] - 2026-11-25

Preparação para **dezembro de 2026**, continuação da NT 009. O portal anunciou os releases 1 a 3 da
NT 009 em produção para **01/12/2026**: a partir desse dia o SEFIN pode trocar de pacote de esquemas
sem aviso na hora. Esta versão deixa a emissão pronta para essa virada (ela troca de leiaute sozinha,
sem duplicar nota) e traz os grupos da NT 009 que faltavam: a **locação de imóvel** no IBS/CBS, com o
redutor social e os ajustes da base, e o **tomador no exterior** com a exportação de serviço. Sem os
dados novos, a DPS sai idêntica à da 1.8.0, byte a byte.

### Adicionado
- **Virada automática de leiaute (§19).** Quando o SEFIN recusa a DPS com **E1235 citando o
  `finNFSe`** (o sinal de que o ambiente aplica o outro pacote de esquemas), `Emissor.emitir` manda
  a **mesma DPS** (mesmo nDPS, mesmo Id) no outro leiaute, **uma vez só**. Recusa de esquema não cria
  nota, então o reenvio não duplica nada; falha de rede **nunca** vira, porque ali a nota pode ter
  nascido. O leiaute que passou fica gravado em `out_dir/leiaute_<ambiente>.txt` e vale para as
  notas seguintes; leiaute forçado na config nunca vira. `config.leiaute_recusado` e
  `config.outro_leiaute` públicos.
- **Locação de imóvel no IBS/CBS (§23).** `Emissor.emitir(..., imovel={...})` e
  `montar_dps(imovel=...)` montam o grupo `IBSCBS/imovel` da NT 009: município do imóvel, `gLocacao`
  (copropriedade, valor total da operação, vencimento original), até 99 unidades identificadas pelo
  **CIB ou pelo endereço** (o CIB não é obrigatório) e, em cada uma, os ajustes da base
  (`gAjusteBCLocImoveis`): **01** IPTU, **02** emolumentos, **03** condomínio, **04 redutor social**
  (só na locação residencial) e **99** outros com descrição. Validação local pelas regras do Anexo I
  (E0433, E0902, E0928, E0929, E0932, E0933, E0936–E0940, E0944, E0949, E0954, E0966, E1547).
  Autorizada em homologação: aluguel de R$ 1.500,00 com redutor de R$ 600,00 e IPTU de R$ 100,00
  → `vBC = 800,00` e redução de 70% (`cClassTrib 200027`). No leiaute de produção sai a unidade só
  (o que ele não comporta vai ao log). A lib não calcula o redutor: o valor vem de quem chama.
  Módulo novo `imovel`.
- **Tomador no exterior e exportação de serviço (§22).** O tomador se identifica por `nif` ou
  `motivo_sem_nif` (1 dispensado, 2 não exigido) com o endereço no exterior (`endExt`); a nota leva
  `comercio_exterior` (grupo `serv/comExt`: modo de prestação, moeda BACEN e valor nela, com os
  padrões do Emissor Web) e, com `exportacao=True` ou `tributos.tribISSQN=3`, o ISS sai como
  exportação com o `cPaisResult`. Validação pelas regras do Anexo I v1.01 (E0226, E0233, E0242,
  E0318, E0330, E0333, E0341, E0343, E0345, E0352, E0354, E0356, E0590). `Emissor.emitir` e
  `montar_dps` ganham o parâmetro `comercio_exterior`; módulo novo `exterior`.

### Mudado
- `mesma_nota` compara o tomador do exterior pelo NIF. Até aqui o tomador só com NIF saía sem
  `<toma>`, e uma nota sem tomador contava como a dele.

### Limitações conhecidas
- Município que não aderiu ao emissor nacional (`aderenteEmissorNacional = 0`): a homologação
  recusa a PJ do Regime Regular com **E0039** (RN 171), inclusive na locação. Não é a lib: a
  exceção do item 99 anunciada na NT 007 ainda não é aplicada pelo ambiente (§23).
- Descontos da locação (`vDescIncondTot`/`vDescCondTot`) ainda não cobertos.

## [1.8.0] - 2026-11-17

O Simples Nacional no IBS/CBS, para 01/01/2027. A NFS-e do optante do Simples passa a exigir o
grupo IBS/CBS nessa data (Atos Conjuntos RFB/CGIBS nº 4 e nº 7/2026), e a NT 009 criou para ele
dois campos que nenhum pacote oficial de esquemas publicou até aqui. A lib já os monta e confere
pelas regras do Anexo VI; eles ficam atrás de um leiaute que só entra quando a config o pede, então
nenhuma DPS de hoje muda.

### Adicionado
- **O Simples no IBS/CBS (NT 009 §2.4).** `prestador.regime.regApIBSCBSSN` (1, 2 ou 3) e
  `servico.cAtvSN` (07–14, 90), com as regras de negócio do Anexo VI v1.04.01: obrigatórios para o
  ME/EPP (RN 313 e 449), só do ME/EPP, e a atividade amarrada ao item nos dois sentidos (16.01 ↔ 10,
  99.04.01 ↔ 11, 7.02/7.05 ↔ 12 ou 13 — RN 451–453). Entram na DPS no leiaute novo
  **`nt009-sn`** (`LEIAUTE_NT009_SN`), que nenhum ambiente aplica sozinho: o esquema oficial com os
  dois campos ainda não saiu, então ele só vale quando a config o força. Nos leiautes de hoje a
  config pode trazê-los e a DPS sai igual, byte a byte. `validar_simples_ibscbs`, `atividade_sn`,
  `REG_AP_IBSCBS_SN`, `ATIVIDADES_SN_NFSE` e `LEIAUTES_NT009` públicos.
- Dica no E1235 que cita `regApIBSCBSSN`/`cAtvSN` com o leiaute `nt009-sn`: o ambiente ainda não o
  aplica, configure `20261020`.

## [1.7.0] - 2026-11-06

Revisão de robustez: o que é ambíguo ou demorado deixa de parecer falha (ou sucesso), e o
pacote passa a instalar uma pilha que assina em qualquer piso declarado.

### Corrigido
- **Cancelamento ambíguo lido como recusa.** Timeout depois do POST, conexão caída no meio, 5xx
  sem corpo e 2xx sem o evento viravam o mesmo "falhou" de uma recusa real (ou subiam como
  exceção) — e a nota que a SEFIN JÁ tinha cancelado seguia "válida" para quem chamou.
  `RespostaEvento.desfecho` (e `ResultadoEvento.desfecho`) diz agora `registrado`, `recusado`,
  `nao_enviado` ou `ambiguo` (+ a propriedade `ambiguo`); o `registrar_evento` não levanta mais por
  falha de rede. Sem retentativa automática.
- **E0840 no cancelamento direto** ("o evento de Cancelamento já está vinculado à NFS-e") é
  **conferido nos eventos da nota** antes de qualquer conclusão. ☠️ Medido em homologação: a SEFIN
  devolve o mesmo E0840 ao e101101 de uma nota que só tem o **pedido de análise** (e101103), que
  segue válida. Novos `SefinClient.evento_registrado(chave, tipo, seq=1)`,
  `SefinClient.situacao_cancelamento(chave)` (`cancelada` · `em_analise` · `indeferida` ·
  `sem_cancelamento`) e `sefin.conferir_e0840(cliente, chave)`. No `Emissor.cancelar`: com um
  evento que cancela (101101, 105102, 105104, 305101), `ok=True`, `cancelada=True`,
  `ja_estava_cancelada=True`, `desfecho="registrado"`; com o pedido de análise (ou a análise
  indeferida), `ok=False` e `desfecho="recusado"`; sem evento achado ou com a consulta falhando,
  `desfecho="ambiguo"` — em produção a consulta de evento atrasa (~1–2 min).
  `ResultadoEvento.situacao` diz o que a consulta achou. `RespostaEvento.ja_vinculado` expõe o
  E0840 a quem usa o `SefinClient` direto.
- **O cancelamento tem teto de relógio:** `Emissor.cancelar(..., prazo_s=90)`; estourado, é
  ambíguo. Sem ele, uma resposta que goteja prendia a chamada, porque o `timeout` vale entre bytes.
- **Justificativa até 255 caracteres**, o `TSMotivo` do XSD de eventos (a lib parava em 200).
- **CNPJ do autor começando com "NFS"** virava `CPFAutor`: o autor era limpo como a chave de acesso,
  que tira o prefixo `NFS`. Agora `eventos.limpar_autor`.
- **Chave de outro emitente:** `validar_cancelamento(..., autor=)` e `montar_cancelamento` recusam,
  antes de assinar, a chave cujo emitente não é o autor (`conferir_emitente=False` para procuração).
- **A senha do .pfx ia para a linha de comando do `openssl`** no fallback de cifra legada (legível em
  `/proc/<pid>/cmdline`), e a chave privada passava em claro por um arquivo temporário. Agora a
  senha vai pela entrada padrão e o PEM volta pela saída padrão.
- **O .pfx legado só abria no objeto `Certificado`:** a assinatura e o mTLS reliam o arquivo
  original e davam "senha inválida". `Certificado.pkcs12_bytes()` devolve o material que o objeto
  leu (o reembalado, no legado); `assinar_dps`/`assinar_xml` e `SefinClient` aceitam `pkcs12_data=`
  (alternativa a `cert_pfx_path`), e o `Emissor` usa os bytes.
- **CN sem ":"**: o CNPJ é procurado no CN (com DV válido) e, sem ele, na SAN ICP-Brasil
  (`2.16.76.1.3.3`; o CPF em `2.16.76.1.3.1`).
- **Caixa DF-e:** o XML embutido que não é UTF-8 era descartado calado e o NSU passava por cima.
  Agora `DocumentoDfe.xml_bytes` guarda os bytes, o texto sai pela codificação declarada, e
  `RespostaDfe.ilegiveis` lista os NSUs que não deu para ler (`DocumentoDfe.erro_xml`).
- **Consultas de parametrização:** um 404 sem a resposta do ADN, um corpo não-JSON (inclusive no
  200) e um 200 sem `parametrosConvenio`/`aliquotas` levantam `RuntimeError` (antes, "não existe").
  A entrada é conferida antes do GET (`ValueError`: município sem 7 dígitos, código fora de
  `00.00.00.000`, competência fora de `AAAA-MM-DD`). A `mensagem` do ADN fica em
  `SefinClient.ultima_mensagem_adn`.
- **Grupo Atividade/Evento:** o `validar()` acusa o **E0392** (o grupo fora do item 12, exceto o
  99.01.01), `id` com mais de 30 posições e data que não seja `AAAA-MM-DD` estrito (o
  `date.fromisoformat` do Python 3.11+ aceitava `20261104`, que o XSD recusa); o montador corta
  logradouro, número, complemento e bairro no tamanho do XSD e grava a data aparada.
- **Prestador de município com endpoint próprio** falava também com o **ADN** sem conferir o
  certificado do servidor. A conferência desligada vale só para o endpoint do município
  (`SefinClient.verificar_adn`).
- **`warnings.catch_warnings` em cada requisição** não era seguro entre threads (salva e restaura a
  lista GLOBAL de filtros): um "ignore" de uma thread ficava valendo para o processo. A requisição
  não mexe mais nos filtros; o aviso do .pfx BER é filtrado uma vez, no import, só por mensagem.
- **`import pynfsenacional` quebrava no Windows** sem o pacote `tzdata` (o `zoneinfo` de lá não tem
  a base do sistema). Agora `tzdata` é dependência no Windows e, sem a base, o relógio cai no UTC-3
  fixo (o mesmo fuso desde 2019).
- **`__version__` de uma instalação editável antiga** dizia a versão do metadado gravado (ex. 1.0.0)
  rodando o código novo: a versão é agora uma constante do código, lida pelo pyproject.

### Adicionado
- `dfe.sincronizar(..., prazo_s=…, ao_receber_pagina=…)` (e no `Emissor.sincronizar_dfe`): teto de
  relógio da sincronização inteira — estourado, devolve as páginas completas com `tem_mais=True` e
  `RespostaDfe.prazo_esgotado=True` — e gravação página a página (se o callback falhar, `parcial` e o
  `ultimo_nsu` no fim da página anterior).
- `DocumentoDfe.nome_arquivo()` (`<chave>.xml` / `<chave>_ev<NSU>.xml`: o `ChaveAcesso` do evento é
  a chave da nota, e o mesmo nome fazia o evento apagar a nota) e `DocumentoDfe.gravar(pasta)`
  (bytes, gravação atômica).
- `SefinClient(prazo_total_s=…)`, `timeout=(conectar, ler)` e `prazo_s=` por requisição
  (`registrar_evento`, `distribuicao_dfe`); `sefin.PrazoEsgotado`.
- `Certificado.documento` e `Certificado.tipo_documento` (`"CNPJ"` | `"CPF"`): o e-CPF do sócio não
  passa mais por e-CNPJ. O `cnpj` segue devolvendo o mesmo que antes (inclusive o CPF de um e-CPF).
- `chave.emitente_da_chave` / `chave.chave_do_emitente` (o CNPJ/CPF do emitente dentro da chave).
- `dfe.decodificar_xml`.

### Mudou
- ⚠️ **Comportamento que muda para quem já usa a 1.6.0** (cada um está descrito em "Corrigido"):
  - `SefinClient.registrar_evento` não levanta mais `requests.RequestException`: devolve
    `ok=False` com `desfecho` `nao_enviado` ou `ambiguo`. Quem tratava a exceção passa a ler o
    `desfecho`.
  - `eventos.montar_cancelamento` e `Emissor.cancelar` recusam por padrão (`ConfigError`, antes de
    assinar) a chave cujo emitente não é o autor. Pedido por procuração: `conferir_emitente=False`
    (nos dois).
  - `parametros_convenio`/`aliquotas` levantam `ValueError` para entrada fora do formato e
    `RuntimeError` para 404 sem a resposta do ADN ou corpo não-JSON (antes, `None`/`[]`).
- **Pisos de dependência** que de fato assinam: `signxml>=4` (declarado), `cryptography>=43`,
  `lxml>=5.2.1`, `erpbrasil.assinatura>=1.8.0`. Com os pisos antigos o resolvedor montava signxml
  3.2.2 + pyOpenSSL novo, e a suíte dava 11 falhas. O CI ganhou a célula **mínimas**
  (`.github/minimas.txt`) e o **Windows**.
- **Release:** a publicação no PyPI espera a suíte (o próprio CI), confere que a tag está no `main`
  e bate com `__version__` e com o CHANGELOG, e não usa mais `skip-existing`.
- **sdist** só com o pacote (`src/`, README, LICENSE, CHANGELOG); antes levava testes, docs e
  arquivos do repositório.
- Os testes do grupo Atividade/Evento usam dados fictícios.

### Documentação
- `docs/conhecimento-fiscal.md` §9 (fallback legado, titular), §16 (desfechos, E0840, 255,
  emitente), §17 (a 8ª posição da chave é o `ambGer`; emitente), §18 (nome do evento, bytes,
  prazo, ADN conferido), §20 (E0392, E0398, tamanhos, datas), §21 (404 do ADN, entrada conferida).

## [1.6.0] - 2026-11-05

### Adicionado
- **`pAliq` — a alíquota do ISS na DPS** (`servico.tributos.pAliq`), o que o ME/EPP com o ISS pelo
  Simples precisa quando o ISS é **retido** pelo tomador. Vai como último filho do `tribMun`; sem o
  campo, a DPS não muda um byte. O `validar()` acusa antes do envio: retido sem `pAliq` (E0621),
  abaixo de 1,8% (E0628), `pAliq` sem retenção (E0625) e acima do teto de 5% do ISS.
  Regra em `docs/conhecimento-fiscal.md` §15.

## [1.5.0] - 2026-11-05

### Adicionado
- **Parametrização do município no ADN** (só leitura): `Emissor.consultar_convenio()` diz se o
  município emite pelo ambiente nacional (`aderenteAmbienteNacional`) e
  `Emissor.consultar_aliquota(codigo, competencia)` traz as alíquotas que ele parametrizou para o
  serviço (`00.00.00.000`), ou o histórico sem competência. Também em `SefinClient`
  (`parametros_convenio`, `aliquotas`). O 404 do ADN vira `None` / lista vazia; outra falha levanta.
  Regra em `docs/conhecimento-fiscal.md` §21.

## [1.4.0] - 2026-11-05

### Adicionado
- **Grupo Atividade/Evento (`atvEvento`)**, obrigatório quando o `cTribNac` é do item 12 da lista
  (sem ele o SEFIN devolve **E0390**). Opcional por config em `servico.evento` (nome, início, fim e
  o local: `id` do evento **ou** endereço nacional). O `validar()` acusa o item 12 sem evento, datas
  inválidas, fim antes do início e endereço incompleto. Sem `evento`, a DPS não muda um byte.
  Regra em `docs/conhecimento-fiscal.md` §20.

## [1.3.2] - 2026-11-03

### Corrigido
- **`mesma_nota` lia o tomador diferente da DPS.** A DPS lê o documento em `cpf_cnpj`, `cpf` ou
  `cnpj`; a comparação lia `cpf_cnpj` ou `documento`. Com o tomador em `cnpj`/`cpf`, a nota já
  emitida (resposta perdida) parecia OUTRA: o contador pulava o número e a nota era enviada de
  novo. As duas leituras agora são uma só, `dps.documento_tomador`, e o documento do XML é
  normalizado como o da DPS. Com `documento`, que a DPS não leva, a nota sem `<toma>` deixa de
  parecer outra.

## [1.3.1] - 2026-11-01

### Corrigido
- **A recusa da distribuição DF-e lia como caixa vazia.** `sincronizar` tratava
  `StatusProcessamento: REJEICAO` como fim de leitura (`parcial=False`, `erro=None`), e o HTTP 400
  só como "HTTP 400" — o motivo se perdia. Medido em produção: consulta por procuração sem a
  procuração do serviço NFS-e volta 400 + `REJEICAO` + `E2245` ("Não há procuração da inscrição …").
  Agora a `RespostaDfe` diz `rejeitada=True`, `parcial=True`, guarda todos os `erros`
  (`{codigo, descricao, complemento}`) e `erro` traz "[E2245] …". Repetir não muda a resposta, então
  a recusa não se repete. Campos novos, nada removido.

## [1.3.0] - 2026-10-31

**A NT 009 implementada, pensada para 01/01/2027 — em fase de testes até a produção virar.** A
homologação do SEFIN aplica o leiaute novo desde 31/10/2026; a lib já emite nele, inclusive o grupo
IBS/CBS do Simples Nacional. A produção segue no leiaute atual (09/02/2026) e a DPS de produção não
mudou um byte. Quando a produção virar de pacote, a config força o novo com `"leiaute": "20261020"`.
Os campos do Simples que a NT 009 cria e o esquema publicado ainda não tem (`regApIBSCBSSN`,
`cAtvSN`) entram quando o pacote os trouxer.

### Adicionado
- **O leiaute da NT 009** (pacote de esquemas de 20/10/2026), que a homologação aplica desde
  31/10/2026 e recusava a DPS da lib com E1235. A lib monta os dois e escolhe pelo ambiente:
  homologação no `20261020`, produção no `20260209` (a DPS de produção não mudou um byte). A
  config pode forçar com `"leiaute"`, para a virada da produção. No novo: `finNFSe` no `infDPS`
  (em toda DPS), `xDescServ` depois do `cNBS`, e `CST`/`cClassTrib` direto em `IBSCBS/valores/trib`.
  Validado ao vivo em homologação (§19).
- O E1235 que cita o `finNFSe` ganha, no fim da mensagem, qual leiaute configurar — é o sinal de
  que a produção virou de pacote antes da lib. O `[E1235]` segue no começo.
- `validar()` recusa o grupo IBS/CBS sem o Item da NBS (**E0322**), medido em homologação.
- Os esquemas oficiais dos dois pacotes em `tests/xsd/`: toda DPS que a suíte monta (8 configs × 3
  tomadores × 2 leiautes) é validada contra o XSD do seu leiaute.

### Documentação
- §19 (os dois leiautes) e, na §8, o grupo IBS/CBS do **Simples** autorizado em homologação, o
  E0322 e o Anexo VIII (de onde tirar NBS, `cIndOp` e `cClassTrib` por item).

## [1.2.1] - 2026-11-01

Publicada no PyPI a partir de um commit **fora do `main`** (`6ea182e`, hoje no ramo
`release/1.2.x`), sem passar pelo CI, depois da 1.3.0. O conteúdo é o mesmo conserto que a 1.3.1
trouxe para o `main`, aplicado sobre a 1.2.0. Fica registrada para quem fixa `~=1.2.0`.

### Corrigido
- **A recusa da distribuição DF-e lia como caixa vazia** (`REJEICAO` / HTTP 400, ex. E2245 sem
  procuração) — ver a 1.3.1.

## [1.2.0] - 2026-10-31

### Corrigido
- **O contador de nDPS travava depois de uma resposta perdida.** Se o envio saía e a resposta não
  voltava (timeout), o contador não avançava; na emissão seguinte o `verificarDps` achava a DPS
  antiga e devolvia `ja_emitida` — também sem avançar. Dali em diante TODA nota nova voltava "já
  emitida" com a chave da antiga, e nenhuma saía. Agora o contador avança, e a lib confere se a
  DPS achada é a mesma nota (valor + documento do tomador): é → `ja_emitida`; é outra (contador
  atrasado) → pula o número e emite; sem como conferir → `ja_emitida` (o ambíguo conta como feito).
  Quem passa `numero=` explícito não é afetado.
- O contador nunca recua (`_commit_numero` grava o maior entre o atual e o usado + 1).

### Adicionado
- **Cancelamento**: `Emissor.cancelar(chave, justificativa=…, motivo=1, modo="direto"|"analise")` —
  e101101 (direto) e e101103 (análise fiscal, para o município que recusa o direto com E0823).
  Valida motivo (1/2/9) e justificativa (15–200) antes de assinar. O pedido sai idêntico, byte a
  byte, ao da implementação de referência em produção; validado em homologação (§16).
- **Consulta pela chave**: `Emissor.consultar(chave)` → `Nota` com o XML (DANFSe), ou `None`.
- **Distribuição DF-e**: `Emissor.sincronizar_dfe(nsu)` → `RespostaDfe` com as NFS-e emitidas,
  recebidas e os eventos do CNPJ, por NSU, com pausa entre páginas e nova tentativa no HTTP 429
  (§18). `DocumentoDfe.classificar(cnpj)` diz "emitida", "recebida" ou "evento".
- CLI: `nfse-nacional consultar`, `cancelar` e `dfe`.
- A nota recuperada (`ja_emitida`) volta com o **XML** (antes, só a chave — sem DANFSe) e com o
  `nNFSe`, tirado da chave quando o XML não vem (`pynfsenacional.chave`).
- `Nota.erros` e `RespostaSefin.erros`: **todos** os erros da resposta (antes só o primeiro chegava).
  O `erro_msg` continua começando por `[E0xxx]` e traz os demais depois de ` | `.
- Falha HTTP sem E-code vem explicada: `"resposta não-JSON (HTTP 503) — SEFIN fora do ar (serviço
  indisponível)"`; 401/403 apontam o certificado, 429 pede para esperar. O `HTTP NNN` segue no texto.
  `RespostaSefin.http_status` guarda o status.
- `py.typed`: a tipagem (`mypy --strict`) chega a quem instala o pacote.

### Mudado
- **O certificado do servidor da SEFIN é conferido** (`verify` ligado). A cadeia é pública
  (GlobalSign/SERPRO; o ADN usa Let's Encrypt), medido nos dois ambientes. Os endpoints próprios
  de município (Catanduva) seguem sem conferência por padrão. `SefinClient(verificar_servidor=…)`
  aceita `True`, `False` ou o caminho de um CA bundle.
- **Valor em `Decimal`.** `emitir(valor=…)` aceita `Decimal`, `int`, `str` (`"1.262,90"` ou
  `"1262.90"`) e `float` (convertido via `str`, sem o erro binário), com arredondamento comercial.
  Valor zero, negativo ou ilegível é recusado com `ConfigError` antes de tocar a rede.

### Aviso
- Em 31/10/2026 a **homologação** passou a recusar a DPS do leiaute atual (E1235: espera
  `cMotivoEmisTI`/`finNFSe` antes do `cLocEmi`). A produção segue aceitando. Ver §1.

## [1.1.0] - 2026-10-26

### Adicionado
- **Regime Regular (Não Optante — Lucro Presumido/Real)**, conferido contra a DPS que o próprio
  portal do governo monta e o SEFIN autoriza (§14): `servico.cNBS` (Item da NBS),
  `tributos.tpRetPisCofins` (domínio 0–9 da NT 007), `tributos.pTotTrib` (percentual aproximado
  federal/estadual/municipal, Lei 12.741) e o **grupo `IBSCBS`** (`servico.ibscbs`: `cIndOp`,
  `CST`, `cClassTrib`, `indFinal`, `finNFSe`/`indDest` = 0) — só a classificação; os valores o
  SEFIN calcula (§8).
- **ISS retido pelo tomador** (`tributos.tpRetISSQN=2`): `validar_retencao()` recusa antes do envio
  o tomador sem documento (**E0204**) ou sem endereço nacional completo (**E0237**); o `validar()`
  recusa a retenção de MEI (E0583), regime especial (E0588), serviço imune/exportado (E0580) e do
  ME/EPP que exigiria `pAliq` (E0621, ainda não emitido) — §15.
- `validar()` passa a acusar CST de PIS/COFINS tributável sem `tpRetPisCofins` (**E0698**).

### Corrigido
- **`regApTribSN` na DPS do Não Optante (E0162).** O campo saía para todo regime que não fosse MEI,
  e o default `1` da dataclass vazava para o `opSimpNac=1`. Agora é exclusivo do ME/EPP.

### Inalterado
- Sem os campos novos, a DPS do **Simples e do MEI sai byte-a-byte igual** (hashes do C14N pinados
  em `tests/test_regime_regular.py`, tirados do código anterior) e o golden segue bate-byte.

## [1.0.0] - 2026-10-14

> **Lançamento.** A biblioteca é o motor de produção de um escritório de contabilidade desde junho
> de 2026, com centenas de NFS-e autorizadas pelo SEFIN Nacional. Sai do *alpha*: a partir daqui a
> API pública (`Emissor`, `Nota`, `ClienteConfig` e o schema do config) segue **SemVer** — mudança
> incompatível só numa `2.0`.

### Corrigido
- **E0008 intermitente** ("data de emissão posterior ao processamento"). Além do fuso (a causa
  conhecida), havia uma segunda: `dhEmi` era o *piso* do segundo corrente, e a folga contra o
  relógio do SEFIN — cujo pool corre de ~0 a ~1s atrás — era sorteada a cada nota. Em produção,
  ~1 nota em 16 caía. Agora `dhEmi` nasce **recuado 5s** (`relogio.MARGEM_E0008_S`), com trava de
  meia-noite para nunca trocar a competência (`dCompet`). Um `dh_emi` explícito continua literal.

- **Instalação quebrada no Python 3.14.** A `erpbrasil.assinatura` 1.8.1 (30/09/2026) pôs teto
  `signxml<4` + `pyOpenSSL<24.3`, o que força `lxml<6` — sem wheel para o 3.14. A dependência
  passa a ser `erpbrasil.assinatura>=1.7,!=1.8.1`. Para a DPS o `signxml` 5 é seguro (a
  `Signature` é filha do `<DPS>`); o teste do golden confere posição, namespace e verificação.

### Adicionado
- **Informações complementares** (`servico.info_complementares` → `serv/infoCompl/xInfComp`):
  texto livre impresso no DANFSe, sem efeito fiscal. Vazio omite o grupo; truncado em 2000.

### Documentação
- **Calendário do IBS/CBS na NFS-e corrigido** (Ato Conjunto RFB/CGIBS nº 4/2026): obrigatório
  para o Regime Regular desde 01/10/2026 e para o **Simples Nacional a partir de 01/01/2027**; o
  SEFIN autoriza sem o grupo até 31/12/2026, mas a nota fica em desconformidade. A data de
  03/08/2026, citada antes, vale para NF-e/NFC-e. O grupo IBS/CBS é a **próxima prioridade**.
- Status "alpha" removido do README, do classifier (`5 - Production/Stable`) e da política de
  segurança (suporte à série `1.x`).

### Interno
- `nfelib` (e `xsdata`) saíram do lock de desenvolvimento — nunca foram importadas.

## [0.5.0] - 2026-08-19

> Release do **conhecimento de produção**: o que meses emitindo nota real ensinaram sobre
> Inscrição Municipal, CEP do tomador e CST de PIS/COFINS — mais as correções que esse
> conhecimento revelou no código.

### Corrigido
- **`<IM>` vazia no XML.** `prestador.inscricao_municipal` com string em branco (`""`, `"   "`)
  era "verdadeira" e emitia um elemento `<IM></IM>` **vazio** — falha de schema. Agora a IM só
  entra quando sobra **dígito** depois da limpeza (regressão
  `test_prestador_sem_im_omite_o_elemento`).

### Adicionado
- **A validação recusa Inscrição Municipal "de enfeite"** (`0000`, `ISENTO`, qualquer valor sem
  dígito significativo). Preencher a IM para "satisfazer o campo" ou é recusado pelo SEFIN, ou —
  pior — **passa**, e vira nota fiscal real com dado falso. Quando o CNC do município não tem IM
  para aquele CNPJ, o certo é deixar **vazio**.
- **A omissão do endereço do tomador deixou de ser silenciosa.** O bloco `<end>` é atômico
  (tudo-ou-nada): faltando `cMun`/`CEP`/logradouro/bairro, ele é descartado inteiro. Agora isso
  gera um **WARNING** dizendo **quais campos faltaram** — sem vazar valor nenhum. Guarda calada é
  bug com cara de sucesso: a nota saía "com sucesso" sem o endereço que o chamador achou que
  tinha enviado.
- **`servico.tributos.piscofins_cst` documentado** (default `"08"` = Operação sem Incidência;
  `"00"` = Nenhum). Já era configurável, mas não estava em lugar nenhum do schema publicado.

### Documentação
Quatro seções novas em `docs/conhecimento-fiscal.md`, todas nascidas de emissão real:
- **§10 — Inscrição Municipal: quem decide é o CNC, por CNPJ.** Não existe "o município X exige
  IM": o Cadastro Nacional de Contribuintes responde **por CNPJ**, e dois prestadores da mesma
  cidade podem exigir coisas opostas (**E0116** × **E0120** × nenhum erro — os três casos
  acontecem). Inclui o alerta de que **homologação mente** sobre IM/CNC — só produção responde a
  verdade — e que nem todo município existe em homologação.
- **§11 — E0240, o CEP que passa em toda validação e não existe.** Quase nunca é digitação: é o
  **CEP geral do município** (`xxxxx-000`) herdado de cadastro criado a partir da consulta de
  CNPJ. Como confirmar, como achar o certo e por que a validação de **formato** não pega.
- **§12 — CST de PIS/COFINS:** `08` (default, aceito em produção) × `00`, e por que o critério é o
  XML que o **próprio contribuinte** já emitiu — não se propaga de um prestador para outro.
- **§13 — Método: o XML que o contribuinte já emitiu é a fonte da verdade.** De notas antigas
  saem, provados, `cTribNac`+`cTribMun`, IM, séries em uso, CST e regime. Mais a disciplina da
  **nota canário** quando o município não existe em homologação.

E ainda:
- **§5 ganhou "quando o prestador já emitia por outro sistema"**: como o `Id` da DPS inclui a
  série, começar o contador em 1 numa série já usada **repete um `Id` existente** e o SEFIN
  devolve a nota **já emitida** — a idempotência funcionando contra você. Solução: **série
  dedicada**.
- Tabela de erros do §4 com **E0116, E0120, E0240, E0315 e E0676**.
- README: `cTribMun` deixou de ser descrito como obrigatório (é opcional desde a 0.4.0),
  exemplos de config anotados com IM/`piscofins_cst`/série, e uma seção **Origem** creditando a
  operação real que sustenta este projeto.

### Interno
- Sanitização de repositório público: nomes internos da implementação de referência saíram dos
  comentários, e os dados de teste passaram a ser **100% fictícios** (nenhuma entidade real).

## [0.4.0] - 2026-07-24

### Adicionado
- **MEI (`opSimpNac=2`): DPS distinta do ME/EPP (`opSimpNac=3`).** O MEI é **isento** do valor
  aproximado dos tributos (**Decreto 8.264/2014**) e recolhe os federais no DAS-SIMEI, então a DPS
  difere: `totTrib` usa **`indTotTrib=0`** (não `pTotTribSN`), `regTrib` **omite** `regApTribSN`, e
  **não** emite o bloco `tribFed` (PIS/COFINS) — senão **E0676**. Chaveamento por `opSimpNac` no
  `dps.py`; o validador só exige `pTotTribSN` quando `opSimpNac==3`. `opSimpNac=1` (Não Optante)
  também usa `indTotTrib`. Descoberto no XML real do EmissorWeb de um MEI (Ibirité/MG). Regressões
  `test_mei_usa_indtottrib_e_omite_regaptribsn` e `test_mei_nao_exige_ptottribsn`. Ver
  `docs/conhecimento-fiscal.md` §3 "MEI".
- **CNPJ alfanumérico (NT 2025.001):** a DPS **preserva as letras** do CNPJ (não força só dígitos) e
  o cálculo do DV usa o valor ASCII−48 de cada caractere. Cobre emitente e tomador. Vale a partir de
  jul/2026 (primeiros CNPJ alfanuméricos). Regressões em `test_cnpj_alfanumerico.py`.

### Alterado
- **`cTribMun` agora é OPCIONAL** (`minOccurs=0` no XSD): municípios sem desdobro (ex.: **Curitiba**)
  **rejeitam** o campo. Config sem `cTribMun` não gera mais E0312 — o `dps.py` **omite** o elemento.

## [0.3.0] - 2026-07-17

### Alterado
- **Leiaute da DPS `1.00` → `1.01`** (RTC — NT SE/CGNFS-e nº 004 v2.0 / nº 007). Bump **defensivo**
  para as validações RTC que passam a ser obrigatórias em **03/08/2026**: há revisão oficial do
  XSD v1.01 cujo `TVerNFSe` casa **só `1.01`** (rejeita `1.00`), e `1.01` é aceito por todas as
  revisões. O atributo `versao` fica na **raiz `<DPS>`, fora do `infDPS` assinado** → o C14N/
  `DigestValue` e o *golden* **não mudam** (a paridade byte a byte com a referência PHP segue intacta).
  Validado em homologação **e em emissão de produção real** (notas emitidas em 1.01 e canceladas).

### Notas
- **IBS/CBS ainda não é emitido.** O grupo `IBSCBS` é **opcional no schema** (`minOccurs=0`). A
  obrigatoriedade de 03/08/2026 vale **só para Regime Regular** (Lucro Presumido/Real); o **Simples
  Nacional é dispensado** do destaque em 2026 (os campos do Simples só entram na NT 009, sem data de
  produção — destaque do Simples só em 2027). Segue no roadmap; ver `docs/conhecimento-fiscal.md` §8.

### Documentação
- Corrigida a nota de instalação do README (o pacote **já está publicado no PyPI**; pin recomendado
  `>=0.3.0`) e o status/roadmap de RTC (leiaute 1.01, IBS/CBS) em `README.md`, `docs/roadmap.md` e
  `docs/conhecimento-fiscal.md`.

## [0.2.0] - 2026-06-30

### Adicionado
- `dps.montar_dps`: o `<toma>` passou a emitir os campos **opcionais** do tomador — `IM`
  (Inscrição Municipal), `<end>` (endereço nacional, bloco atômico), `<fone>` e `<email>` — na ordem
  do XSD (AnexoI: `CPF|CNPJ → IM → xNome → end → fone → email`). **Aditivo:** sem esses campos o XML
  é idêntico ao anterior (o *golden* segue byte a byte). Validado em homologação real.

### Corrigido
- A `<IM>` do **prestador** era emitida **depois** do `<regTrib>`, violando a ordem do XSD (AnexoI)
  → **E1235** para todo prestador que tivesse Inscrição Municipal. Agora a `IM` vem **antes** do
  `regTrib`, com teste de regressão. ⚠️ A **v0.1.0** carrega esse bug — **pin `>=0.2.0`**.

## [0.1.0] - 2026-06-24

### Adicionado
- **Emissão ponta a ponta** de NFS-e pela API SEFIN Nacional (DPS):
  `config` → `certificado` → `montar_dps` → `assinar` → **transporte mTLS** → `Nota`.
- `dps.montar_dps`/`id_dps`: montagem da DPS (lxml, ordem do XSD AnexoI) com a lógica
  fiscal dos E-codes; o C14N do `infDPS` bate **byte a byte** com a referência PHP.
- `assinatura.assinar_dps`: XMLDSIG enveloped (RSA-SHA1) via `erpbrasil.assinatura` —
  mesmo `DigestValue` do gabarito de referência.
- `sefin.SefinClient`: transporte mTLS (`requests-pkcs12`, PKCS#12 direto), `POST /nfse`
  (gzip+base64), `verificarDps` (idempotência) e mapeamento de E-codes. **Emissão real validada
  em homologação** (certificado A1 real, Simples Nacional/RJ: nNFSe + chave de 50 díg + DANFSe).
- Correção **E1229**: o XML assinado precisa do prolog `<?xml encoding="UTF-8"?>` (o SEFIN rejeita
  sem ele) — `assinar_dps` reserializa com `xml_declaration=True`.
- `danfse.render`: DANFSe local (PDF) via `BrazilFiscalReport` ≥ 1.0 — **dependência opcional**
  (`pip install "PyNFSeNacionalGT[danfse]"`); o núcleo de emissão não a puxa (import lazy).
- `config.validar`/`validar_tomador`: portão de validação fiscal (E0312/E0712/E1235…,
  CPF/CNPJ mód-11) + loader tolerante (`ConfigError`).
- `Certificado`: leitura do `.pfx` A1 via `cryptography` (+ fallback de cifra legada §9).
- CLI `nfse-nacional emitir` (`--pdf`, `--xml-out`, `--verbose`); logging com redação
  (nunca loga senha do `.pfx` nem o XML com dados do tomador).
- Reprodutibilidade: lock com hashes (`requirements-dev.txt`), `mypy --strict`, CI em
  matriz 3.10–3.14, golden harness (`tests/golden/`).

### Limitações conhecidas / próximas versões
- Reportar upstream o classifier de licença errado da BrazilFiscalReport (LICENSE/README=LGPL-3.0,
  mas o classifier do pyproject diz AGPL-3.0).
- Tomador estrangeiro/sem documento; não-optantes (Lucro Presumido/Real); eventos
  (cancelamento); IBS/CBS (reforma tributária).
