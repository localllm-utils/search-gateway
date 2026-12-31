import asyncio
import logging
import time

import numpy as np
from mcp.server.fastmcp import FastMCP

from . import config, fetch, highlights, models, searx

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("gateway")

mcp = FastMCP("search-gateway", host=config.HOST, port=config.PORT, stateless_http=True, json_response=True)


def _fmt_result(r: dict, hl: list[tuple[str, float]] | None, page: fetch.Page | None, max_chars: int) -> str:
    lines = [f"Title: {r.get('title') or (page.title if page else '')}", f"URL: {r['url']}"]
    if page and page.date:
        lines.append(f"Published: {page.date}")
    elif r.get("publishedDate"):
        lines.append(f"Published: {r['publishedDate']}")
    if page and page.author:
        lines.append(f"Author: {page.author}")
    if hl:
        body = "\n...\n".join(h for h, _ in hl)
        lines.append("Highlights:\n" + body[:max_chars])
    elif page and page.text:
        lines.append("Text:\n" + page.text[:max_chars])
    else:
        snippet = (r.get("content") or "").strip()
        if snippet:
            lines.append(f"Snippet: {snippet}")
        if page and page.error:
            lines.append(f"(page not fetched: {page.error})")
    return "\n".join(lines)


async def _search(query: str, num_results: int, language: str | None, time_range: str | None,
                  categories: str | None, engines: str | None, mode: str, max_chars: int, rank: str = "rrf") -> str:
    t0 = time.time()
    lang = language or searx.detect_language(query)
    cands = await searx.gather_candidates(query, language=lang, time_range=time_range,
                                          categories=categories, engines=engines, pages=2)
    t1 = time.time()
    if not cands:
        return f"No results for: {query}"
    cands = cands[: config.CANDIDATES]
    m = models.get()
    q_cyr = searx.script_of(query) == "cyr"
    keep = []
    for c in cands:
        sc = searx.script_of(f"{c['title']} {c['content']}")
        if sc == "other" or (not q_cyr and sc == "cyr"):
            continue
        c["lang_penalty"] = 1 if (q_cyr and sc == "lat") else 0
        keep.append(c)
    cands = keep or cands
    docs = [f"{c['title']}\n{c['content']}"[:1200] for c in cands]
    scores = await m.rerank(query, docs) if rank != "searx" else np.zeros(len(cands))
    for i, (c, s) in enumerate(zip(cands, scores)):
        c["rerank"] = float(s)
        c["searx_pos"] = i
    if rank == "rerank":
        key = lambda c: (c["lang_penalty"], -c["rerank"])
    elif rank == "searx":
        key = lambda c: (c["lang_penalty"], c["searx_pos"])
    else:
        rr = {id(c): r for r, c in enumerate(sorted(cands, key=lambda c: -c["rerank"]))}
        for c in cands:
            c["fused"] = 1 / (config.RRF_K + c["searx_pos"]) + config.RERANK_WEIGHT / (config.RRF_K + rr[id(c)])
        key = lambda c: (c["lang_penalty"], -c["fused"])
    ranked = sorted(cands, key=key)
    t2 = time.time()
    if mode == "fast":
        out = [_fmt_result(r, None, None, max_chars) for r in ranked[:num_results]]
        log.info("search fast %r searx=%.1fs rerank=%.1fs n=%d", query, t1 - t0, t2 - t1, len(cands))
        return "\n\n---\n\n".join(out)
    top = ranked[: max(num_results, config.FETCH_TOP)]
    pages = await fetch.fetch_many([r["url"] for r in top], needed=max(3, num_results - 2), want=num_results, soft_timeout=config.SOFT_TIMEOUT, hard_timeout=config.HARD_TIMEOUT)
    t3 = time.time()
    for p in pages:
        if p.error:
            log.info("fetch fail %s: %s", p.url, p.error)
        elif p.source != "http":
            log.info("fetch via %s: %s", p.source, p.url)
    cand_hls = await asyncio.gather(*(
        highlights.select(m, query, p.text, per_page=config.HL_PER_PAGE + 2) if (p.text and mode == "highlights") else asyncio.sleep(0, result=None)
        for p in pages))
    flat = [(pi, txt) for pi, hl in enumerate(cand_hls) if hl and pi < num_results for txt, _ in hl]
    ce = await m.rerank(query, [t[:1200] for _, t in flat]) if flat else np.zeros(0)
    per_page: dict[int, list[tuple[str, float]]] = {}
    for (pi, txt), sc in zip(flat, ce):
        per_page.setdefault(pi, []).append((txt, float(sc)))
    hls = []
    page_score = []
    for pi, p in enumerate(pages):
        if pi in per_page:
            lst = sorted(per_page[pi], key=lambda x: -x[1])[: config.HL_PER_PAGE]
            page_score.append(max(sc for _, sc in lst))
        else:
            lst = (cand_hls[pi] or [])[: config.HL_PER_PAGE]
            page_score.append(None)
        hls.append(lst or None)
    t4 = time.time()
    ce_rank = {pi: r for r, pi in enumerate(sorted((i for i, sc in enumerate(page_score) if sc is not None), key=lambda i: -page_score[i]))}
    def final_key(i):
        r, p, hl = top[i], pages[i], hls[i]
        has = 1 if (hl or (p.text and mode == "full")) else 0
        fused = 1 / (config.RRF_K + i) + (config.RERANK_WEIGHT / (config.RRF_K + ce_rank[i]) if i in ce_rank else 0)
        return (-has, -fused)
    order = sorted(range(len(top)), key=final_key)
    items = [(top[i], pages[i], hls[i]) for i in order]
    out = [_fmt_result(r, hl, p, max_chars) for r, p, hl in items[:num_results]]
    log.info("search %s %r searx=%.1fs rerank=%.1fs fetch=%.1fs hl=%.1fs n=%d fetched=%d",
             mode, query, t1 - t0, t2 - t1, t3 - t2, t4 - t3, len(cands), sum(1 for p in pages if p.text))
    return "\n\n---\n\n".join(out)


