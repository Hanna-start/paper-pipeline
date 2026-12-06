"""Migraine paper collection pipeline (v1).

Europe PMC -> classify by full-text availability (md / pdf / abstract),
tag trust metadata, quarantine papers with trust defects.

Manual CLI. See config.json for keyword/email/paths.
Scope: collect -> classify/store -> tag trust -> quarantine. Nothing more.
"""
import concurrent.futures
import json
import os
import re
import sqlite3
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

API = "https://www.ebi.ac.uk/europepmc/webservices/rest"
ROOT = Path(__file__).parent
# 연락처는 공개 저장소에 두지 않는다: config의 email 또는 환경변수 CONTACT_EMAIL
CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "")
UA = {"User-Agent": "migraine-paper-pipeline/0.1"
      + (f" (mailto:{CONTACT_EMAIL})" if CONTACT_EMAIL else "")}


def load_config(path="config.json"):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


# --- Stage 1: search ---------------------------------------------------------
def search(query, cfg):
    """Query Europe PMC; paginate with cursorMark up to max_results (same target
    as the other sources, so domestic/overseas coverage stays uniform)."""
    target = cfg.get("max_results", 25)
    page_size = min(target, 1000)  # EPMC allows up to 1000 results per request
    out, cursor = [], "*"
    while len(out) < target:
        data = _epmc_get(query, cfg, page_size, cursor)
        results = data.get("resultList", {}).get("result", [])
        if not results:
            break
        out.extend(results)
        next_cursor = data.get("nextCursorMark")
        if not next_cursor or next_cursor == cursor or len(results) < page_size:
            break  # last page (no further cursor / short page)
        cursor = next_cursor
    return out[:target]


def _epmc_get(query, cfg, page_size, cursor):
    params = {
        "query": query,
        "format": "json",
        "resultType": "core",
        "pageSize": page_size,
        "cursorMark": cursor,
        "email": cfg.get("email") or CONTACT_EMAIL,
    }
    for i in range(4):
        try:
            r = requests.get(f"{API}/search", params=params, headers=UA, timeout=60)
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if i == 3:
                raise
            time.sleep(3 * (i + 1))


# --- Stage 2: state ----------------------------------------------------------
def record_id(rec):
    """Stable dedup key: DOI if present, else europepmc source:id."""
    doi = rec.get("doi")
    if doi:
        return f"doi:{doi}"
    return f"epmc:{rec.get('source')}:{rec.get('id')}"


def init_state(cfg):
    db = sqlite3.connect(ROOT / cfg["state_db"])
    db.execute(
        "CREATE TABLE IF NOT EXISTS processed ("
        "key TEXT PRIMARY KEY, title TEXT, outcome TEXT, ts TEXT)"
    )
    db.commit()
    return db


def is_seen(db, key):
    return db.execute("SELECT 1 FROM processed WHERE key=?", (key,)).fetchone() is not None


def mark_seen(db, key, title, outcome):
    db.execute(
        "INSERT OR IGNORE INTO processed (key, title, outcome, ts) "
        "VALUES (?,?,?,datetime('now'))",
        (key, title, outcome),
    )
    db.commit()


# --- Stage 5: trust tagging --------------------------------------------------
PREPRINT_HINTS = ("medrxiv", "biorxiv", "research square", "preprint", "ssrn")


def extract_trust(rec):
    """Pull trust fields straight from Europe PMC core metadata.

    Records what exists; leaves missing fields blank (no extra API calls)."""
    pubtypes = (rec.get("pubTypeList", {}) or {}).get("pubType", []) or []
    retracted = any("retract" in p.lower() for p in pubtypes)
    source = rec.get("source", "")
    journal = ((rec.get("journalInfo", {}) or {}).get("journal", {}) or {})
    journal_title = journal.get("title", "")
    preprint = (source in ("PPR", "arXiv")
                or any("preprint" in p.lower() for p in pubtypes)
                or any(h in journal_title.lower() for h in PREPRINT_HINTS))
    return {
        "retracted": retracted,
        "preprint": preprint,
        "citations": rec.get("citedByCount"),  # blank if absent
        "journal": journal_title,
        "source_type": source,
    }


