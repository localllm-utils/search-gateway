import asyncio
import re
from collections import defaultdict
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

import httpx

from . import config

_TRACKING = re.compile(r"^(utm_|fbclid|gclid|yclid|ref$|ref_|_ga|mc_cid|mc_eid)")


def normalize_url(u: str) -> str:
    try:
        p = urlsplit(u.strip())
    except ValueError:
        return u
    host = p.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not _TRACKING.match(k)]
    path = p.path or "/"
    if path != "/" and path.endswith("/"):
        path = path[:-1]
    return urlunsplit((p.scheme.lower() or "https", host, path, urlencode(q), ""))


def domain(u: str) -> str:
    h = urlsplit(u).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def script_of(text: str) -> str:
    cyr = lat = other = 0
    for ch in text:
        if not ch.isalpha():
            continue
        if "\u0400" <= ch <= "\u04ff":
            cyr += 1
        elif ch.isascii() or "\u00c0" <= ch <= "\u024f":
            lat += 1
        else:
            other += 1
    total = cyr + lat + other
    if total == 0:
        return "lat"
    if other / total > 0.3:
        return "other"
    return "cyr" if cyr >= lat * 0.5 else "lat"


def detect_language(q: str) -> str:
    cyr = sum(1 for c in q if "Ѐ" <= c <= "ӿ")
    lat = sum(1 for c in q if c.isascii() and c.isalpha())
    if cyr and cyr >= lat * 0.5:
        return "ru-RU"
    return "en-US" if lat else "all"


async def searx_query(client: httpx.AsyncClient, q: str, *, language: str, pageno: int = 1,
                      time_range: str | None = None, categories: str | None = None,
                      engines: str | None = None) -> list[dict]:
    params = {"q": q, "format": "json", "pageno": pageno, "language": language, "safesearch": 0}
    if time_range:
        params["time_range"] = time_range
    if categories:
        params["categories"] = categories
    if engines:
        params["engines"] = engines
    try:
        r = await client.get(f"{config.SEARXNG_URL}/search", params=params, timeout=15)
        r.raise_for_status()
        return r.json().get("results", [])
    except Exception:
        return []


def rrf_fuse(result_lists: list[list[dict]], k: int = 60) -> list[dict]:
    score: dict[str, float] = defaultdict(float)
    meta: dict[str, dict] = {}
    for results in result_lists:
        for rank, r in enumerate(results):
            url = r.get("url")
            if not url or not url.startswith("http"):
                continue
            key = normalize_url(url)
            score[key] += 1.0 / (k + rank + 1)
            m = meta.setdefault(key, {"url": url, "title": "", "content": "", "engines": set(),
                                      "publishedDate": None, "searx_score": 0.0})
            if len(r.get("title") or "") > len(m["title"]):
                m["title"] = r.get("title") or ""
            if len(r.get("content") or "") > len(m["content"]):
                m["content"] = r.get("content") or ""
            m["engines"].update(r.get("engines") or [])
            m["publishedDate"] = m["publishedDate"] or r.get("publishedDate")
            m["searx_score"] = max(m["searx_score"], float(r.get("score") or 0))
    fused = []
    for key, s in score.items():
        m = meta[key]
        m["rrf"] = s
        m["engines"] = sorted(m["engines"])
        fused.append(m)
    fused.sort(key=lambda m: (-m["rrf"], -m["searx_score"]))
    return fused


def cap_per_domain(items: list[dict], n: int) -> list[dict]:
    seen: dict[str, int] = defaultdict(int)
    out = []
    for it in items:
        d = domain(it["url"])
        if seen[d] >= n:
            continue
        seen[d] += 1
        out.append(it)
    return out


async def gather_candidates(q: str, *, language: str, time_range: str | None, categories: str | None,
                            engines: str | None, pages: int = 2) -> list[dict]:
    async with httpx.AsyncClient() as client:
        tasks = [searx_query(client, q, language=language, pageno=p, time_range=time_range,
                             categories=categories, engines=engines) for p in range(1, pages + 1)]
        lists = await asyncio.gather(*tasks)
    merged = [r for lst in lists for r in lst]
    return cap_per_domain(rrf_fuse([merged]), config.PER_DOMAIN)
