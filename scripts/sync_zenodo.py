import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ORCID = "0009-0009-6871-7693"
API_URL = "https://zenodo.org/api/records"
INDEX_PATH = Path("index.html")
START_MARKER = "<!-- ZENODO_PUBS_START -->"
END_MARKER = "<!-- ZENODO_PUBS_END -->"
DAMP_DOI = "10.5281/zenodo.24514770"
DAMP_SSRN = "https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7753979"
PAGE_SIZE = 25


def fetch_page(query: str, page: int, size: int = PAGE_SIZE, sort: str | None = None) -> dict:
    params = {"q": query, "size": size, "page": page}
    if sort:
        params["sort"] = sort
    url = f"{API_URL}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "djebassimounir-dev-sync/1.0", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"HTTP {exc.code} on {url} -> {body}") from exc


def fetch_all_records(orcid: str) -> tuple[int, list[dict], str]:
    queries = [
        f"creators.orcid:{orcid}",
        f'"{orcid}"',
    ]
    for query in queries:
        page = 1
        records: list[dict] = []
        total = 0
        try:
            while True:
                try:
                    payload = fetch_page(query, page=page, size=PAGE_SIZE, sort="mostrecent")
                except RuntimeError:
                    if page == 1:
                        payload = fetch_page(query, page=page, size=PAGE_SIZE, sort=None)
                    else:
                        raise

                hits = payload.get("hits", {})
                total = int(hits.get("total", 0))
                batch = hits.get("hits", [])
                if not batch:
                    break
                records.extend(batch)
                if len(records) >= total:
                    break
                page += 1

            if records:
                return total, records, query
        except RuntimeError as exc:
            print(f"Query failed [{query}]: {exc}", file=sys.stderr)

    return 0, [], ""


def format_item(rec: dict) -> str:
    meta = rec.get("metadata", {})
    title = html.escape(str(meta.get("title", "Untitled")).strip())
    rtype = html.escape(str(meta.get("resource_type", {}).get("title", "Record")).strip())
    year = html.escape(str(meta.get("publication_date", ""))[:4])
    doi = str(rec.get("doi") or meta.get("doi") or "").strip()

    doi_url = f"https://doi.org/{urllib.parse.quote(doi, safe='/')}" if doi else ""
    meta_parts = []
    if doi and doi_url:
        safe_doi = html.escape(doi)
        meta_parts.append(
            f'<a href="{doi_url}" target="_blank" rel="noopener noreferrer">DOI: {safe_doi}</a>'
        )
    if doi == DAMP_DOI:
        meta_parts.append(
            f'<a href="{DAMP_SSRN}" target="_blank" rel="noopener noreferrer">SSRN 7753979 (WAF-protected)</a>'
        )

    suffix = f" ({rtype}, {year})" if year else f" ({rtype})"
    meta_html = " | ".join(meta_parts)
    return (
        f'      <li class="pub-item">\n'
        f"        <strong>{title}</strong>{suffix}\n"
        f'        <div class="pub-meta">{meta_html}</div>\n'
        f"      </li>"
    )


def main() -> int:
    total, records, used_query = fetch_all_records(ORCID)
    print(f"Query: {used_query} | API total: {total} | Fetched: {len(records)}")
    if not records:
        print("No records returned; aborting update.", file=sys.stderr)
        return 1

    items = "\n".join(format_item(r) for r in records)
    block = f'{START_MARKER}\n    <ul class="pub-list">\n{items}\n    </ul>\n    {END_MARKER}'

    raw = INDEX_PATH.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}",
        flags=re.DOTALL,
    )
    if not pattern.search(raw):
        print("Markers not found in index.html; aborting update.", file=sys.stderr)
        return 1

    updated = pattern.sub(block, raw, count=1)
    INDEX_PATH.write_text(updated, encoding="utf-8", newline="\n")
    print(f"Updated {INDEX_PATH} with {len(records)} entries.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())