from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import numpy as np
from fastembed import TextEmbedding

_SCRATCH_DIR = Path(
    r"C:\Users\Waqas\.gemini\antigravity\brain\ba229f46-3277-4188-b455-4bb49d1012ce\scratch"
)

TARGET_SECTIONS: tuple[str, ...] = (
    "4",
    "4AB",
    "7B",
    "9",
    "10",
    "11",
    "12",
    "13",
    "18",
    "20",
    "21",
    "39",
    "60",
    "61",
    "63",
    "82",
    "100BA",
    "111",
    "114",
    "116",
    "118",
    "137",
    "147",
    "149",
    "151",
    "153",
    "154A",
    "154B",
    "164",
    "165AB",
    "168",
    "169",
    "170",
    "174",
    "182",
    "182A",
    "223",
    "231AB",
    "235",
    "236",
    "236Y",
)

_FOOTNOTE_START_RE = re.compile(
    r"^\s*\d+\s*(?:"
    r"Inserted|Added|Substituted|Omitted|Re-?numbered|"
    r"The\s+(?:word|words|expression|figure|figures|brackets|full stop|semi-?colon|colon|proviso)|"
    r"New\s+(?:section|sub-?section|clause|rule|division|Schedule|Eleventh|Tenth|sub-?rule|paragraph)|"
    r"Sub-?(?:section|clause|rule|paragraph)|Clause|Section|Division|Para(?:graph)?|"
    r"Table\s+substituted|In\s+(?:section|sub-section|clause|Division|Part)"
    r")\b",
    re.I,
)

_PAGE_SEP_RE = re.compile(r"^\s*=====PAGE\s+\d+=====\s*$")
_RUNNING_HDR_RE = re.compile(
    r"^\s*(?:Chapter\s+[IVXLC]+.*_+|First\s+Schedule.*_+|Second\s+Schedule.*_+|"
    r"Tenth\s+Schedule.*_+|\.\.\s*|\d{1,4}\s*)$"
)
_SECTION_HDR_RE = re.compile(
    r"^\s*(?:\d+\[)*([0-9]{1,3}[A-Z]{0,2})\.\s+([A-Za-z][^.—-]{2,100}?)(?:\s*(?:\.|—|–|-)\s*|\s*$)"
)


def _strip_ito_pages_and_footnotes(lines: list[str], start_line: int = 2400, end_line: int | None = None) -> list[str]:
    """Removes page banners and historical amendment footnote blocks from ITO text."""
    end_idx = end_line if end_line is not None else len(lines)
    cleaned: list[str] = []
    in_footnote = False

    for raw in lines[start_line:end_idx]:
        if _PAGE_SEP_RE.match(raw):
            in_footnote = False
            continue
        if _RUNNING_HDR_RE.match(raw):
            continue
        if not in_footnote and _FOOTNOTE_START_RE.match(raw):
            in_footnote = True
            continue
        if in_footnote:
            continue
        # Strip inline footnote bracket markers like `1[` or `2]` without altering numbers
        norm = raw.strip()
        if norm:
            cleaned.append(norm)
    return cleaned


def _clean_legal_text(text: str) -> str:
    # Remove standalone footnote reference markers like ` 1[` or `2[154A.` -> `154A.`
    s = re.sub(r"(?<!\w)\d+\[", "", text)
    s = s.replace("]", "")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _split_chunk_text(text: str, max_chars: int = 1150, overlap_chars: int = 140) -> list[str]:
    if len(text) <= max_chars:
        return [text]

    paras = [p.strip() for p in re.split(r"(?=\(\d+[A-Z]?\)\s)", text) if p.strip()]
    chunks: list[str] = []
    cur = ""
    for p in paras:
        if len(p) > max_chars:
            if cur:
                chunks.append(cur.strip())
                cur = ""
            start = 0
            while start < len(p):
                piece = p[start: start + max_chars].strip()
                if piece:
                    chunks.append(piece)
                if start + max_chars >= len(p):
                    break
                start += max_chars - overlap_chars
        elif len(cur) + len(p) + 1 <= max_chars:
            cur = f"{cur}\n{p}".strip() if cur else p
        else:
            chunks.append(cur.strip())
            cur = p
    if cur:
        chunks.append(cur.strip())
    return chunks