@mcp.tool(description=(
    'Web search (SearXNG: Google, Brave, Yahoo consensus) that fetches the top pages and returns the passages most\n'
    'relevant to the query (Exa-style highlights). Russian and English. Use mode="fast" for a quick look at\n'
    'titles/snippets (~1-2 s), the default mode for research (~8-12 s).\n'
    '\n'
    'Args:\n'
    '    query: natural-language query (Russian or English); describe the page you want.\n'
    '    num_results: results to return (1-15).\n'
    '    language: SearXNG locale like "ru-RU" or "en-US"; auto-detected from the query if omitted.\n'
    '    time_range: "day" | "week" | "month" | "year" to restrict freshness.\n'
    '    categories: SearXNG categories, e.g. "it", "news", "science".\n'
    '    engines: comma-separated SearXNG engines to restrict to.\n'
    '    mode: "highlights" (default; fetch top pages and return the passages most relevant to the query),\n'
    '          "fast" (search results with engine snippets only, ~1-2 s),\n'
    '          "full" (fetch pages and return the beginning of the clean text).\n'
    '    max_chars: max characters of highlights/text per result.\n'
    '    rank: candidate ordering: "searx" (default; search-engine consensus), "rrf" (fused with a neural\n'
    '          reranker over snippets), "rerank" (neural reranker only). Leave default unless experimenting.'
))
async def search(query: str, num_results: int = 8, language: str | None = None, time_range: str | None = None,
                 categories: str | None = None, engines: str | None = None, mode: str = "highlights",
                 max_chars: int = 2000, rank: str | None = None) -> str:
    num_results = max(1, min(int(num_results), 15))
    if mode not in ("highlights", "fast", "full"):
        mode = "highlights"
    rank = rank if rank in ("rrf", "rerank", "searx") else config.RANK_MODE
    return await _search(query, num_results, language, time_range, categories, engines, mode, max_chars, rank)


@mcp.tool(description=(
    'Read a web page (or PDF, or GitHub file) as clean markdown. Optionally give a query to get only the\n'
    'most relevant passages instead of the whole page.\n'
    '\n'
    'Args:\n'
    '    url: page to read.\n'
    '    query: if given, return up to 6 passages most relevant to this query (highlights) before the text.\n'
    '    max_chars: cap on returned text size.\n'
    '    highlights_only: with query, return only the highlights.'
))
async def read_url(url: str, query: str | None = None, max_chars: int = 12000, highlights_only: bool = False) -> str:
    page = await fetch.fetch(url)
    if page.error and not page.text:
        return f"Error reading {url}: {page.error}"
    head = [f"# {page.title}" if page.title else f"# {url}", f"URL: {page.final_url}"]
    if page.date:
        head.append(f"Published: {page.date}")
    if page.author:
        head.append(f"Author: {page.author}")
    parts = ["\n".join(head)]
    if query:
        hl = await highlights.select(models.get(), query, page.text, per_page=6)
        parts.append("Highlights:\n" + "\n...\n".join(h for h, _ in hl))
        if highlights_only:
            return "\n\n".join(parts)[:max_chars]
    parts.append(page.text)
    return "\n\n".join(parts)[:max_chars]


if __name__ == "__main__":
    log.info("loading models…")
    models.get()
    log.info("models ready; serving MCP on %s:%d/mcp", config.HOST, config.PORT)
    mcp.run(transport="streamable-http")
