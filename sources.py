"""v2 source adapters: PubMed (medical) and arXiv (AI/ML).

Each fetcher returns records shaped like Europe PMC `core` results, so the
existing pipeline.process() (classify -> store -> tag -> quarantine) is reused
unchanged. Plain requests + stdlib XML (no Biopython/arxiv deps) to match
pipeline.py.
"""
import os
import time
import xml.etree.ElementTree as ET

import requests

# 연락처는 공개 저장소에 두지 않는다: 호출 인자 email 또는 환경변수 CONTACT_EMAIL
CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "")
UA = {"User-Agent": "migraine-paper-pipeline/0.2"
      + (f" (mailto:{CONTACT_EMAIL})" if CONTACT_EMAIL else "")}
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"

# Per-request batch sizes for pagination (each API's practical max per call).
PUBMED_EFETCH_BATCH = 100   # NCBI efetch: keep id list per call modest
ARXIV_BATCH = 100           # arXiv API: <=~100/req, 3s between requests
SCIENCEON_ROWS = 100        # ScienceON: rowCount max 100 per request


def _retry_get(*args, tries=4, **kwargs):
    for i in range(tries):
        try:
            r = requests.get(*args, **kwargs)
            r.raise_for_status()
            return r
        except requests.RequestException:
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))


def _epmc_shape(**kw):
    """Build a dict with the Europe PMC core fields pipeline.process() reads."""
    rec = {
        "title": "", "authorString": "", "doi": None, "pmid": None, "pmcid": None,
        "source": "", "id": "", "firstPublicationDate": "", "license": None,
        "abstractText": "", "citedByCount": None, "inEPMC": "N",
        "journalInfo": {"journal": {"title": ""}},
        "pubTypeList": {"pubType": []},
        "fullTextUrlList": {"fullTextUrl": []},
    }
    rec.update(kw)
    return rec


# --- PubMed (NCBI E-utilities) ----------------------------------------------
def pubmed_search(query, retmax=25, email=""):
    """Search PubMed; retmax is the total target, efetch is paginated in batches."""
    email = email or CONTACT_EMAIL
    es = _retry_get(f"{EUTILS}/esearch.fcgi", headers=UA, timeout=40, params={
        "db": "pubmed", "term": query, "retmode": "json",
        "retmax": retmax, "email": email, "tool": "migraine-pipeline",
    })
    ids = es.json()["esearchresult"]["idlist"]
    if not ids:
        return []
    out = []
    for i in range(0, len(ids), PUBMED_EFETCH_BATCH):
        chunk = ids[i:i + PUBMED_EFETCH_BATCH]
        time.sleep(0.4)  # NCBI: <=3 req/s without key
        ef = _retry_get(f"{EUTILS}/efetch.fcgi", headers=UA, timeout=60, params={
            "db": "pubmed", "id": ",".join(chunk), "retmode": "xml",
            "email": email, "tool": "migraine-pipeline",
        })
        root = ET.fromstring(ef.text)
        for art in root.findall(".//PubmedArticle"):
            out.append(_parse_pubmed_article(art))
    return out


def _parse_pubmed_article(art):
    pmid = art.findtext(".//MedlineCitation/PMID")
    doi = pmc = None
    for el in art.findall(".//ArticleIdList/ArticleId"):
        if el.get("IdType") == "doi":
            doi = el.text
        elif el.get("IdType") == "pmc" and el.text:  # guard: empty <ArticleId/> -> el.text is None
            pmc = el.text if el.text.startswith("PMC") else f"PMC{el.text}"
    abstract = " ".join((e.text or "") for e in art.findall(".//Abstract/AbstractText")).strip()
    authors = []
    for a in art.findall(".//AuthorList/Author"):
        ln, ini = a.findtext("LastName"), a.findtext("Initials")
        if ln:
            authors.append(f"{ln} {ini}" if ini else ln)
    ptypes = [e.text for e in art.findall(".//PublicationTypeList/PublicationType") if e.text]
    return _epmc_shape(
        title=art.findtext(".//Article/ArticleTitle") or "",
        authorString=", ".join(authors),
        doi=doi, pmid=pmid, pmcid=pmc,
        source="PubMed", id=pmid,
        firstPublicationDate=_pubmed_date(art),
        abstractText=abstract,
        inEPMC="Y" if pmc else "N",  # if PMC id, let pipeline try EPMC full text
        journalInfo={"journal": {"title": art.findtext(".//Journal/Title") or ""}},
        pubTypeList={"pubType": ptypes},
    )


def _pubmed_date(art):
    pd = art.find(".//Article/Journal/JournalIssue/PubDate")
    if pd is None:
        return ""
    y = pd.findtext("Year")
    if not y:
        return (pd.findtext("MedlineDate") or "")[:4]
    m, d = pd.findtext("Month"), pd.findtext("Day")
    months = {"Jan": "01", "Feb": "02", "Mar": "03", "Apr": "04", "May": "05", "Jun": "06",
              "Jul": "07", "Aug": "08", "Sep": "09", "Oct": "10", "Nov": "11", "Dec": "12"}
    parts = [y]
    if m:
        parts.append(months.get(m, m.zfill(2) if m.isdigit() else "01"))
        if d:
            parts.append(d.zfill(2))
    return "-".join(parts)


