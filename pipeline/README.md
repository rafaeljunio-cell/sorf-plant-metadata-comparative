# Pipeline de extração automática (artigos → `ia.csv`)

Este pipeline lê cada artigo da pasta `articles/` (PDF + material suplementar),
extrai as sORFs/miPEPs com IA, padroniza tudo para as 57 colunas da
`tabela_completa`, valida o resultado e atualiza o site. Ele roda no GitHub
Actions, então nenhum computador precisa ficar ligado.

## Como funciona

```
articles/P5/  ──► 1. leitura ──► 2. extração ──► 3. padronização ──► 4. validação ──► output/ + public/data/ia.csv
 paper.pdf        texto por      IA no texto      vocab/*.yaml        tradução nt→aa,
 supplementary/   página e       IA só no         (código, sem IA)    tamanhos, trechos,
                  tabelas        cabeçalho das                        DOI, genoma,
                                 tabelas, pandas                      2º modelo
                                 no resto
```

1. **Extrair fiel ao artigo, padronizar depois.** A IA copia os termos como o artigo
   escreve (`original_orf_type = "upstream ORF"`, `original_evidence = "RiboTaper + LC-MS/MS"`).
   Depois o código traduz para o vocabulário controlado (`orf_type = uORF`,
   `evidence = MS; Ribo-seq`) usando `vocab/orf_type.yaml` e `vocab/evidence.yaml`.
   Termo novo que não bateu com nada vai para `output/termos_nao_mapeados.csv`:
   basta acrescentar um padrão no YAML e rodar de novo.
2. **Tabelas suplementares com código.** A IA vê só as 20 primeiras linhas de cada
   aba e devolve um mapeamento (`coluna da planilha → campo do esquema`, linha do
   cabeçalho, valores fixos da tabela). O pandas aplica esse mapeamento a todas as
   linhas. Por isso uma tabela de 10 mil ORFs custa o mesmo que uma de 10, e a IA
   nunca "digita" uma sequência.
3. **Texto do artigo.** A IA extrai os metadados do artigo (DOI, título, espécie,
   genoma, métodos, acessos GEO/PRIDE) e as ORFs descritas individualmente no texto
   (o caso típico de artigos de miPEP, como miPEP165a). Cada valor vem com o trecho
   literal do artigo que o sustenta.
4. **Validação automática** (veja abaixo). Tudo que der `erro` vai para
   `output/revisao.csv`, a fila de revisão humana.

## Como saber se os dados estão certos

| Checagem | O que pega | Onde aparece |
|---|---|---|
| Tradução do `nt_orf_sequence` comparada com `aa_orf_sequence` | sequência trocada, quadro errado, IA misturando linhas | `traducao_diverge` |
| `aa_orf_length` contra o tamanho real da sequência | coluna errada no mapeamento | `tamanho_aa_diverge` |
| `End - Start + 1` contra o tamanho do nt | coordenada errada ou ORF com íntron | `span_diverge` / `span_curto` |
| `start_codon` contra os 3 primeiros nt | | `start_codon_diverge` |
| Trecho citado existe mesmo no PDF | alucinação | `trecho_nao_encontrado` |
| DOI no Crossref (com `--online`) | DOI inventado ou de outro artigo | `doi_inexistente`, `doi_titulo_diverge` |
| Sequência nas coordenadas, no Ensembl Plants (com `--online` e `ensembl_species` no meta.yaml) | coordenada, fita ou versão de genoma errada | `genoma_diverge`, `fita_trocada` |
| Segundo modelo (variável `LLM_CROSSCHECK_MODEL`) | campos em que dois modelos discordam | `modelos_divergem`, `mapeamento_diverge` |
| **Padrão-ouro** (comando `evaluate`) | taxa de acerto real por campo | `avaliacao_campos.csv` |

O padrão-ouro é o que dá a resposta definitiva. Curem à mão uns 10 artigos
(por exemplo os 8 do levantamento de miPEPs), salvem no mesmo formato de
`manual.csv` e rodem:

```bash
python -m sorf_pipeline evaluate --pred ../output/ia.csv --gold ../gold/manual.csv --out ../output/avaliacao
```

Isso mostra quantas ORFs a IA achou (recall), quantas ela inventou (precisão) e
a concordância de cada campo, do pior para o melhor. Só depois disso vale soltar
o pipeline em escala.

## Configuração no GitHub (uma vez só)

