#!/usr/bin/env python3
"""
generate_keys.py
================
Importa as planilhas do braço Manual e do braço IA e gera os CSVs que o site lê.

USO MAIS SIMPLES (modo automático)
----------------------------------
1. Coloque as planilhas na pasta `planilhas/` na raiz do projeto:
       planilhas/manual.xlsx
       planilhas/ia.xlsx
       planilhas/metricas.xlsx   (opcional)
   Também aceita .xls ou .csv com esses mesmos nomes (maiúsculas não importam).
2. Rode:
       python scripts/generate_keys.py
   ou faça push para a main: o GitHub Actions roda o script sozinho antes do build.

Saída: public/data/manual.csv, public/data/ia.csv e public/data/metricas.csv

USO MANUAL (arquivos com outros nomes)
--------------------------------------
    python scripts/generate_keys.py --input-manual bruto.xlsx --input-ia busca.xlsx --output-dir public/data/

Regra da chave canônica:
- Prioridade 1: artigo_Chr_Start_End_Strand   (Chr sem prefixo "chr", strand como + ou -)
- Prioridade 2 (sem coordenadas): artigo_original_orf_id
- Prioridade 3: artigo_orf_id
- Se a mesma chave aparecer mais de uma vez no mesmo arquivo (ex.: mesmo sORF em
  transcritos diferentes), acrescenta-se o original_orf_id (ou transcript_id) para
  que nenhuma linha seja descartada no pareamento.
"""

import argparse
import os
import re
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_INPUT_DIR = os.path.join(ROOT, "planilhas")
DEFAULT_OUTPUT_DIR = os.path.join(ROOT, "public", "data")
EXTENSIONS = (".xlsx", ".xlsm", ".xls", ".csv")
NA_VALUES = {"", "NA", "N/A", "NULL", "NONE", "NAN"}
PREFERRED_SHEETS = ("tabela_completa", "dados", "data")


def is_missing(val) -> bool:
    return val is None or (isinstance(val, float) and pd.isna(val)) or str(val).strip().upper() in NA_VALUES


def clean(val) -> str:
    return "" if is_missing(val) else str(val).strip()


def find_input(input_dir: str, base_name: str):
    """Procura planilhas/<base_name>.(xlsx|xls|csv) sem diferenciar maiúsculas."""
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
        # Aceita CSV com vírgula, ponto e vírgula ou tab (Excel em português salva com ";")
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


def norm_chr(val) -> str:
    s = clean(val)
    return re.sub(r"^chr(omosome)?[_\s]*", "", s, flags=re.IGNORECASE)


def norm_strand(val) -> str:
    s = clean(val).lower()
    if s in ("+", "1", "+1", "plus", "forward", "fwd"):
        return "+"
    if s in ("-", "-1", "minus", "reverse", "rev"):
        return "-"
    return clean(val)


def norm_int(val) -> str:
    s = clean(val).replace(",", "")
    if not s:
        return ""
    try:
        f = float(s)
        return str(int(f)) if f.is_integer() else s
    except ValueError:
        return s


def build_chave(row) -> str:
    artigo = clean(row.get("artigo")) or "P1"
    chr_val = norm_chr(row.get("Chr"))
    start_val = norm_int(row.get("Start"))
    end_val = norm_int(row.get("End"))
    strand_val = norm_strand(row.get("Strand"))
    if chr_val and start_val and end_val and strand_val:
        return f"{artigo}_{chr_val}_{start_val}_{end_val}_{strand_val}"
    for col in ("original_orf_id", "orf_id"):
        v = clean(row.get(col))
        if v:
            return f"{artigo}_{v}"
    return f"{artigo}_row_{row.name}"


def dedupe_keys(df: pd.DataFrame) -> int:
    dup_mask = df["chave"].duplicated(keep=False)
    n = int(dup_mask.sum())
    if n == 0:
        return 0
    for idx in df.index[dup_mask]:
        extra = clean(df.at[idx, "original_orf_id"]) if "original_orf_id" in df.columns else ""
        if not extra and "transcript_id" in df.columns:
            extra = clean(df.at[idx, "transcript_id"])
        if extra:
            df.at[idx, "chave"] = f"{df.at[idx, 'chave']}__{extra}"
    # Qualquer duplicata que sobrar recebe um contador
    counts = df.groupby("chave").cumcount()
    still = df["chave"].duplicated(keep=False)
    df.loc[still, "chave"] = df.loc[still, "chave"] + "__" + (counts[still] + 1).astype(str)
    return n


