#!/usr/bin/env python3
"""
generate_keys.py
================
Importa as planilhas de curadoria (Manual e IA) e gera os CSVs que o site lê.

USO
---
1. Coloque na pasta `planilhas/` (nomes sem diferenciar maiúsculas):
       manual.xlsx  (ou .csv)
       ia.xlsx      (ou .csv)
       metricas.xlsx (opcional)
       artigos.csv   (tabela de artigos: nome, espécie e DOI, como aparecem nas planilhas)
2. Rode `python scripts/generate_keys.py` (ou `npm run importar`).
   No GitHub, o workflow de deploy roda isso sozinho antes do build.

Saída: public/data/manual.csv, ia.csv, artigos.csv e metricas.csv

O QUE O SCRIPT FAZ
------------------
- Identifica o artigo de cada linha pela espécie (coluna `species`), usando a
  coluna `reconhece_especie` de planilhas/artigos.csv. A espécie é usada antes do
  DOI porque, na planilha manual, o DOI pode ter sido incrementado pelo
  "arrastar" do Excel. Se uma espécie tiver mais de um artigo, o DOI desempata.
- Padroniza `species` e `DOI` a partir do artigo e guarda os valores digitados
  em `species_planilha` e `DOI_planilha` quando forem diferentes.
- Não acrescenta informação que não esteja nas planilhas: as colunas derivadas
  abaixo apenas padronizam valores já preenchidos, e as originais são mantidas.
- Cria colunas derivadas para consulta e filtros:
    orf_type  : uORF, dORF, lncORF, ncORF, uoORF, doORF, iORF, novo (ou combinações)
    evidence  : Ribo-seq, MS, Ribo-seq + MS (de evidence_per_orf ou, se ele não
                indicar o tipo, de original_evidence)
    tissue    : tecido padronizado em inglês (leaf, seedling, root...), a partir
                de tissue_or_cell, para comparar "folha" com "leaf"
- Remove linhas sem nenhum identificador do ORF (ID, sequência ou coordenada).
- Gera a chave de pareamento: artigo + original_orf_id. Sem ID, usa
  transcrito + Start_orf + End_orf. Chaves repetidas recebem sufixo para não
  perder linhas. Para artigos em que Manual e IA usam IDs diferentes, a coluna
  `chave` de artigos.csv pode ser "transcrito+sequencia" (transcript_id +
  aa_orf_sequence).
- Mostra um resumo do pareamento Manual x IA por artigo.
"""

import argparse
import csv
import os
import re
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_INPUT_DIR = os.path.join(ROOT, "planilhas")
DEFAULT_OUTPUT_DIR = os.path.join(ROOT, "public", "data")
EXTENSIONS = (".xlsx", ".xlsm", ".xls", ".csv")
NA_VALUES = {"", "NA", "N/A", "NULL", "NONE", "NAN"}
PREFERRED_SHEETS = ("tabela_completa", "dados", "data", "manual", "ia")

# Ordem das colunas no CSV final (as que não existirem são ignoradas;
# colunas extras da planilha vão para o fim).
COLUMN_ORDER = [
    "chave", "artigo", "species", "orf_type", "evidence", "tissue",
    "original_orf_id", "original_orf_name", "original_orf_type",
    "transcript_id", "gene_id", "gene_name",
    "Chr", "Strand", "Start_orf", "End_orf", "Start_gene", "End_gene", "coord_system",
    "orf_lenght", "aa_lenght", "start_codon", "aa_orf_sequence", "nt_orf_sequence",
    "evidence_per_orf", "original_evidence", "tissue_or_cell", "condition",
    "associated_peptide_id", "signal_peptide", "conservation", "functional_information",
    "gene_lenght", "original_genome_version", "data_source", "DOI",
    "species_planilha", "DOI_planilha", "Responsável",
]
INT_COLS = ("Start_orf", "End_orf", "Start_gene", "End_gene", "orf_lenght", "aa_lenght",
            "gene_lenght", "Start", "End")


# ---------------------------------------------------------------- utilidades
def is_missing(val) -> bool:
    if val is None:
        return True
    if isinstance(val, float) and pd.isna(val):
        return True
    return str(val).strip().upper() in NA_VALUES


def clean(val) -> str:
    return "" if is_missing(val) else str(val).strip()


def norm_int(val) -> str:
    s = clean(val).replace(",", "")
    if not s:
        return ""
    try:
        f = float(s)
        return str(int(f)) if f.is_integer() else s
    except ValueError:
        return s


def norm_doi(val) -> str:
    s = clean(val).lower()
    s = re.sub(r"^(https?://)?(dx\.)?doi\.org/", "", s)
    return s.removeprefix("doi:").strip()


