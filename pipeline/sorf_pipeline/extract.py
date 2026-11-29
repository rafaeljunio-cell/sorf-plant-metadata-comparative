"""Extração: IA no texto do artigo + IA só no cabeçalho das tabelas + pandas no resto."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

from . import prompts
from .ingest import Article, Table
from .llm import LLM
from .schema import COORD_STRING, ORF_FIELDS, SUPPORT_FIELDS, PaperExtraction, TableMapping

COORD_RE = re.compile(
    r"^\s*(?:chr(?:omosome)?)?\s*(?P<chr>[\w.]+?)\s*[:_\s]\s*(?P<start>[\d,]+)\s*(?:-|\.\.|_|:)\s*"
    r"(?P<end>[\d,]+)\s*(?:[:\s(\[_]\s*(?P<strand>[+-]|plus|minus|forward|reverse)\s*[)\]]?)?\s*$",
    re.IGNORECASE,
)


def parse_coord_string(s: str) -> dict:
    """'Chr1:1000-1200(+)', '1:1000..1200:-', 'chr5_100_200_+' -> Chr/Start/End/Strand."""
    if s is None:
        return {}
    m = COORD_RE.match(str(s))
    if not m:
        return {}
    strand = (m.group("strand") or "").lower()
    strand = {"plus": "+", "forward": "+", "minus": "-", "reverse": "-"}.get(strand, strand)
    out = {"Chr": m.group("chr"), "Start": m.group("start").replace(",", ""),
           "End": m.group("end").replace(",", "")}
    if strand in ("+", "-"):
        out["Strand"] = strand
    return out


NEGATIVE = {"0", "0.0", "no", "n", "false", "-", "na", "n/a", "none", "não", "nao", ""}


@dataclass
class ArticleExtraction:
    paper: PaperExtraction
    mappings: dict[str, TableMapping] = field(default_factory=dict)
    records: list[dict] = field(default_factory=list)     # ORFs brutas (campos original)
    warnings: list[str] = field(default_factory=list)


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return text[:half] + "\n\n[... trecho omitido por tamanho ...]\n\n" + text[-half:]


def extract_paper(art: Article, llm: LLM, max_chars: int = 400_000) -> PaperExtraction:
    supp = "\n\n".join(f"--- {k} ---\n{v}" for k, v in art.supp_text.items())
    user = prompts.paper_prompt(
        _clip(art.full_text, max_chars), _clip(supp, max_chars // 4),
        [t.name for t in art.tables], art.meta,
    )
    return llm.structured(f"paper:{art.artigo}", prompts.SYSTEM, user, PaperExtraction)


def paper_summary(px: PaperExtraction, art: Article) -> str:
    p = px.paper
    return (f"título={p.paper_title!r}; espécie={p.species or art.meta.get('species')!r}; "
            f"genoma={p.original_genome_version!r}; evidência={p.evidence_methods}")


def map_table(table: Table, summary: str, llm: LLM, artigo: str) -> TableMapping:
    user = prompts.table_prompt(
        table.name, prompts.table_preview(table.raw, max_rows=20, max_cols=80, max_cell=45),
        len(table.raw), summary,
    )
    return llm.structured(f"table:{artigo}:{table.name}", prompts.SYSTEM, user, TableMapping)


def _norm_col(s) -> str:
    return re.sub(r"\s+", " ", str(s)).strip().lower()


def apply_mapping(table: Table, mapping: TableMapping) -> tuple[list[dict], list[str]]:
    """Aplica o mapeamento a TODAS as linhas da tabela, sem IA."""
    warnings: list[str] = []
    if not mapping.contains_orfs:
        return [], warnings
    raw = table.raw
    if mapping.header_row >= len(raw):
        return [], [f"{table.name}: header_row {mapping.header_row} fora da tabela"]
    header = [str(h).strip() if pd.notna(h) else f"col{i}"
              for i, h in enumerate(raw.iloc[mapping.header_row].tolist())]
    body = raw.iloc[mapping.header_row + 1:].copy()
    body.columns = header
    body = body.loc[:, ~pd.Index(header).duplicated()]
    lookup = {_norm_col(c): c for c in body.columns}

    colmap: dict[str, str] = {}
    for fld, col in mapping.column_map.items():
        if fld not in ORF_FIELDS and fld != COORD_STRING and fld not in SUPPORT_FIELDS:
            warnings.append(f"{table.name}: campo desconhecido '{fld}' ignorado")
            continue
        real = col if col in body.columns else lookup.get(_norm_col(col))
        if real is None:
            warnings.append(f"{table.name}: coluna '{col}' (para {fld}) não existe; ignorada")
            continue
        colmap[fld] = real

    if mapping.row_filter:
        for col, val in mapping.row_filter.items():
            real = col if col in body.columns else lookup.get(_norm_col(col))
            if real is not None:
                body = body[body[real].astype(str).str.strip() == str(val).strip()]

    records = []
    for _, row in body.iterrows():
        rec: dict = {}
        for fld, col in colmap.items():
            v = row[col]
            if pd.isna(v) or str(v).strip() == "":
                continue
            if fld in SUPPORT_FIELDS:
                if str(v).strip().lower() not in NEGATIVE:
                    rec.setdefault("_row_evidence", []).append(SUPPORT_FIELDS[fld])
                continue
            if fld == COORD_STRING:
                for k, cv in parse_coord_string(v).items():
                    rec.setdefault(k, cv)
            else:
                rec[fld] = str(v).strip()
        if not rec:
            continue
        for fld, val in mapping.constants.items():
            if fld in ORF_FIELDS:
                rec.setdefault(fld, val)
        rec["_source"] = table.name
        records.append(rec)
    return records, warnings


def text_orf_records(px: PaperExtraction) -> list[dict]:
    out = []
    for o in px.text_orfs:
        d = {k: v for k, v in o.model_dump().items()
             if k in ORF_FIELDS and v not in (None, "")}
        if o.associated_mirna and "original_orf_name" not in d:
            d["original_orf_name"] = f"{o.associated_mirna}-encoded peptide"
        if o.associated_mirna:
            d["_associated_mirna"] = o.associated_mirna
        d["_source"] = "texto"
        d["_evidence"] = [e.model_dump() for e in o.evidence]
        out.append({k: (str(v) if not isinstance(v, (list, dict)) else v) for k, v in d.items()})
    return out


def extract_article(art: Article, llm: LLM, max_chars: int = 400_000) -> ArticleExtraction:
    px = extract_paper(art, llm, max_chars=max_chars)
    res = ArticleExtraction(paper=px)
    summary = paper_summary(px, art)
    for table in art.tables:
        try:
            mp = map_table(table, summary, llm, art.artigo)
        except Exception as exc:
            res.warnings.append(f"{table.name}: falha no mapeamento ({exc})")
            continue
        res.mappings[table.name] = mp
        recs, warns = apply_mapping(table, mp)
        res.records.extend(recs)
        res.warnings.extend(warns)
    res.records.extend(text_orf_records(px))
    return res
