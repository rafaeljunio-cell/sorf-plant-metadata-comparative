"""Testes offline (sem API): um artigo sintético com tabela suplementar em xlsx."""

from argparse import Namespace
from pathlib import Path

import pandas as pd
import pytest

from sorf_pipeline import export
from sorf_pipeline.bio import translate
from sorf_pipeline.cli import process_article
from sorf_pipeline.extract import apply_mapping, parse_coord_string
from sorf_pipeline.ingest import Table
from sorf_pipeline.llm import FakeLLM, inline_refs
from sorf_pipeline.normalize import Vocab, normalize_record
from sorf_pipeline.schema import OUTPUT_COLUMNS, TableMapping, PaperExtraction
from sorf_pipeline.validate import QuoteChecker, check_record

NT_OK = "ATGGCTTCAAAGTGA"          # M A S K *
NT_CTG = "CTGAAACCCTAG"            # near-cognate -> M K P


def test_translate():
    assert translate(NT_OK) == "MASK"
    assert translate(NT_CTG) == "MKP"


@pytest.mark.parametrize("s,exp", [
    ("Chr1:1000-1200(+)", ("1", "1000", "1200", "+")),
    ("chr5:1,000..1,200:-", ("5", "1000", "1200", "-")),
    ("3_500_700_+", ("3", "500", "700", "+")),
    ("Chr2 100-200", ("2", "100", "200", None)),
])
def test_parse_coord(s, exp):
    d = parse_coord_string(s)
    chr_ = d["Chr"].lower().removeprefix("chr")
    assert (chr_, d["Start"], d["End"], d.get("Strand")) == exp


def test_vocab():
    v = Vocab.load()
    assert v.map_orf_type("upstream ORF") == "uORF"
    assert v.map_orf_type("5'UTR") == "uORF"
    assert v.map_orf_type("pri-miR165a ORF") == "pri-miRNA-ORF"
    assert v.map_orf_type("intergenic_lncRNA") == "lncRNA-ORF"
    assert v.map_orf_type("xyz") is None
    ev, level = v.map_evidence("Ribo-seq (RiboTaper) + LC-MS/MS")
    assert ev == "MS; Ribo-seq" and level == 2


def test_validation_catches_bad_translation():
    v = Vocab.load()
    r = normalize_record({"nt_orf_sequence": NT_OK, "aa_orf_sequence": "MAXK"}, v, set())
    assert "traducao_diverge" in [f["codigo"] for f in check_record(r)]
    r = normalize_record({"nt_orf_sequence": NT_OK, "aa_orf_sequence": "MASK",
                          "Chr": "chr1", "Start": "100", "End": "114", "Strand": "+"}, v, set())
    assert check_record(r) == []
    assert r["Chr"] == "1" and r["aa_orf_length"] == "4" and r["start_codon"] == "ATG"


def test_quote_checker():
    qc = QuoteChecker("We identified 1,234 sORFs using Ribo-\nseq in Arabidopsis roots (TAIR10).")
    assert qc.found("identified 1,234 sORFs using Ribo-seq")
    assert not qc.found("we used mass spectrometry in leaves")


def test_inline_refs_has_no_refs():
    s = str(inline_refs(PaperExtraction.model_json_schema()))
    assert "$ref" not in s


def test_apply_mapping_header_offset_and_missing_column():
    raw = pd.DataFrame([
        ["Supplementary Table S1. uORFs identified", None, None],
        ["ORF ID", "Location", "Peptide"],
        ["u1", "Chr1:100-114(+)", "MASK"],
        ["u2", "Chr2:200-211(-)", "MKP"],
    ])
    mp = TableMapping(contains_orfs=True, header_row=1,
                      column_map={"original_orf_id": "orf id", "coord_string": "Location",
                                  "aa_orf_sequence": "Peptide", "gene_id": "Gene"},
                      constants={"original_orf_type": "uORF"})
    recs, warns = apply_mapping(Table("t.xlsx::S1", raw), mp)
    assert len(recs) == 2
    assert recs[0]["Chr"] == "1" and recs[1]["Strand"] == "-"
    assert recs[0]["original_orf_type"] == "uORF"
    assert any("Gene" in w for w in warns)


