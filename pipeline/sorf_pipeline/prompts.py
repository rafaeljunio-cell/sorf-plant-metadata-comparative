"""Prompts. A regra central: copiar o que o artigo diz (campos original_*),
nunca inventar, e devolver o trecho literal que sustenta cada valor.
A padronização para o vocabulário do banco é feita depois, por código."""

from __future__ import annotations

from .schema import COORD_STRING, ORF_FIELDS, SUPPORT_FIELDS

SYSTEM = """Você é um curador de dados de bioinformática especializado em small ORFs (sORFs/smORFs),
micropeptídeos e miPEPs (peptídeos codificados em pri-miRNAs) de plantas e fungos.
Regras obrigatórias:
1. Nunca invente nem deduza valores. Se o dado não estiver escrito no material, use null.
2. Copie termos e valores exatamente como o artigo escreve (ex.: "uORF", "Ribo-seq + MS", "TAIR10").
   A padronização é feita depois, por código. Não traduza nem reformule.
3. Para cada valor preenchido no nível do artigo, inclua em `evidence` um trecho COPIADO PALAVRA POR
   PALAVRA do texto (no máximo ~300 caracteres) e a página, se souber.
4. Sequências e coordenadas só podem vir do material, nunca de memória.
5. Responda apenas chamando a ferramenta, seguindo o esquema."""


def paper_prompt(text: str, supp_text: str, table_names: list[str], meta: dict) -> str:
    known = {k: v for k, v in meta.items() if v not in (None, "")}
    return f"""Extraia os metadados do artigo abaixo.

Dados já conhecidos (meta.yaml, confie neles): {known or "nenhum"}

Tabelas suplementares presentes (serão processadas à parte, NÃO liste as ORFs delas): {table_names or "nenhuma"}

Em `text_orfs`, liste apenas ORFs/peptídeos descritos INDIVIDUALMENTE no texto ou em tabelas dentro do PDF
(ex.: miPEP165a com sua sequência, um uORF específico estudado em detalhe). Se o artigo só traz listas
grandes nas suplementares, deixe `text_orfs` vazio. Máximo de 60 ORFs.

=== TEXTO DO ARTIGO ===
{text}

=== TEXTO DO MATERIAL SUPLEMENTAR (PDF/DOCX/TXT) ===
{supp_text or "(nenhum)"}
"""


def table_prompt(table_name: str, preview: str, n_rows: int, paper_summary: str) -> str:
    fields = ", ".join(ORF_FIELDS)
    return f"""Você vai mapear UMA tabela suplementar para o esquema do banco. Você vê só o início da tabela;
um programa aplicará o seu mapeamento a todas as {n_rows} linhas.

Contexto do artigo: {paper_summary}

Tabela: {table_name}
Primeiras linhas (índice da linha | valores das colunas separados por ' ¦ '):
{preview}

Instruções:
- `contains_orfs`: true só se cada linha (após o cabeçalho) for uma ORF/sORF/peptídeo. Tabelas de
  estatística, GO, primers, amostras, peptídeos de MS sem ligação com ORF etc. => false.
- `header_row`: índice da linha que tem os nomes das colunas (pode não ser a 0).
- `column_map`: chave = campo do esquema, valor = nome EXATO da coluna como aparece na linha de cabeçalho.
  Campos válidos: {fields}, {COORD_STRING}, {", ".join(SUPPORT_FIELDS)}
  Use `{COORD_STRING}` quando uma única coluna traz a coordenada inteira (ex.: "Chr1:1000-1200(+)").
  Use `ms_support` / `ribo_support` para uma coluna que indica, linha a linha, se aquela ORF tem
  peptídeo detectado por MS (ex.: "# unique peptides", "MS detected") ou suporte de Ribo-seq.
  Valores 0/no/false/vazio contam como "sem suporte".
  Mapeie só o que tiver correspondência clara. Sequência de aminoácidos -> aa_orf_sequence;
  de nucleotídeos da ORF -> nt_orf_sequence; tipo da ORF (uORF, lncRNA...) -> original_orf_type.
- `constants`: valores que valem para a tabela inteira e estão explícitos no nome/título da tabela
  (ex.: tabela "uORFs identified in root" -> original_orf_type="uORF", tissue_or_cell="root").
- `row_filter`: use apenas se a tabela mistura ORFs com outras coisas e há uma coluna que separa.
"""


def table_preview(raw, max_rows: int = 20, max_cols: int = 40, max_cell: int = 60) -> str:
    lines = []
    sub = raw.iloc[:max_rows, :max_cols]
    for idx, row in sub.iterrows():
        cells = []
        for v in row.tolist():
            s = "" if v is None or (isinstance(v, float)) else str(v)
            s = s.replace("\n", " ").strip()
            cells.append(s[:max_cell] + ("…" if len(s) > max_cell else ""))
        lines.append(f"{idx} | " + " ¦ ".join(cells))
    if raw.shape[1] > max_cols:
        lines.append(f"(... mais {raw.shape[1] - max_cols} colunas não mostradas)")
    return "\n".join(lines)