def _extract_ito_body_chunks(ito_lines: list[str]) -> list[dict[str, Any]]:
    # Body chapters span from line 2500 until `THE FIRST SCHEDULE` (around line 27697)
    first_sched_line = next(
        (idx for idx, ln in enumerate(ito_lines) if idx > 20000 and "THE FIRST SCHEDULE" in ln),
        27697,
    )
    body_lines = _strip_ito_pages_and_footnotes(ito_lines, start_line=2500, end_line=first_sched_line)

    target_set = set(TARGET_SECTIONS)
    sections_found: dict[str, tuple[str, list[str]]] = {}
    current_sec: str | None = None
    current_title = ""
    current_buf: list[str] = []

    for ln in body_lines:
        # Check if line opens a numbered ITO section (`154A. Export of Services.—` or `4AB. ...` or `2[154A. ...`)
        m = _SECTION_HDR_RE.match(ln)
        if m:
            sec_num = m.group(1)
            if current_sec is not None and current_sec in target_set:
                existing_title, existing_lines = sections_found.get(current_sec, (current_title, []))
                sections_found[current_sec] = (existing_title, [*existing_lines, *current_buf])
            current_sec = sec_num if sec_num in target_set else None
            current_title = m.group(2).strip(" .—–-")
            current_buf = [ln] if current_sec else []
            continue

        # Special handling for 4AB which omits period after `4AB]` sometimes
        m_4ab = re.match(r"^\s*(?:\d+\[)*(4AB)[.\]]?\s+(Subject to this Ordinance.*)", ln)
        if m_4ab:
            if current_sec is not None and current_sec in target_set:
                existing_title, existing_lines = sections_found.get(current_sec, (current_title, []))
                sections_found[current_sec] = (existing_title, [*existing_lines, *current_buf])
            current_sec = "4AB"
            current_title = "Surcharge on Taxable Income above Rs 10 Million"
            current_buf = [ln]
            continue

        if current_sec is not None:
            current_buf.append(ln)

    if current_sec is not None and current_sec in target_set:
        existing_title, existing_lines = sections_found.get(current_sec, (current_title, []))
        sections_found[current_sec] = (existing_title, [*existing_lines, *current_buf])

    chunks: list[dict[str, Any]] = []
    for sec in TARGET_SECTIONS:
        if sec not in sections_found:
            continue
        title, raw_lines = sections_found[sec]
        full_text = _clean_legal_text("\n".join(raw_lines))
        parts = _split_chunk_text(full_text)
        total = len(parts)
        for i, part in enumerate(parts, start=1):
            suffix = f" (Part {i}/{total})" if total > 1 else ""
            chunks.append({
                "chunk_id": f"ITO-{sec}-{i:02d}",
                "section_number": sec,
                "citation_tag": f"[§{sec}]",
                "title": f"Section {sec}: {title}{suffix}",
                "source_doc": "Income Tax Ordinance, 2001 (Amended up to June 30, 2026)",
                "text": f"Section {sec} ({title}): {part}",
            })
    return chunks


