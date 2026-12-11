"""Bounded parallel collection from the two approved MAS publication sources.

This component supplies candidates for a narrow-topic RAG corpus. It does not
turn a fresh abstract into an answer until the curator adds it to the corpus.
"""
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date
from typing import Callable


def _identity(item: dict) -> str:
    """The same article may appear in PubMed and Europe PMC."""
    doi = str(item.get("doi") or "").lower().strip()
    pmid = str(item.get("pmid") or "").strip()
    identifier = str(item.get("identifier") or "")
    if identifier.startswith("pubmed:") and not pmid:
        pmid = identifier.split(":", 1)[1]
    return ("doi:" + doi) if doi else (("pmid:" + pmid) if pmid else identifier)


def collect_candidates(topic: str, *, rows: int = 5, date_from: date,
                       date_to: date, timeout: float = 30.0,
                       readers: dict[str, Callable] | None = None) -> dict:
    """Return source-tagged abstracts and per-source errors, with a total deadline.

    fetch implementations already use bounded HTTP timeouts; the outer deadline
    controls when the UI stops waiting. A slow worker may finish in background.
    """
    if not topic.strip() or rows < 1 or timeout <= 0 or date_from > date_to:
        raise ValueError("Invalid topic, date range, or search limit")
    if readers is None:
        import pubmed_agent
        import europepmc_agent
        readers = {"pubmed":pubmed_agent.fetch,"europepmc":europepmc_agent.fetch}
    selected = readers
    if set(selected) != {"pubmed", "europepmc"}:
        raise ValueError("Only the approved sources may be called")
    pool = ThreadPoolExecutor(max_workers=2)
    try:
        jobs = {pool.submit(fetch, [topic], rows=rows, date_from=date_from, date_to=date_to):source
                for source,fetch in selected.items()}
        done, pending = wait(jobs, timeout=timeout)
        candidates=[]; errors={}; details={}; stats={}
        for future in done:
            source=jobs[future]
            stat=stats[source]={"received":0,"no_abstract":0,"pii_removed":0}
            try:
                for item in future.result():
                    stat["received"]+=1
                    if not item.get("abstract"):
                        stat["no_abstract"]+=1
                        continue
                    # Every external text is checked before it reaches the UI.
                    from final_chat.harness import privacy_hook
                    if privacy_hook(item)['pii_detected']:
                        stat["pii_removed"]+=1
                        continue
                    candidates.append({**item, "source":source})
            except Exception as exc:
                from plain_language import snapshot
                errors[source]=str(exc)[:180]
                details[source]=snapshot(exc)
        for future in pending:
            errors[jobs[future]]="timeout"
            details[jobs[future]]={"type":"Timeout","mro":["Timeout"],"message":"timeout","module":None,"status":None}
            future.cancel()
        by_key={}
        pmid_index={}
        doi_index={}
        for item in candidates:
            pmid=str(item.get('pmid') or '').strip()
            doi=str(item.get('doi') or '').lower().strip()
            key=doi_index.get(doi) if doi else None
            if not key and pmid:key=pmid_index.get(pmid)
            if not key:key=_identity(item)
            if key in by_key:
                by_key[key]["found_in"]=sorted(set(by_key[key]["found_in"]+[item["source"]]))
            else:
                by_key[key]={**item,"found_in":[item["source"]]}
            if pmid:pmid_index[pmid]=key
            if doi:doi_index[doi]=key
        return {"topic":topic,"items":list(by_key.values()),"errors":errors,
                "error_details":details,"stats":stats}
    finally:
        pool.shutdown(wait=False,cancel_futures=True)