def identifier_defect(rec):
    """Quarantine reason if no usable external identifier, else None."""
    if rec.get("doi") or rec.get("pmid") or rec.get("pmcid"):
        return None
    # ScienceON (KISTI) and OpenAlex papers may lack a DOI/PMID, but their native
    # id (kept as source:id and used for dedup) plus a resolvable landing page is
    # a stable identifier, so a missing DOI is not a trust defect for them.
    if rec.get("source") in ("ScienceON", "OpenAlex") and rec.get("id"):
        return None
    return "no resolvable identifier (DOI/PMID/PMCID all missing)"


# --- content helpers ---------------------------------------------------------
def strip_tags(text):
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def slug(rec):
    base = rec.get("pmcid") or (f"PMID{rec['pmid']}" if rec.get("pmid") else None) \
        or (rec.get("doi") or "").replace("/", "_") or f"{rec.get('source')}{rec.get('id')}"
    title = strip_tags(rec.get("title") or "")
    title = re.sub(r"[^A-Za-z0-9 ]", "", title)[:50].strip().replace(" ", "-")
    name = f"{base}_{title}" if title else str(base)
    # Safety net: identifiers (e.g. legacy SICI DOIs) can carry chars Windows
    # forbids in filenames. Without this, an OSError on save would raise out of
    # process(), so the record is never mark_seen'd and every later run re-fetches
    # and re-fails it forever.
    return re.sub(r'[<>:"/\\|?*]', "_", name)


