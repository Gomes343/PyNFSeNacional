# Esquemas oficiais da DPS (só para os testes)

Cópias dos pacotes publicados pela SE/CGNFS-e em gov.br/nfse (documentação técnica). Só os quatro
arquivos que a DPS usa. A suíte (`tests/test_leiaute.py`) valida contra eles toda DPS que a lib monta.

| Pasta | Pacote | Onde vale |
|---|---|---|
| `20260209/` | `nfse-esquemas_xsd-v1-01-20260209.zip` (documentação atual) | produção (endpoints v1.01, também depois de 07/12/2026) |
| `20261020/` | `esquemas_prod_restrita_20261020.zip` (NT 009, Release 1) | produção restrita de 31/10 a 24/11/2026; hoje nenhum ambiente |
| `20261124/` | `esquemas-xsd-producao-restrita-20261124.zip` (NT 009, Release 2) | produção restrita de 24/11 a 07/12/2026 |
| `nt009-r3/` | **NÃO é pacote oficial** — o `20261124/` com o `TVerNFSe` em `1\.02` | produção restrita (homologação), desde 07/12/2026 |
| `nt009-sn/` | **NÃO é pacote oficial** — o `nt009-r3/` mais dois elementos do Anexo VI v1.04.02 | nenhum ambiente ainda (leiaute `nt009-sn`, só por config) |

O `20261124/` foi baixado de
`https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica/producao-restrita/esquemas-xsd-producao-restrita-20261124.zip`
em 05/12/2026 (sha256 do zip `1ca83c1a7929f6d5684c9a17700fe3d3a375e4ea12b7ccb832bfc369768902c0`) e
copiado sem nenhuma alteração. O `DPS_v1.01.xsd` e o `xmldsig-core-schema.xsd` são iguais aos do
`20261020/`; o que muda está no `tiposComplexos` e no `tiposSimples` (o `indDest` no `infDPS`, o
`comExt` refeito — ver `docs/conhecimento-fiscal.md` §19 e §22).

**Um ajuste, só no `20260209/tiposSimples_v1.01.xsd`:** o padrão de `TSSerieDPS` vem como
`^0{0,4}\d{1,5}$`. Em XSD, `^` e `$` não são âncoras, são caracteres literais, e num validador
estrito (libxml2, o do lxml) nenhuma série passa. O SEFIN aceita, então o validador dele trata os
dois como âncoras. A cópia daqui tira os dois caracteres (`0{0,4}\d{1,5}`), que é o que o SEFIN
aplica; os pacotes da NT 009 já corrigiram o padrão. Nada mais foi alterado.

**O `nt009-r3/` não é oficial.** Em 07/12/2026 a produção restrita passou a recusar a DPS e o
pedido de evento com `versao="1.01"` (E1235: *"The 'versao' attribute is invalid … datatype
'TVerNFSe' - The Pattern constraint failed"*) e a aceitar a mesma DPS do Release 2 com `1.02`. O
pacote de esquemas da v1.02 não estava publicado nesse dia. A pasta é a cópia do `20261124/` com UMA
linha trocada no `tiposSimples_v1.01.xsd` (o padrão do `TVerNFSe`, de `1\.00|1\.01` para `1\.02`),
marcada "[nt009-r3 - NAO oficial]" no próprio arquivo; o teste
`test_o_esquema_nt009_r3_e_o_oficial_com_a_versao_1_02` prova que, desfeita essa linha, a pasta é o
`20261124/` byte a byte. Quando o pacote oficial da v1.02 sair, esta pasta é trocada por ele (e o
leiaute ganha a data do pacote). A mesma linha está no `nt009-sn/`.

**O `nt009-sn/` não é oficial.** A NT 009 (§2.4, Anexo VI v1.04.02) criou dois campos do Simples
Nacional que nenhum pacote de esquemas publicou até 05/12/2026 — o cronograma do portal os põe no
**Release 4, em 24/12/2026**: `regApIBSCBSSN` (no `TCRegTrib`, depois do `regApTribSN` e antes do
`regEspTrib`, domínio 1–3) e `cAtvSN` (no `TCCServ`, depois do `cNBS` e antes do `cIntContrib` e do
`xDescServ`, domínio 07–14 e 90). A pasta é a cópia do `20261124/` com esses dois elementos e os
dois tipos simples (`TSRegApIBSCBSSN`, `TSCodAtvSN`), marcados "[nt009-sn - NAO oficial]" no próprio
arquivo — posições e domínios tirados das linhas 157 e 235 do LEIAUTE do Anexo VI v1.04.02 (153 e
231 na v1.04.01). Serve para a suíte provar a ORDEM em que a lib os escreve; o teste
`test_o_esquema_nt009_sn_e_o_oficial_mais_os_dois_campos` prova que, tirados os blocos marcados (e
desfeita a linha do `TVerNFSe` do `nt009-r3`), a pasta é o `20261124/` byte a byte. Quando o
pacote oficial sair, esta pasta é trocada por ele (e o leiaute ganha a data do pacote).