def find_input(input_dir: str, base_name: str):
    if not os.path.isdir(input_dir):
        return None
    for ext in EXTENSIONS:
        for fname in sorted(os.listdir(input_dir)):
            if fname.startswith("~$"):  # arquivo temporário do Excel aberto
                continue
            if fname.lower() == base_name + ext:
                return os.path.join(input_dir, fname)
    return None


def read_table(filepath: str) -> pd.DataFrame:
    if filepath.lower().endswith(".csv"):
        # Aceita vírgula, ponto e vírgula ou tab e as codificações comuns do Excel
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                return pd.read_csv(filepath, dtype=str, keep_default_na=False,
                                   sep=None, engine="python", encoding=enc)
            except UnicodeDecodeError:
                continue
    sheets = pd.ExcelFile(filepath).sheet_names
    sheet = next((s for s in sheets if s.strip().lower() in PREFERRED_SHEETS), sheets[0])
    if len(sheets) > 1:
        print(f"    [*] Planilha com {len(sheets)} abas; usando a aba '{sheet}'.")
    return pd.read_excel(filepath, sheet_name=sheet, dtype=str, keep_default_na=False)


def rel(path: str) -> str:
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


# ---------------------------------------------------------------- artigos
def load_articles(path):
    if not path or not os.path.exists(path):
        return []
    arts = []
    with open(path, encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            row = {k.strip(): (v or "").strip() for k, v in row.items() if k}
            if not row.get("artigo"):
                continue
            pat = row.get("reconhece_especie") or row.get("especie", "")
            row["_re"] = re.compile(pat, re.IGNORECASE) if pat else None
            row["_doi"] = norm_doi(row.get("doi"))
            arts.append(row)
    return arts


def match_article(species: str, doi: str, articles):
    doi_n = norm_doi(doi)
    by_species = [a for a in articles if a["_re"] and species and a["_re"].search(species)]
    if len(by_species) == 1:
        return by_species[0]
    pool = by_species or articles
    by_doi = [a for a in pool if a["_doi"] and a["_doi"] == doi_n]
    if by_doi:
        return by_doi[0]
    return by_species[0] if by_species else None


# ---------------------------------------------------------------- derivadas
ORF_TOKENS = [
    (r"lnc", "lncORF"),
    (r"overlap[_ ]?uorf", "uoORF"),
    (r"overlap[_ ]?dorf", "doORF"),
    (r"\buorf", "uORF"),
    (r"\bdorf", "dORF"),
    (r"internal|\biorf", "iORF"),
    (r"ncorf", "ncORF"),
    (r"novel", "novo"),
]


def std_orf_type(val: str) -> str:
    s = clean(val)
    if not s:
        return ""
    s = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", s)  # remove [D], [S1A_uORFs], (CiPS ...)
    found = []
    for part in re.split(r"[;|/,]", s):
        p = part.strip().lower()
        if not p:
            continue
        for pat, label in ORF_TOKENS:
            if re.search(pat, p):
                if label not in found:
                    found.append(label)
                break
    return " / ".join(found) if found else clean(val)


def classify_evidence(s: str) -> str:
    s = clean(s).lower()
    if not s:
        return ""
    ribo = bool(re.search(r"ribo|cips|footprint|periodicity", s))
    ms = bool(re.search(r"\bms\b|maxquant|proteome discoverer|^pd_|lc-ms|mass spec|espectrometria", s))
    if ribo and ms:
        return "Ribo-seq + MS"
    if ribo:
        return "Ribo-seq"
    if ms:
        return "MS"
    return "Outra"


def std_evidence(per_orf: str, original: str) -> str:
    # evidence_per_orf às vezes guarda valores (ex.: FPKM por condição) em vez do tipo
    # de evidência; nesse caso o tipo vem de original_evidence.
    ev = classify_evidence(per_orf)
    if ev in ("", "Outra"):
        ev = classify_evidence(original) or ev
    return ev


# Tecido padronizado (em inglês, como na curadoria manual), para comparar
# "folha" com "leaf". Ordem importa: o primeiro termo encontrado vence.
TISSUE_TOKENS = [
    (r"pl[aâ]ntula|seedling", "seedling"),
    (r"folha|leaf|leaves|foliar", "leaf"),
    (r"raiz|ra[ií]zes|root", "root"),
    (r"n[oó]dulo|nodule", "nodule"),
    (r"flor\b|flores|flower|inflorescen", "flower"),
    (r"fruto|fruit", "fruit"),
    (r"semente|seed\b|seeds|grain|gr[aã]o", "seed"),
    (r"caule|stem", "stem"),
    (r"pólen|polen|pollen", "pollen"),
    (r"endosperm", "endosperm"),
    (r"embri[aã]o|embryo", "embryo"),
    (r"calo\b|callus", "callus"),
    (r"suspens[aã]o celular|cell suspension|cell culture", "cell culture"),
]


def std_tissue(val: str) -> str:
    s = clean(val)
    if not s:
        return ""
    found = []
    for part in re.split(r"[;|/,]", s.lower()):
        for pat, label in TISSUE_TOKENS:
            if re.search(pat, part):
                if label not in found:
                    found.append(label)
                break
    return " / ".join(sorted(found)) if found else s


KEY_RULES = ("original_orf_id", "transcrito+sequencia")


def build_key(row, rule: str = "original_orf_id") -> str:
    art = row["artigo"] or "sem_artigo"
    if rule == "transcrito+sequencia":
        # Para artigos em que Manual e IA usam IDs ou sistemas de coordenadas diferentes:
        # o mesmo sORF tem o mesmo transcrito e o mesmo peptídeo nos dois lados.
        tx = clean(row.get("transcript_id")) or clean(row.get("original_orf_name")).split(":")[0]
        seq = clean(row.get("aa_orf_sequence")).upper().rstrip("*")
        if tx and seq:
            return f"{art}|{tx}|{seq}"
    oid = clean(row.get("original_orf_id"))
    if oid:
        return f"{art}|{oid}"
    tx = clean(row.get("transcript_id")) or clean(row.get("original_orf_name")).split(":")[0]
    start = norm_int(row.get("Start_orf", row.get("Start")))
    end = norm_int(row.get("End_orf", row.get("End")))
    if start and end:
        return f"{art}|{tx or clean(row.get('Chr'))}:{start}-{end}"
    seq = clean(row.get("aa_orf_sequence")).upper().rstrip("*")
    return f"{art}|seq:{seq}" if seq else f"{art}|linha_{row.name}"


def dedupe_keys(df: pd.DataFrame) -> int:
    dup = df["chave"].duplicated(keep=False)
    n = int(dup.sum())
    if n:
        df.loc[dup, "chave"] = df.loc[dup, "chave"] + "#" + (df[dup].groupby("chave").cumcount() + 1).astype(str)
    return n


# ---------------------------------------------------------------- processamento
def process_file(filepath, output_csv, articles, label):
    print(f"[*] Lendo {label}: {rel(filepath)}")
    df = read_table(filepath)
    df.columns = [str(c).strip() for c in df.columns]
    df = df.loc[:, [c for c in df.columns if c and not c.startswith("Unnamed")]]
    df = df.apply(lambda s: s.map(clean))

    id_cols = [c for c in ("original_orf_id", "original_orf_name", "aa_orf_sequence", "nt_orf_sequence",
                           "Start_orf", "transcript_id", "Start") if c in df.columns]
    empty = df[id_cols].eq("").all(axis=1) if id_cols else pd.Series(False, index=df.index)
    if empty.any():
        print(f"    [!] {int(empty.sum())} linhas sem nenhum identificador do ORF foram ignoradas.")
    df = df[~empty].reset_index(drop=True)

    for col in INT_COLS:
        if col in df.columns:
            df[col] = df[col].map(norm_int)

    # Artigo, espécie e DOI padronizados
    if "species" not in df.columns:
        df["species"] = ""
    if "DOI" not in df.columns:
        df["DOI"] = ""
    sp_raw, doi_raw = df["species"].copy(), df["DOI"].copy()
    arts = [match_article(s, d, articles) for s, d in zip(sp_raw, doi_raw)]
    if "artigo" in df.columns and df["artigo"].ne("").any():
        df["artigo"] = [a["artigo"] if a else old for a, old in zip(arts, df["artigo"])]
    else:
        df["artigo"] = [a["artigo"] if a else (s or "Sem artigo") for a, s in zip(arts, sp_raw)]
    df["species"] = [a["especie"] if a else s for a, s in zip(arts, sp_raw)]
    df["DOI"] = [a["doi"] if a else norm_doi(d) for a, d in zip(arts, doi_raw)]
    sp_diff = sp_raw.ne(df["species"])
    doi_diff = doi_raw.map(norm_doi).ne(df["DOI"].map(norm_doi))
    if sp_diff.any():
        df["species_planilha"] = sp_raw.where(sp_diff, "")
    if doi_diff.any():
        df["DOI_planilha"] = doi_raw.where(doi_diff, "")
        print(f"    [!] {int(doi_diff.sum())} linhas com DOI diferente do DOI do artigo (valor original em DOI_planilha).")
    unmatched = sum(a is None for a in arts)
    if articles and unmatched:
        print(f"    [!] {unmatched} linhas sem artigo reconhecido em planilhas/artigos.csv.")

    # Colunas derivadas
    if "original_orf_type" in df.columns:
        df["orf_type"] = df["original_orf_type"].map(std_orf_type)
    if "tissue_or_cell" in df.columns:
        df["tissue"] = df["tissue_or_cell"].map(std_tissue)
    if "evidence_per_orf" in df.columns or "original_evidence" in df.columns:
        df["evidence"] = [std_evidence(p, o) for p, o in zip(df.get("evidence_per_orf", [""] * len(df)),
                                                             df.get("original_evidence", [""] * len(df)))]

    rules = {a["artigo"]: (a.get("chave") or "original_orf_id").strip() for a in articles}
    for art, rule in rules.items():
        if rule not in KEY_RULES:
            print(f"    [!] Regra de chave '{rule}' desconhecida para {art}; usando original_orf_id.")
            rules[art] = "original_orf_id"
    df["chave"] = df.apply(lambda r: build_key(r, rules.get(r["artigo"], "original_orf_id")), axis=1)
    n_dup = dedupe_keys(df)
    if n_dup:
        print(f"    [!] {n_dup} linhas com chave repetida receberam sufixo #n.")

    cols = [c for c in COLUMN_ORDER if c in df.columns] + [c for c in df.columns if c not in COLUMN_ORDER]
    df = df[cols].replace("", "NA")

    os.makedirs(os.path.dirname(os.path.abspath(output_csv)), exist_ok=True)
    df.to_csv(output_csv, index=False, encoding="utf-8")
    size = os.path.getsize(output_csv) / 1e6
    print(f"[+] {len(df)} registros salvos em {rel(output_csv)} ({size:.1f} MB)")
    for art, n in df["artigo"].value_counts().sort_index().items():
        print(f"      {art}: {n}")
    return df


def process_metrics(filepath, output_csv):
    print(f"[*] Lendo métricas: {rel(filepath)}")
    df = read_table(filepath)
    df.columns = [str(c).strip() for c in df.columns]
    df.to_csv(output_csv, index=False, encoding="utf-8")
    print(f"[+] {len(df)} linhas de métricas salvas em {rel(output_csv)}")


def report(manual, ia):
    print("\n=== Pareamento Manual x IA ===")
    base = lambda s: s.str.replace(r"#\d+$", "", regex=True)
    km, ki = set(base(manual["chave"])), set(base(ia["chave"]))
    print(f"Total: manual={len(km)} ia={len(ki)} em comum={len(km & ki)}")
    for art in sorted(set(manual["artigo"]) | set(ia["artigo"])):
        m = set(base(manual.loc[manual["artigo"] == art, "chave"]))
        i = set(base(ia.loc[ia["artigo"] == art, "chave"]))
        print(f"  {art:24} manual={len(m):6} ia={len(i):6} em comum={len(m & i):6}"
              f" só manual={len(m - i):6} só IA={len(i - m):6}")


def main() -> int:
    p = argparse.ArgumentParser(description="Importa as planilhas Manual e IA e gera os CSVs do site.")
    p.add_argument("--input-manual")
    p.add_argument("--input-ia")
    p.add_argument("--input-metricas")
    p.add_argument("--artigos", help="Tabela de artigos (padrão: planilhas/artigos.csv)")
    p.add_argument("--input-dir", default=DEFAULT_INPUT_DIR)
    p.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    args = p.parse_args()

    manual_in = args.input_manual or find_input(args.input_dir, "manual")
    ia_in = args.input_ia or find_input(args.input_dir, "ia")
    met_in = args.input_metricas or find_input(args.input_dir, "metricas")
    articles = load_articles(args.artigos or os.path.join(args.input_dir, "artigos.csv"))
    if articles:
        print(f"[*] {len(articles)} artigos carregados de artigos.csv")

    if not manual_in and not ia_in:
        print(f"Nenhuma planilha encontrada em {rel(args.input_dir)}/ (esperado manual.xlsx e ia.xlsx).")
        print("Os CSVs atuais de public/data foram mantidos.")
        return 0

    manual = process_file(manual_in, os.path.join(args.output_dir, "manual.csv"), articles, "Manual") if manual_in else None
    ia = process_file(ia_in, os.path.join(args.output_dir, "ia.csv"), articles, "IA") if ia_in else None
    art_in = args.artigos or os.path.join(args.input_dir, "artigos.csv")
    if os.path.exists(art_in):
        cols = ["artigo", "especie", "doi", "compara_coordenadas"]
        pd.read_csv(art_in, dtype=str, keep_default_na=False).reindex(columns=cols).fillna("") \
            .to_csv(os.path.join(args.output_dir, "artigos.csv"), index=False, encoding="utf-8")
    if met_in:
        process_metrics(met_in, os.path.join(args.output_dir, "metricas.csv"))
    if manual is not None and ia is not None:
        report(manual, ia)
    return 0


if __name__ == "__main__":
    sys.exit(main())