# --- arXiv (Atom API) -------------------------------------------------------
ATOM = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


def arxiv_search(query, max_results=25):
    """Search arXiv; paginate with the `start` offset (3s between requests)."""
    per_page = min(ARXIV_BATCH, max_results)
    out, start = [], 0
    while len(out) < max_results:
        r = _retry_get("http://export.arxiv.org/api/query", headers=UA, timeout=60, params={
            "search_query": query, "start": start, "max_results": per_page,
            "sortBy": "relevance",
        })
        entries = ET.fromstring(r.text).findall("a:entry", ATOM)
        if not entries:
            break
        out.extend(_parse_arxiv_entry(e) for e in entries)
        if len(entries) < per_page:
            break
        start += per_page
        time.sleep(3)  # arXiv API etiquette: ~1 request / 3s
    return out[:max_results]


def _parse_arxiv_entry(e):
    raw_id = (e.findtext("a:id", default="", namespaces=ATOM) or "").split("/abs/")[-1]
    arxiv_id = raw_id.split("v")[0]  # strip version for stable DOI/key
    journal_doi = e.findtext("arxiv:doi", default=None, namespaces=ATOM)
    doi = journal_doi or f"10.48550/arXiv.{arxiv_id}"  # arXiv registers these DOIs
    authors = [a.findtext("a:name", default="", namespaces=ATOM)
               for a in e.findall("a:author", ATOM)]
    cat = e.find("arxiv:primary_category", ATOM)
    pdf = next((l.get("href") for l in e.findall("a:link", ATOM)
                if l.get("title") == "pdf"), None)
    return _epmc_shape(
        title=" ".join((e.findtext("a:title", default="", namespaces=ATOM) or "").split()),
        authorString=", ".join(authors),
        doi=doi, source="arXiv", id=raw_id,
        firstPublicationDate=(e.findtext("a:published", default="", namespaces=ATOM) or "")[:10],
        abstractText=" ".join((e.findtext("a:summary", default="", namespaces=ATOM) or "").split()),
        journalInfo={"journal": {"title": "arXiv (" + (cat.get("term") if cat is not None else "") + ")"}},
        pubTypeList={"pubType": ["Preprint"]},
        fullTextUrlList={"fullTextUrl": [
            {"documentStyle": "pdf", "availability": "Open access", "url": pdf}
        ]} if pdf else {"fullTextUrl": []},
    )


# --- ScienceON (KISTI) ------------------------------------------------------
import os
import json
import datetime
import re
from urllib import parse

import scienceon_crypto