# ---------------------------------------------------------------- ponta a ponta
PAPER_TEXT = """Title: A miPEP regulates root growth in Arabidopsis thaliana
We identified upstream ORFs using ribosome profiling (Ribo-seq) of roots.
Coordinates refer to the TAIR10 assembly. Data are available at GEO GSE000001.
miPEP165a (MASK) was detected by LC-MS/MS and synthetic peptide treatment increased root length.
"""


@pytest.fixture
def article(tmp_path: Path) -> Path:
    a = tmp_path / "articles" / "P9"
    (a / "supplementary").mkdir(parents=True)
    (a / "paper.txt").write_text(PAPER_TEXT)
    (a / "meta.yaml").write_text("artigo: P9\nDOI: 10.1234/teste.2026\nspecies: Arabidopsis thaliana\n")
    df = pd.DataFrame([
        ["Table S1 Translated uORFs", None, None, None],
        ["ID", "Position", "nt", "aa"],
        ["u1", "Chr1:100-114(+)", NT_OK, "MASK"],
        ["u2", "Chr3:500-511(-)", NT_CTG, "MKP"],
        ["u3", "Chr4:900-914(+)", NT_OK, "MAAK"],       # erro proposital
    ])
    with pd.ExcelWriter(a / "supplementary" / "S1.xlsx") as w:
        df.to_excel(w, sheet_name="uORFs", header=False, index=False)
        pd.DataFrame([["GO term", "p"], ["GO:1", "0.01"]]).to_excel(w, sheet_name="GO", header=False, index=False)
    return a


def fake_llm(tmp_path):
    paper = {
        "paper": {
            "DOI": "10.1234/teste.2026",
            "paper_title": "A miPEP regulates root growth in Arabidopsis thaliana",
            "species": "Arabidopsis thaliana", "original_genome_version": "TAIR10",
            "original_evidence": "ribosome profiling (Ribo-seq) of roots",
            "evidence_methods": ["Ribo-seq"], "tissue_or_cell": "root", "data_source": "GSE000001",
            "evidence": [
                {"field": "original_genome_version", "quote": "Coordinates refer to the TAIR10 assembly."},
                {"field": "data_source", "quote": "deposited in ArrayExpress E-MTAB-9"},  # inventado
            ],
        },
        "text_orfs": [{
            "original_orf_name": "miPEP165a", "associated_mirna": "pri-miR165a",
            "aa_orf_sequence": "MASK", "original_evidence": "LC-MS/MS; synthetic peptide treatment",
            "functional_information": "increased root length",
            "evidence": [{"field": "aa_orf_sequence", "quote": "miPEP165a (MASK) was detected by LC-MS/MS"}],
        }],
    }
    orf_map = {"contains_orfs": True, "header_row": 1,
               "column_map": {"original_orf_id": "ID", "coord_string": "Position",
                              "nt_orf_sequence": "nt", "aa_orf_sequence": "aa"},
               "constants": {"original_orf_type": "uORF"}}
    return FakeLLM({"paper:": paper, "table:P9:S1.xlsx::uORFs": orf_map,
                    "table:P9:S1.xlsx::GO": {"contains_orfs": False}}, cache_dir=tmp_path / "cache")


def test_end_to_end(article, tmp_path):
    args = Namespace(max_chars=100000, online=False, max_aa=100, max_genome_checks=0, out=str(tmp_path / "out"))
    llm = fake_llm(tmp_path)
    res = process_article(article, llm, None, Vocab.load(), args, set())
    df = export.to_frame(res["records"])
    assert list(df.columns) == OUTPUT_COLUMNS
    assert len(df) == 4                                   # 3 da tabela + 1 do texto
    u1 = df[df["original_orf_id"] == "u1"].iloc[0]
    assert u1["chave"] == "P9_1_100_114_+"
    assert u1["orf_type"] == "uORF" and u1["evidence"] == "Ribo-seq"
    assert u1["DOI"] == "10.1234/teste.2026" and u1["original_genome_version"] == "TAIR10"
    mip = df[df["original_orf_name"] == "miPEP165a"].iloc[0]
    assert mip["orf_type"] == "pri-miRNA-ORF"
    assert mip["evidence"] == "Functional assay; MS"     # evidência própria, não a do artigo

    qc = {q["chave"]: q for q in res["qc"]}
    assert qc["P9_4_900_914_+"]["status"] == "erro"
    assert "traducao_diverge" in qc["P9_4_900_914_+"]["flags"]
    assert qc["P9_1_100_114_+"]["status"] == "ok"
    assert any(f["codigo"] == "trecho_nao_encontrado" for f in res["paper_flags"])
    assert (Path(args.out) / "P9" / "extracao.json").exists()

    # segunda rodada sai do cache, sem chamar a "API"
    n = len(llm.calls)
    process_article(article, llm, None, Vocab.load(), args, set())
    assert len(llm.calls) == n