def process_file(filepath: str, output_csv: str, default_artigo: str = "P1") -> pd.DataFrame:
    print(f"[*] Lendo: {os.path.relpath(filepath, ROOT)}")
    df = read_table(filepath)
    df.columns = [str(c).strip() for c in df.columns]
    df = df.loc[:, [c for c in df.columns if c and not c.startswith("Unnamed")]]
    df = df[~df.apply(lambda r: all(is_missing(v) for v in r), axis=1)].reset_index(drop=True)

    if "artigo" not in df.columns or df["artigo"].map(is_missing).all():
        if "source" in df.columns:
            print("    [*] Coluna 'artigo' ausente; usando a coluna 'source'.")
            df["artigo"] = df["source"].map(clean)
        else:
            print(f"    [!] Coluna 'artigo' ausente; usando '{default_artigo}'.")
            df["artigo"] = default_artigo
    df["artigo"] = df["artigo"].map(clean).replace("", default_artigo)

    for col in ("Start", "End", "aa_orf_length", "nt_transcript_length"):
        if col in df.columns:
            df[col] = df[col].map(norm_int)

    # Sempre recalcula a chave para os dois braços seguirem exatamente a mesma regra
    df["chave"] = df.apply(build_chave, axis=1)
    n_dup = dedupe_keys(df)
    if n_dup:
        print(f"    [!] {n_dup} linhas compartilhavam a mesma coordenada; chave estendida com original_orf_id.")

    cols = ["chave", "artigo"] + [c for c in df.columns if c not in ("chave", "artigo")]
    df = df[cols].apply(lambda s: s.map(lambda v: "NA" if is_missing(v) else str(v).strip()))

    os.makedirs(os.path.dirname(os.path.abspath(output_csv)), exist_ok=True)
    df.to_csv(output_csv, index=False, encoding="utf-8")
    print(f"[+] {len(df)} registros salvos em {os.path.relpath(output_csv, ROOT)}")
    return df


def process_metrics(filepath: str, output_csv: str) -> None:
    print(f"[*] Lendo métricas: {os.path.relpath(filepath, ROOT)}")
    df = read_table(filepath)
    df.columns = [str(c).strip() for c in df.columns]
    df.to_csv(output_csv, index=False, encoding="utf-8")
    print(f"[+] {len(df)} linhas de métricas salvas em {os.path.relpath(output_csv, ROOT)}")


def report(manual: pd.DataFrame, ia: pd.DataFrame) -> None:
    km, ki = set(manual["chave"]), set(ia["chave"])
    common = km & ki
    print("\n=== Resumo do pareamento ===")
    print(f"Manual: {len(km)} chaves | IA: {len(ki)} chaves | Em comum: {len(common)}")
    for art in sorted(set(manual["artigo"]) | set(ia["artigo"])):
        m = set(manual.loc[manual["artigo"] == art, "chave"])
        i = set(ia.loc[ia["artigo"] == art, "chave"])
        print(f"  {art}: manual={len(m)} ia={len(i)} em comum={len(m & i)}")
    if not common:
        print("[!] Nenhuma chave em comum: confira se Chr/Start/End/Strand e 'artigo' seguem o mesmo padrão nas duas planilhas.")


def main() -> int:
    p = argparse.ArgumentParser(description="Importa as planilhas Manual e IA e gera os CSVs do site.")
    p.add_argument("--input-manual", help="Arquivo do braço Manual (.xlsx, .xls ou .csv)")
    p.add_argument("--input-ia", help="Arquivo do braço IA (.xlsx, .xls ou .csv)")
    p.add_argument("--input-metricas", help="Arquivo de métricas (opcional)")
    p.add_argument("--input-dir", default=DEFAULT_INPUT_DIR, help="Pasta das planilhas (padrão: planilhas/)")
    p.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR, help="Pasta de saída (padrão: public/data)")
    args = p.parse_args()

    manual_in = args.input_manual or find_input(args.input_dir, "manual")
    ia_in = args.input_ia or find_input(args.input_dir, "ia")
    met_in = args.input_metricas or find_input(args.input_dir, "metricas")

    if not manual_in and not ia_in:
        print(f"Nenhuma planilha encontrada em {os.path.relpath(args.input_dir, ROOT)}/ (esperado manual.xlsx e ia.xlsx).")
        print("Os CSVs atuais de public/data foram mantidos.")
        return 0

    manual = process_file(manual_in, os.path.join(args.output_dir, "manual.csv")) if manual_in else None
    ia = process_file(ia_in, os.path.join(args.output_dir, "ia.csv")) if ia_in else None
    if met_in:
        process_metrics(met_in, os.path.join(args.output_dir, "metricas.csv"))
    if manual is not None and ia is not None:
        report(manual, ia)
    return 0


if __name__ == "__main__":
    sys.exit(main())