def yaml_val(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None or v == "":
        return ""
    if isinstance(v, int):
        return str(v)
    # Collapse all whitespace (incl. newlines) so a stray \n in a title/author
    # can't break the single-line YAML front-matter. Only YAML output is affected
    # (yaml_val is used solely by frontmatter()); abstract/body text is untouched.
    return '"' + re.sub(r"\s+", " ", str(v)).replace('"', "'") + '"'


def frontmatter(rec, trust, fetched_via, quarantine_reason=None):
    fields = {
        "title": strip_tags(rec.get("title") or ""),
        "authors": rec.get("authorString") or "",
        "doi": rec.get("doi") or "",
        "pmid": rec.get("pmid") or "",
        "pmcid": rec.get("pmcid") or "",
        "europepmc_id": f"{rec.get('source')}:{rec.get('id')}",
        "journal": trust["journal"],
        "source_type": trust["source_type"],
        "publication_date": rec.get("firstPublicationDate") or "",
        "license": rec.get("license") or "",
        "retracted": trust["retracted"],
        "preprint": trust["preprint"],
        "citations": trust["citations"],
        "fetched_via": fetched_via,
    }
    if quarantine_reason:
        fields["quarantine_reason"] = quarantine_reason
    lines = ["---"]
    for k, v in fields.items():
        lines.append(f"{k}: {yaml_val(v)}")
    lines.append("---\n")
    return "\n".join(lines)


def jats_to_md(xml_text):
    """Extract readable body text from JATS XML. Tables/math/refs may break."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    body = root.find("body")
    if body is None:
        return None
    out = []
    for el in body.iter():
        if el.tag == "title":
            t = " ".join("".join(el.itertext()).split())
            if t:
                out.append(f"\n## {t}\n")
        elif el.tag == "p":
            t = " ".join("".join(el.itertext()).split())
            if t:
                out.append(t + "\n")
    return "\n".join(out).strip() or None


def abstract_md(rec):
    abs_txt = strip_tags(rec.get("abstractText") or "")
    return abs_txt or "*(no abstract available in Europe PMC)*"


# --- Stage 3: availability ---------------------------------------------------
def fetch_xml(pmcid):
    try:
        r = requests.get(f"{API}/{pmcid}/fullTextXML", headers=UA, timeout=60)
    except requests.RequestException:
        return None
    if r.status_code == 200 and r.text.strip():
        return r.text
    return None


def pdf_candidates(rec):
    urls = []
    if rec.get("pmcid"):
        urls.append(f"https://europepmc.org/articles/{rec['pmcid']}?pdf=render")
    for u in (rec.get("fullTextUrlList", {}) or {}).get("fullTextUrl", []):
        if u.get("documentStyle") == "pdf" and u.get("availability") in ("Open access", "Free"):
            urls.append(u["url"])
    # de-dup, keep order
    seen, out = set(), []
    for u in urls:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def download_pdf(rec, dest):
    for url in pdf_candidates(rec):
        try:
            r = requests.get(url, headers=UA, timeout=90, allow_redirects=True)
        except requests.RequestException:
            continue
        # Validate the body before writing: the %PDF- magic is authoritative, so
        # it accepts PDFs served as octet-stream and rejects HTML interstitials
        # or empty bodies even when Content-Type claims application/pdf.
        if r.status_code == 200 and r.content[:5] == b"%PDF-":
            dest.write_bytes(r.content)
            return url
    return None


# --- Stage 4 + 6: store / quarantine -----------------------------------------
def ensure_dirs(cfg):
    base = ROOT / cfg["outputs_dir"]
    dirs = {n: base / n for n in ("md", "pdf", "pdf_meta", "abstracts", "quarantine")}
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    return dirs


def process(rec, dirs):
    """Returns outcome string. Decides quarantine vs format and writes files."""
    trust = extract_trust(rec)
    name = slug(rec)

    # Stage 6: quarantine (trust defect) — do not filter on preprint/low citations
    reason = None
    if trust["retracted"]:
        reason = "retracted publication"
    elif identifier_defect(rec):
        reason = identifier_defect(rec)
    if reason:
        body = frontmatter(rec, trust, "abstract", quarantine_reason=reason)
        body += f"\n> QUARANTINED: {reason}\n\n# {strip_tags(rec.get('title') or '')}\n\n"
        body += abstract_md(rec) + "\n"
        (dirs["quarantine"] / f"{name}.md").write_text(body, encoding="utf-8")
        return f"quarantine ({reason})"

    # Stage 3+4: availability branch
    # (a) open-access full-text XML available -> md
    if rec.get("pmcid") and rec.get("inEPMC") == "Y":
        xml = fetch_xml(rec["pmcid"])
        md_body = jats_to_md(xml) if xml else None
        if md_body:
            doc = frontmatter(rec, trust, "fullTextXML")
            doc += f"# {strip_tags(rec.get('title') or '')}\n\n"
            doc += "## Abstract\n\n" + abstract_md(rec) + "\n\n" + md_body + "\n"
            (dirs["md"] / f"{name}.md").write_text(doc, encoding="utf-8")
            return "md"
        # "marked open access" but XML empty -> fall through to abstract

    # (b) PDF only -> download PDF + sidecar meta
    pdf_path = dirs["pdf"] / f"{name}.pdf"
    used = download_pdf(rec, pdf_path)
    if used:
        meta = {
            "title": strip_tags(rec.get("title") or ""),
            "doi": rec.get("doi") or "",
            "pmid": rec.get("pmid") or "",
            "pmcid": rec.get("pmcid") or "",
            "europepmc_id": f"{rec.get('source')}:{rec.get('id')}",
            "pdf_source_url": used,
            **trust,
        }
        (dirs["pdf_meta"] / f"{name}.pdf.meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return "pdf"

    # (c) no full text -> abstract only
    doc = frontmatter(rec, trust, "abstract")
    doc += f"# {strip_tags(rec.get('title') or '')}\n\n## Abstract\n\n" + abstract_md(rec) + "\n"
    (dirs["abstracts"] / f"{name}.md").write_text(doc, encoding="utf-8")
    return "abstract"


def process_records(records, db, dirs):
    new = [r for r in records if not is_seen(db, record_id(r))]
    if not new:
        return {}, 0, len(records)
    
    counts = {}
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        future_to_rec = {executor.submit(process, rec, dirs): rec for rec in new}
        for future in concurrent.futures.as_completed(future_to_rec):
            rec = future_to_rec[future]
            try:
                outcome = future.result()
                key = record_id(rec)
                title = (rec.get("title") or "").strip()
                tag = outcome.split(" ")[0]
                counts[tag] = counts.get(tag, 0) + 1
                # db operations are sequentially executed here in the main thread
                mark_seen(db, key, title, outcome)
                print(f"  [{outcome:>26}] {title[:60]}")
            except Exception as exc:
                print(f"  [error] {rec.get('title')}: {exc}")
                
    return counts, len(new), len(records)