def _extract_schedule_and_fa2026_chunks(ito_lines: list[str], fa_lines: list[str]) -> list[dict[str, Any]]:
    sched_start = next((idx for idx, ln in enumerate(ito_lines) if idx > 20000 and "THE FIRST SCHEDULE" in ln), 27697)
    sec_sched = next((idx for idx, ln in enumerate(ito_lines) if idx > sched_start and "THE SECOND SCHEDULE" in ln), 31860)
    tenth_start = next((idx for idx, ln in enumerate(ito_lines) if idx > sec_sched and "THE TENTH SCHEDULE" in ln), 43120)
    eleventh_start = next((idx for idx, ln in enumerate(ito_lines) if idx > tenth_start and "ELEVENTH SCHEDULE" in ln), 43508)

    sched_lines = _strip_ito_pages_and_footnotes(ito_lines, start_line=sched_start, end_line=sec_sched)
    sched_text = _clean_legal_text("\n".join(sched_lines))

    tenth_lines = _strip_ito_pages_and_footnotes(ito_lines, start_line=tenth_start, end_line=eleventh_start)
    tenth_text = _clean_legal_text("\n".join(tenth_lines))

    fa_clean_lines = [ln.strip() for ln in fa_lines if ln.strip() and not _PAGE_SEP_RE.match(ln)]
    fa_text = "\n".join(fa_clean_lines)

    chunks: list[dict[str, Any]] = []

    def _slice_between(source: str, start_pat: str, end_pat: str) -> str:
        m1 = re.search(start_pat, source, re.I)
        if not m1:
            return ""
        rest = source[m1.start():]
        m2 = re.search(end_pat, rest[20:], re.I) if end_pat else None
        return rest[: (20 + m2.start())].strip() if m2 else rest[:1600].strip()

    schedule_specs = [
        (
            "FS-DIV1-NONSAL",
            "First Sched. Pt I Div I",
            "[First Sched. Pt I Div I]",
            "First Schedule Part I Division I(1): Non-Salaried Individual & AOP Tax Slabs",
            "Income Tax Ordinance, 2001 (First Schedule, Part I, Div I)",
            _slice_between(sched_text, r"\(1\)\s*Subject to clause \(2\)", r"\(2\)\s*Where the income of an individual chargeable under the head"),
        ),
        (
            "FS-DIV1-SAL-TY2027",
            "First Sched. Pt I Div I(2)",
            "[First Sched. Pt I Div I(2)]",
            "First Schedule Part I Division I(2): Salaried Individual 8 Tax Slabs (Finance Act 2026 / TY2027)",
            "Finance Act, 2026 (Act XLIII of 2026) amending First Schedule Part I Div I(2)",
            _slice_between(fa_text, r"in Division I, in clause \(2\), for the Table", r"\(ii\) in Division IIB"),
        ),
        (
            "FS-DIVIA-POD",
            "First Sched. Pt III Div IA",
            "[First Sched. Pt III Div IA]",
            "First Schedule Part III Division IA: Profit on Debt WHT Rates (20% Bank / 15% Other, Sec 151 & Sec 7B)",
            "Income Tax Ordinance, 2001 (First Schedule, Part III, Div IA)",
            _slice_between(sched_text, r"Division IA\s*Profit on Debt", r"Division IB"),
        ),
        (
            "FS-DIVIII-153",
            "First Sched. Pt III Div III",
            "[First Sched. Pt III Div III]",
            "First Schedule Part III Division III: Section 153(1)(b) Service WHT Rates (15% Independent Professionals incl. Software Developers / 14% Other)",
            "Finance Act, 2026 amending First Schedule Part III Div III",
            _slice_between(fa_text, r"\(ii\) in Division III,", r"\(iii\) in Division IIIAA"),
        ),
        (
            "FS-DIVIIIAB-154B",
            "First Sched. Pt III Div IIIAB",
            "[First Sched. Pt III Div IIIAB]",
            "First Schedule Part III Division IIIAB: Section 154B Social Media Creator WHT Rate (5%)",
            "Finance Act, 2026 inserting First Schedule Part III Div IIIAB",
            _slice_between(sched_text, r"Division IIIAB\s*Withholding Tax on Revenues", r"Division IV\b"),
        ),
        (
            "FS-DIVIVA-154A",
            "First Sched. Pt III Div IVA",
            "[First Sched. Pt III Div IVA]",
            "First Schedule Part III Division IVA: Section 154A Export of Services Rates (0.25% PSEB IT/ITeS up to TY2029, 1% Other)",
            "Income Tax Ordinance, 2001 (First Schedule, Part III, Div IVA amended FA 2026)",
            _slice_between(sched_text, r"DIVISION IVA\s*Export of Services", r"Division V\b"),
        ),
        (
            "FS-DIVXXVII-236Y",
            "First Sched. Pt IV Div XXVII",
            "[First Sched. Pt IV Div XXVII]",
            "First Schedule Part IV Division XXVII: Section 236Y Foreign Card Remittance Advance Tax Rate (0.5% FA 2026)",
            "Income Tax Ordinance, 2001 (First Schedule, Part IV, Div XXVII amended FA 2026)",
            _slice_between(sched_text, r"DIVISION XXVII\s*Advance tax on amount remitted", r"2\. Life insurance"),
        ),
        (
            "TENTH-RULE1",
            "Tenth Sched. Rule 1",
            "[Tenth Sched. Rule 1]",
            "Tenth Schedule Rule 1: Non-ATL +100% Rate Doubling Rule (Sec 100BA)",
            "Income Tax Ordinance, 2001 (Tenth Schedule, Rule 1)",
            _slice_between(tenth_text, r"1\.\s*Rate of deduction or collection of tax", r"2\.\s*Persons not required"),
        ),
        (
            "TENTH-RULE10",
            "Tenth Sched. Rule 10",
            "[Tenth Sched. Rule 10]",
            "Tenth Schedule Rule 10: Non-ATL Rate Doubling Exemptions (Sec 149, 154A, 231AB, 235, 236)",
            "Income Tax Ordinance, 2001 (Tenth Schedule, Rule 10)",
            _slice_between(tenth_text, r"10\.\s*The provisions of this Schedule shall not apply", r"ELEVENTH SCHEDULE"),
        ),
        (
            "FA2026-4AB-182A",
            "FA2026 4AB & 182A",
            "[§4AB]",
            "Finance Act 2026 Amendments: Section 4AB Salaried Surcharge Abolished (0%) & Section 182A Late ATL Surcharge Rs 25,000",
            "Finance Act, 2026 (Act XLIII of 2026)",
            (
                _slice_between(fa_text, r"\(2\) in section \(4AB\)", r"\(3\) after section 4C")
                + "\n"
                + _slice_between(fa_text, r"\(34\) in section 182A", r"\(35\)")
            ).strip(),
        ),
        (
            "FA2026-165AB",
            "165AB",
            "[§165AB]",
            "Finance Act 2026 Section 165AB: Reporting of Bank Deposits/Withdrawals Exceeding Rs 100 Million to Central Data Hub",
            "Finance Act, 2026 (Act XLIII of 2026) inserting Sec 165AB",
            _slice_between(fa_text, r"165AB\.\s*Reporting of financial transaction data", r"\(29\)"),
        ),
    ]

    for cid, sec, tag, title, src, body in schedule_specs:
        if not body:
            continue
        for i, part in enumerate(_split_chunk_text(body), start=1):
            sfx = "" if i == 1 else f" (Part {i})"
            chunks.append({
                "chunk_id": f"{cid}-{i:02d}",
                "section_number": sec,
                "citation_tag": tag,
                "title": f"{title}{sfx}",
                "source_doc": src,
                "text": f"{title}: {part}",
            })
    return chunks