def test_ms_support_column_is_per_row():
    raw = pd.DataFrame([["ID", "aa", "# unique peptides"], ["a", "MASK", "2"], ["b", "MKP", "0"]])
    mp = TableMapping(contains_orfs=True, column_map={"original_orf_id": "ID", "aa_orf_sequence": "aa",
                                                      "ms_support": "# unique peptides"},
                      constants={"original_evidence": "Ribo-seq"})
    recs, _ = apply_mapping(Table("t", raw), mp)
    v = Vocab.load()
    evs = [normalize_record(r, v, set())["evidence"] for r in recs]
    assert evs == ["MS; Ribo-seq", "Ribo-seq"]


def test_publish_replaces_only_processed_articles(tmp_path):
    target = tmp_path / "ia.csv"
    old = pd.DataFrame([{c: "NA" for c in OUTPUT_COLUMNS} | {"artigo": a, "chave": a} for a in ("P1", "P9")])
    old.to_csv(target, index=False)
    new = pd.DataFrame([{c: "NA" for c in OUTPUT_COLUMNS} | {"artigo": "P9", "chave": "novo"}])
    out = export.publish(new, target)
    assert sorted(out["chave"]) == ["P1", "novo"]


def test_anthropic_payload_and_parse(monkeypatch, tmp_path):
    from sorf_pipeline import llm as L

    sent = {}

    class Resp:
        status_code = 200
        headers = {}
        def json(self):
            return {"content": [{"type": "tool_use", "name": "salvar_resultado",
                                 "input": {"contains_orfs": False}}],
                    "usage": {"input_tokens": 10, "output_tokens": 5}}

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, headers=headers, payload=json)
        return Resp()

    monkeypatch.setattr(L.requests, "post", fake_post)
    m = L.AnthropicLLM("claude-sonnet-5-5", api_key="k", cache_dir=tmp_path)
    out = m.structured("table:x", "sys", "user", TableMapping)
    assert out.contains_orfs is False
    assert sent["payload"]["tool_choice"] == {"type": "tool", "name": "salvar_resultado"}
    assert "$ref" not in str(sent["payload"]["tools"][0]["input_schema"])
    assert m.usage["input_tokens"] == 10


def test_auto_provider_prefers_anthropic_then_gemini(monkeypatch):
    from sorf_pipeline.llm import pick_provider, make_llm
    for k in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "LLM_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(RuntimeError):
        pick_provider("auto")
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    assert pick_provider("auto") == "gemini"
    assert make_llm("auto", None, None).model == "gemini-3.8-flash"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    assert pick_provider(None) == "anthropic"
    assert pick_provider("gemini") == "gemini"


def test_gemini_payload_and_parse(monkeypatch, tmp_path):
    from sorf_pipeline import llm as L
    sent = {}

    class Resp:
        status_code = 200
        headers = {}
        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": '```json\n{"contains_orfs": true, "header_row": 2}\n```'}]}}],
                    "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 3}}

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, headers=headers, payload=json)
        return Resp()

    monkeypatch.setattr(L.requests, "post", fake_post)
    m = L.GeminiLLM("gemini-2.5-flash", api_key="k", cache_dir=tmp_path)
    out = m.structured("table:x", "sys", "user", TableMapping)
    assert out.contains_orfs and out.header_row == 2
    assert sent["url"].endswith("models/gemini-2.5-flash:generateContent")
    assert sent["headers"]["x-goog-api-key"] == "k"
    assert sent["payload"]["generationConfig"]["responseMimeType"] == "application/json"
    assert m.usage["input_tokens"] == 7
