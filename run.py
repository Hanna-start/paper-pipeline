"""Unified pipeline runner.

Reads queries from config.json and fetches papers from the configured sources
(Europe PMC, PubMed, arXiv, ScienceON) sequentially, one source after another.
PubMed/arXiv/ScienceON paginate up to config `max_results` per query; Europe PMC
uses `page_size`. Records are deduped (state.db) and processed; the only
concurrency is per-record inside pipeline.process_records (ThreadPoolExecutor).
"""
import sys
import pipeline as P
import sources as S

sys.stdout.reconfigure(encoding="utf-8")


def run_source(source_name, label, queries_dict, fetch_fn, db, dirs, cfg):
    print(f"\n{'='*70}\n[{source_name}] {label}\n{'='*70}")
    grand = {}
    total_hits = 0
    total_new = 0
    
    # Iterate over groups of queries (e.g. "A 예측·실시간")
    for group, queries in queries_dict.items():
        print(f"\n--- {group} ---")
        for q in queries:
            try:
                records = fetch_fn(q, cfg)
            except Exception as e:
                print(f"  [{q[:50]}]  SKIPPED ({e})")
                continue
                
            counts, num_new, num_records = P.process_records(records, db, dirs)
            
            dup = num_records - num_new
            print(f"  [{q[:50]}]  {num_records} hits, {dup} dup, {num_new} new -> {counts}")
            
            total_hits += num_records
            total_new += num_new
            for k, v in counts.items():
                grand[k] = grand.get(k, 0) + v
                
    print(f"\n-> [{source_name}] {label} summary: {total_hits} hits, {total_new} new -> {dict(grand)}")
    return grand


def main():
    # Topic is chosen by the config file: `python run.py [config.json]`.
    # One runner serves every topic; each config points at its own
    # outputs_dir/state_db, so topics stay isolated. Defaults to config.json.
    config_path = sys.argv[1] if len(sys.argv) > 1 else "config.json"
    cfg = P.load_config(config_path)
    db = P.init_state(cfg)
    dirs = P.ensure_dirs(cfg)

    all_queries = cfg.get("queries", {})
    max_results = cfg.get("max_results", 25)
    grand_totals = {}
    print(f"[config] {config_path}  ->  outputs={cfg.get('outputs_dir')}  state={cfg.get('state_db')}")

    if "europepmc" in all_queries:
        g = run_source("Europe PMC", "Main DB", all_queries["europepmc"], 
                       lambda q, c: P.search(q, c), db, dirs, cfg)
        grand_totals["europepmc"] = g

    if "pubmed" in all_queries:
        g = run_source("PubMed", "Medical", all_queries["pubmed"],
                       lambda q, c: S.pubmed_search(q, retmax=max_results, email=c.get("email", "")),
                       db, dirs, cfg)
        grand_totals["pubmed"] = g

    if "arxiv" in all_queries:
        g = run_source("arXiv", "AI/ML", all_queries["arxiv"],
                       lambda q, c: S.arxiv_search(q, max_results=max_results),
                       db, dirs, cfg)
        grand_totals["arxiv"] = g

    if "scienceon" in all_queries:
        g = run_source("ScienceON", "국내학술논문", all_queries["scienceon"],
                       lambda q, c: S.scienceon_search(q, max_results=max_results),
                       db, dirs, cfg)
        grand_totals["scienceon"] = g

    if "openalex" in all_queries:
        g = run_source("OpenAlex", "Multidisciplinary", all_queries["openalex"],
                       lambda q, c: S.openalex_search(q, max_results=max_results, email=c.get("email", "")),
                       db, dirs, cfg)
        grand_totals["openalex"] = g

    print(f"\n{'='*70}\n[GRAND TOTAL NEW]")
    for src, counts in grand_totals.items():
        print(f"  {src}: {dict(counts)}")
    
    db.close()


if __name__ == "__main__":
    main()