def build_fbr_corpus(
    output_dir: str | Path,
    *,
    ito_txt_path: str | Path | None = None,
    fa_txt_path: str | Path | None = None,
    model_name: str = "BAAI/bge-small-en-v1.5",
) -> dict[str, Any]:
    ito_path = Path(ito_txt_path) if ito_txt_path else (_SCRATCH_DIR / "ito.txt")
    fa_path = Path(fa_txt_path) if fa_txt_path else (_SCRATCH_DIR / "fa2026.txt")

    if not ito_path.exists():
        import pymupdf
        pdf_p = ito_path.with_name("ITO2001_2026.pdf")
        if not pdf_p.exists():
            raise FileNotFoundError(f"Missing ITO statutory source: {ito_path} or {pdf_p}")
        with pymupdf.open(pdf_p) as doc:
            ito_text = "\n".join(f"=====PAGE {i + 1}=====\n{p.get_text('text')}" for i, p in enumerate(doc))
    else:
        ito_text = ito_path.read_text(encoding="utf-8", errors="ignore")

    if not fa_path.exists():
        import pymupdf
        pdf_p = fa_path.with_name("FinanceAct2026.pdf")
        if not pdf_p.exists():
            raise FileNotFoundError(f"Missing Finance Act 2026 source: {fa_path} or {pdf_p}")
        with pymupdf.open(pdf_p) as doc:
            fa_text = "\n".join(f"=====PAGE {i + 1}=====\n{p.get_text('text')}" for i, p in enumerate(doc))
    else:
        fa_text = fa_path.read_text(encoding="utf-8", errors="ignore")

    ito_lines = ito_text.splitlines()
    fa_lines = fa_text.splitlines()

    chunks = _extract_ito_body_chunks(ito_lines) + _extract_schedule_and_fa2026_chunks(ito_lines, fa_lines)

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    corpus_json = out / "fbr_statutory_corpus.json"
    emb_npy = out / "fbr_embeddings.npy"

    embedder = TextEmbedding(model_name=model_name)
    texts_to_embed = [f"{c['title']} | {c['citation_tag']} | {c['text']}" for c in chunks]
    vecs = np.asarray(list(embedder.embed(texts_to_embed)), dtype=np.float32)
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    vecs = vecs / np.maximum(norms, 1e-8)

    corpus_payload = {
        "embedding_model": model_name,
        "num_chunks": len(chunks),
        "sections_covered": sorted({c["section_number"] for c in chunks}),
        "chunks": chunks,
    }
    corpus_json.write_text(json.dumps(corpus_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    np.save(emb_npy, vecs)

    return {
        "corpus_json": str(corpus_json),
        "embeddings_npy": str(emb_npy),
        "num_chunks": len(chunks),
        "embedding_shape": list(vecs.shape),
        "sections_covered_count": len(corpus_payload["sections_covered"]),
    }


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    res = build_fbr_corpus(root / "backend" / "app" / "copilot" / "corpus")
    print(json.dumps(res, indent=2))