def scienceon_search(query, max_results=25):
    secrets_path = os.path.join(os.path.dirname(__file__), "secrets.txt")
    secrets = {}
    if os.path.exists(secrets_path):
        with open(secrets_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    secrets[k.strip()] = v.strip()
                    
    client_id = secrets.get('SCIENCEON_CLIENT_ID')
    if not client_id or client_id == "your_client_id_here":
        return []

    mac = secrets.get('SCIENCEON_MAC_ADDRESS')
    key = secrets.get('SCIENCEON_API_KEY')
    time_str = ''.join(re.findall(r'\d', datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
    plain_txt = json.dumps({'datetime': time_str, 'mac_address': mac}).replace(' ', '')
    try:
        encrypted_txt = scienceon_crypto.encrypt_accounts(plain_txt, key)
    except Exception as e:
        print(f"  [ScienceON] 암호화 에러: {e}")
        return []
        
    token_url = f"https://apigateway.kisti.re.kr/tokenrequest.do?client_id={client_id}&accounts={encrypted_txt}"
    try:
        token_res = _retry_get(token_url, timeout=10)
        token_data = token_res.json()
        token = token_data.get("access_token")
    except Exception as e:
        print(f"  [ScienceON] 토큰 발급 에러: {e}")
        return []
        
    if not token:
        print("  [ScienceON] 토큰을 발급받지 못했습니다.")
        return []

    enc_query = parse.quote(json.dumps({"BI": query}))
    per_page = min(SCIENCEON_ROWS, max_results)
    out = []
    cur_page = 1
    # Manual v2.4: rowCount<=100 per request AND curPage*rowCount must stay < 10,000.
    while len(out) < max_results and cur_page * per_page < 10000:
        search_url = (f"https://apigateway.kisti.re.kr/openapicall.do?client_id={client_id}"
                      f"&token={token}&version=1.0&action=search&target=ARTI"
                      f"&searchQuery={enc_query}&rowCount={per_page}&curPage={cur_page}")
        try:
            res = _retry_get(search_url, timeout=30)
            root = ET.fromstring(res.text)
        except Exception as e:
            print(f"  [ScienceON] 검색 API 에러: {e}")
            break

        records = root.findall(".//recordList/record")
        if not records:
            break
        for rec in records:
            shaped = _parse_scienceon_record(rec)
            if shaped:
                out.append(shaped)

        total = int(root.findtext(".//resultSummary/TotalCount") or 0)
        if len(records) < per_page or cur_page * per_page >= total:
            break  # last page (short page or all hits covered)
        cur_page += 1
        time.sleep(0.3)

    return out[:max_results]


def _parse_scienceon_record(rec):
    def get_item(meta_code):
        el = rec.find(f".//item[@metaCode='{meta_code}']")
        return el.text if el is not None and el.text else ""

    art_id = get_item("ArticleId")
    if not art_id:
        return None
    doi_url = get_item("DOI")
    doi = doi_url.split("doi.org/")[-1] if "doi.org" in doi_url else doi_url
    abstract_html = get_item("Abstract")
    abstract = re.sub(r'<[^>]+>', '', abstract_html) if abstract_html else ""
    content_url = get_item("ContentURL")
    authors = get_item("Author").strip(";").split(";")
    return _epmc_shape(
        title=get_item("Title"),
        authorString=", ".join(a.strip() for a in authors if a.strip()),
        doi=doi,
        source="ScienceON", id=art_id,
        firstPublicationDate=get_item("Pubyear"),
        abstractText=abstract,
        journalInfo={"journal": {"title": get_item("JournalName")}},
        pubTypeList={"pubType": ["Journal Article"]},
        fullTextUrlList={"fullTextUrl": [{"url": content_url}]} if content_url else {"fullTextUrl": []},
    )


# --- OpenAlex (multidisciplinary) -------------------------------------------
# Broad cross-discipline coverage (management, social science, CS, biomedicine)
# for topics the biomedical sources miss. Free, no key; cursor pagination,
# polite pool via mailto. Records with a DOI dedup against EPMC/PubMed.
OPENALEX_PER_PAGE = 200  # OpenAlex allows up to 200 results per page


def openalex_search(query, max_results=25, email=""):
    """Search OpenAlex works; paginate with cursor up to max_results."""
    email = email or CONTACT_EMAIL
    per_page = min(OPENALEX_PER_PAGE, max_results)
    out, cursor = [], "*"
    while len(out) < max_results and cursor:
        # title_and_abstract.search (not the looser fulltext `search`) keeps topical
        # precision — avoids matching e.g. "attention" deep in unrelated fulltext.
        r = _retry_get("https://api.openalex.org/works", headers=UA, timeout=60, params={
            "filter": f"title_and_abstract.search:{query}",
            "per-page": per_page, "cursor": cursor, "mailto": email,
        })
        data = r.json()
        results = data.get("results", [])
        if not results:
            break
        out.extend(_parse_openalex_work(w) for w in results)
        cursor = (data.get("meta", {}) or {}).get("next_cursor")
        time.sleep(0.2)
    return out[:max_results]


def _openalex_abstract(inv):
    """Reconstruct abstract text from OpenAlex's inverted index {word: [pos,...]}."""
    if not inv:
        return ""
    positions = {}
    for word, idxs in inv.items():
        for i in idxs:
            positions[i] = word
    return " ".join(positions[i] for i in sorted(positions))


def _strip_url_id(value):
    return value.rsplit("/", 1)[-1] if value else None


def _parse_openalex_work(w):
    ids = w.get("ids", {}) or {}
    doi = (w.get("doi") or "")
    doi = doi.split("doi.org/")[-1] if "doi.org" in doi else (doi or None)
    loc = (w.get("primary_location") or {}) or {}
    src = (loc.get("source") or {}) or {}
    oa = (w.get("open_access") or {}) or {}
    pdf = loc.get("pdf_url") or oa.get("oa_url")
    authors = [(a.get("author") or {}).get("display_name", "")
               for a in (w.get("authorships") or [])]
    return _epmc_shape(
        title=w.get("display_name") or w.get("title") or "",
        authorString=", ".join(a for a in authors if a),
        doi=doi, pmid=_strip_url_id(ids.get("pmid")), pmcid=_strip_url_id(ids.get("pmcid")),
        source="OpenAlex", id=_strip_url_id(w.get("id")),
        firstPublicationDate=w.get("publication_date") or "",
        abstractText=_openalex_abstract(w.get("abstract_inverted_index")),
        citedByCount=w.get("cited_by_count"),
        journalInfo={"journal": {"title": src.get("display_name") or ""}},
        pubTypeList={"pubType": [w.get("type") or ""]},
        fullTextUrlList={"fullTextUrl": [
            {"documentStyle": "pdf", "availability": "Open access", "url": pdf}
        ]} if pdf else {"fullTextUrl": []},
    )