1. **Settings → Secrets and variables → Actions → Secrets**
   * `ANTHROPIC_API_KEY`: chave da API da Anthropic (console.anthropic.com), paga por uso.
   * `GEMINI_API_KEY`: chave do Google Gemini (aistudio.google.com/apikey), que tem nível gratuito.
     Bom para testes; no nível gratuito o Google pode usar o conteúdo enviado e há limite
     de pedidos por minuto e por dia (o pipeline espera e tenta de novo quando bate no limite).
   * Pode cadastrar as duas. Sem nada configurado, o pipeline usa a Anthropic quando a chave
     dela existe e o Gemini quando só a dele existe. Para trocar, apague um dos segredos
     ou defina a variável `LLM_PROVIDER`.
   * Opcional `LLM_API_KEY`: chave do OpenRouter ou outra API compatível com OpenAI.
   * Opcional `ARTICLES_REPO_TOKEN`: token com leitura do repositório privado de artigos.
2. **Settings → Secrets and variables → Actions → Variables** (todas opcionais)
   * `LLM_PROVIDER`: `auto` (padrão), `anthropic`, `gemini` ou `openai`.
   * `LLM_MODEL`: vazio usa o padrão do provedor (`claude-sonnet-5-5` ou `gemini-3.8-flash`).
   * `LLM_CROSSCHECK_PROVIDER` / `LLM_CROSSCHECK_MODEL`: segundo modelo para conferir o primeiro.
     Com as duas chaves cadastradas, `LLM_CROSSCHECK_PROVIDER=gemini` faz o Gemini conferir a Anthropic.
   * `CONTACT_EMAIL`: e-mail de contato enviado ao Crossref.
   * `ARTICLES_REPO`: `dono/repositorio` privado com os PDFs (veja `articles/README.md`).
3. **Settings → Pages → Source: GitHub Actions** (já usado pelo site).

## Uso no dia a dia

1. Crie `articles/P5/` com `paper.pdf`, `supplementary/` e `meta.yaml` (copie `articles/_exemplo/`).
2. Dê commit e push na `main`.
3. O workflow **Extrair dados dos artigos** roda sozinho. Ao terminar ele:
   * mostra o relatório na própria página do workflow;
   * salva `output/` e atualiza `public/data/ia.csv` (só as linhas dos artigos processados);
   * dispara o deploy, e o site passa a mostrar os novos dados.
4. Abra `output/revisao.csv` e corrija o que for preciso.

Também dá para rodar à mão em **Actions → Extrair dados dos artigos → Run workflow**,
escolhendo só alguns artigos.

## Arquivos de saída (`output/`)

| Arquivo | Conteúdo |
|---|---|
| `ia.csv` | as ORFs extraídas, nas 57 colunas do site |
| `qc.csv` | por `chave`: status (`ok`/`aviso`/`erro`), nível de evidência, origem (aba da planilha ou texto), flags |
| `revisao.csv` | só os registros com erro, com as mensagens |
| `termos_nao_mapeados.csv` | termos originais que o vocabulário ainda não conhece |
| `relatorio.md` | resumo por artigo e consumo de tokens |
| `<artigo>/extracao.json` | trilha de auditoria: o que a IA respondeu, os trechos citados e o mapeamento de cada tabela |

`nivel_evidencia` segue a proposta do miPEPdb: 1 ensaio funcional, 2 MS ou
detecção de proteína, 3 Ribo-seq, 4 RNA-seq, 5 só computacional. Os níveis ficam
em `vocab/evidence.yaml` e podem ser ajustados.

## Rodar no computador (opcional)

```bash
cd pipeline
pip install -r requirements.txt          # e poppler-utils (pdftotext) no sistema
export ANTHROPIC_API_KEY=...
python -m sorf_pipeline run --articles ../articles --out ../output            # extrai
python -m sorf_pipeline run --only P5 --online --publish                     # só um artigo, com checagens online
python -m sorf_pipeline qc --csv ../public/data/ia.csv --out ../output/qc_ia # valida um CSV existente, sem IA
python -m pytest -q tests                                                    # testes (sem API)
```

## Limites conhecidos

* PDFs escaneados sem camada de texto não são lidos (passe OCR antes).
* Tabelas que estão só como imagem dentro do PDF não são lidas; peça a planilha aos autores ou use a versão HTML.
* Coordenadas são checadas no assembly atual do Ensembl. Se o artigo usou outra versão, `genoma_diverge` é esperado e indica que é preciso converter (liftover).
* Quando a mesma ORF aparece em duas abas, o pipeline junta as duas pelo ID original ou pela coordenada. Se os IDs forem diferentes nas abas, elas ficam como registros separados.
