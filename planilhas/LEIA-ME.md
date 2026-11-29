# Planilhas de entrada

Coloque aqui os dois arquivos com estes nomes:

- `manual.xlsx` (ou `manual.csv`) com a curadoria manual
- `ia.xlsx` (ou `ia.csv`) com a extração pela IA
- `metricas.xlsx` (opcional) com as colunas artigo, braco, tempo_min, campos_preenchidos, acerto_juiz

Depois é só fazer commit e push na `main`. O GitHub Actions converte as planilhas em
`public/data/*.csv` e publica o site. Para testar no seu computador antes:

```bash
pip install pandas openpyxl
npm run importar
npm run dev
```

Se a planilha tiver várias abas, o script usa a aba `tabela_completa` (ou a primeira, se ela não existir).
