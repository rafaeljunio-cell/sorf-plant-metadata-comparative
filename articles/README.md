# Pasta dos artigos

Cada artigo fica numa pasta própria. O nome da pasta vira o código do artigo
(coluna `artigo`), a menos que o `meta.yaml` diga outro.

```
articles/
├── P5/
│   ├── meta.yaml            # DOI, espécie, versão do genoma... (veja _exemplo/)
│   ├── paper.pdf            # artigo principal (qualquer .pdf na raiz serve)
│   └── supplementary/       # tudo o que veio junto: .xlsx .xls .csv .tsv .txt .pdf .docx
│       ├── Table_S1.xlsx
│       └── Supplementary_Data.pdf
└── P6/
    └── ...
```

Regras práticas:

* Planilhas podem ter várias abas e títulos antes do cabeçalho; o pipeline lida com isso.
* PDFs escaneados (só imagem, sem texto selecionável) não funcionam. Passe OCR antes.
* Pastas que começam com `_` ou `.` são ignoradas (use `_exemplo/` como modelo).
* Ao adicionar ou trocar um arquivo aqui e dar push na `main`, o GitHub Actions roda
  a extração sozinho. Artigos que não mudaram saem do cache e não custam nada.

## Direitos autorais

Este repositório é público (o site é publicado no GitHub Pages). Só coloque aqui
PDFs de acesso aberto com licença que permita redistribuição (CC BY, por exemplo).
Para os demais, use um repositório **privado** só para os artigos e configure as
variáveis `ARTICLES_REPO` e `ARTICLES_REPO_TOKEN` (veja `pipeline/README.md`): o
workflow baixa os artigos de lá na hora de rodar e só publica a tabela extraída.
