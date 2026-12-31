import asyncio
import hashlib
import json
import logging
import re
import time
import urllib.robotparser
from dataclasses import dataclass, asdict
from urllib.parse import urlsplit

import trafilatura
from curl_cffi import requests as curl

from . import config, sources

log = logging.getLogger("gateway.fetch")
_sem = asyncio.Semaphore(config.FETCH_CONCURRENCY)
_valkey = None
_robots: dict[str, tuple[float, urllib.robotparser.RobotFileParser | None]] = {}
_FRONTMATTER = re.compile(r"\A---\s*\n.*?\n---\s*\n", re.S)


@dataclass
class Page:
    url: str
    final_url: str
    status: int
    title: str
    author: str
    date: str
    text: str
    error: str = ""
    cached: bool = False
    source: str = "http"


def _cache():
    global _valkey
    if _valkey is None and config.VALKEY_URL:
        try:
            import valkey
            _valkey = valkey.from_url(config.VALKEY_URL, socket_timeout=1)
            _valkey.ping()
        except Exception as e:
            log.warning("valkey unavailable: %s", e)
            _valkey = False
    return _valkey or None


def _key(url: str) -> str:
    return "gw:page:" + hashlib.sha1(url.encode()).hexdigest()


def domain(url: str) -> str:
    h = urlsplit(url).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def _domain_blocked(url: str) -> bool:
    c = _cache()
    if not c:
        return False
    try:
        n = c.get("gw:domfail:" + domain(url))
        return bool(n) and int(n) >= config.DOMAIN_FAIL_LIMIT
    except Exception:
        return False


def _domain_fail(url: str, kind: str):
    c = _cache()
    if not c:
        return
    try:
        k = "gw:domfail:" + domain(url)
        n = c.incr(k)
        c.expire(k, config.DOMAIN_FAIL_TTL)
        log.info("domain fail %s (%s) count=%s", domain(url), kind, n)
    except Exception:
        pass


def _domain_ok(url: str):
    c = _cache()
    if c:
        try:
            c.delete("gw:domfail:" + domain(url))
        except Exception:
            pass


def _robots_allowed(url: str) -> bool:
    if not config.RESPECT_ROBOTS:
        return True
    p = urlsplit(url)
    host = f"{p.scheme}://{p.netloc}"
    ts, rp = _robots.get(host, (0.0, None))
    if time.time() - ts > 24 * 3600:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = curl.get(host + "/robots.txt", impersonate="chrome", timeout=4)
            if r.status_code == 200 and len(r.content) < 512 * 1024:
                rp.parse(r.text.splitlines())
            else:
                rp = None
        except Exception:
            rp = None
        _robots[host] = (time.time(), rp)
    if rp is None:
        return True
    try:
        return rp.can_fetch("*", url)
    except Exception:
        return True


def _extract_pdf(data: bytes) -> str:
    import pymupdf, pymupdf4llm
    doc = pymupdf.open(stream=data, filetype="pdf")
    pages = list(range(min(doc.page_count, 30)))
    return pymupdf4llm.to_markdown(doc, pages=pages)


def _clean_md(text: str) -> str:
    text = _FRONTMATTER.sub("", text, count=1)
    return text.strip()


def _from_html(url: str, final_url: str, status: int, html: str, source: str) -> Page:
    meta = trafilatura.extract_metadata(html, default_url=final_url)
    text = trafilatura.extract(html, url=final_url, output_format="markdown", include_tables=True,
                               include_comments=False, include_links=False, favor_recall=True) or ""
    if len(text) < 300:
        text = trafilatura.extract(html, url=final_url, output_format="txt", favor_recall=True, include_comments=False) or text
    return Page(url, final_url, status,
                (meta.title if meta else "") or "", (meta.author if meta else "") or "",
                (meta.date if meta else "") or "", _clean_md(text),
                error="" if text else "empty after extraction", source=source)


def _needs_browser(page: Page, html_len: int) -> str | None:
    if page.status in (403, 429, 503):
        return f"http {page.status}"
    if not page.error and len(page.text) < 300 and html_len > 20_000:
        return "empty body (SPA?)"
    return None


def _fetch_http(url: str) -> tuple[Page, int]:
    target = sources.github_rewrite(url) or url
    try:
        r = curl.get(target, impersonate="chrome", timeout=(config.CONNECT_TIMEOUT, config.FETCH_TIMEOUT),
                     headers={"Accept-Language": "ru,en;q=0.8",
                              "Accept": "text/markdown, text/html;q=0.9, application/pdf;q=0.8, */*;q=0.5"},
                     allow_redirects=True)
    except Exception as e:
        return Page(url, target, 0, "", "", "", "", error=f"fetch: {type(e).__name__}: {e}"[:200]), 0
    ctype = (r.headers.get("content-type") or "").lower()
    body = r.content[: config.MAX_HTML_BYTES]
    final = str(r.url)
    if r.status_code >= 400:
        return Page(url, final, r.status_code, "", "", "", "", error=f"http {r.status_code}"), len(body)
    if "pdf" in ctype or body[:5] == b"%PDF-":
        try:
            return Page(url, final, r.status_code, "", "", "", _extract_pdf(body), source="pdf"), len(body)
        except Exception as e:
            return Page(url, final, r.status_code, "", "", "", "", error=f"pdf: {e}"[:200]), len(body)
    if "text/markdown" in ctype or "text/plain" in ctype or target.startswith("https://raw.githubusercontent.com/"):
        return Page(url, final, r.status_code, "", "", "", _clean_md(r.text), source="github" if "github" in target else "http"), len(body)
    html = r.text
    return _from_html(url, final, r.status_code, html, "http"), len(html)


def _fetch_sync(url: str) -> Page:
    try:
        z = sources.wikipedia_zim(url)
        if z:
            title, html = z
            p = _from_html(url, url, 200, html, "zim")
            p.title = p.title or title
            return p
    except Exception as e:
        log.warning("zim %s: %s", url, e)
    try:
        rd = sources.reddit_json(url)
        if rd:
            title, md = rd
            return Page(url, url, 200, title, "", "", _clean_md(md), source="reddit")
    except Exception as e:
        log.info("reddit %s: %s", url, e)
    try:
        g = sources.github_api(url)
        if g:
            title, md = g
            return Page(url, url, 200, title, "", "", _clean_md(md), source="github")
    except Exception as e:
        log.info("github api %s: %s", url, e)
    if _domain_blocked(url):
        return Page(url, url, 0, "", "", "", "", error="domain temporarily skipped (repeated failures)")
    if not _robots_allowed(url):
        return Page(url, url, 0, "", "", "", "", error="disallowed by robots.txt")
    page, html_len = _fetch_http(url)
    if not page.error:
        _domain_ok(url)
    return page


async def _with_browser_fallback(url: str, page: Page) -> Page:
    reason = _needs_browser(page, 0 if page.error else len(page.text) * 3)
    if page.error and page.error.startswith(("domain", "disallowed", "pdf")):
        reason = None
    if reason is None:
        return page
    rendered = await sources.crawl4ai_html(url)
    if not rendered:
        _domain_fail(url, page.error or reason)
        return page
    status, html = rendered
    if status >= 400 or not html:
        _domain_fail(url, f"browser http {status}")
        return page
    p2 = await asyncio.get_running_loop().run_in_executor(None, _from_html, url, url, status, html, "browser")
    if p2.text:
        log.info("browser fallback ok %s (%s)", url, reason)
        _domain_ok(url)
        return p2
    _domain_fail(url, "browser empty")
    return page


async def fetch(url: str, *, allow_browser: bool = True) -> Page:
    c = _cache()
    if c:
        try:
            raw = c.get(_key(url))
            if raw:
                p = Page(**json.loads(raw))
                p.cached = True
                return p
        except Exception:
            pass
    async with _sem:
        page = await asyncio.get_running_loop().run_in_executor(None, _fetch_sync, url)
        if allow_browser and (page.error or len(page.text) < 300):
            page = await _with_browser_fallback(url, page)
        elif page.error and not page.error.startswith(("domain", "disallowed")):
            _domain_fail(url, page.error)
    if c and not page.error:
        try:
            c.setex(_key(url), config.CACHE_TTL, json.dumps(asdict(page)))
        except Exception:
            pass
    return page


async def fetch_many(urls: list[str], *, needed: int, want: int | None = None, soft_timeout: float = 5.0,
                     hard_timeout: float = 30.0) -> list[Page]:
    want = want or needed
    tasks = [asyncio.create_task(fetch(u)) for u in urls]
    t0 = time.time()

    def good() -> int:
        return sum(1 for t in tasks if t.done() and not t.cancelled() and t.exception() is None and t.result().text)

    deadline = t0 + soft_timeout
    pending = set(tasks)
    while pending and time.time() < deadline and good() < want:
        done, pending = await asyncio.wait(pending, timeout=max(0.0, deadline - time.time()), return_when=asyncio.FIRST_COMPLETED)
    if good() < needed and pending:
        deadline = t0 + hard_timeout
        while pending and time.time() < deadline and good() < needed:
            done, pending = await asyncio.wait(pending, timeout=max(0.0, deadline - time.time()), return_when=asyncio.FIRST_COMPLETED)
    out = []
    for u, t in zip(urls, tasks):
        if t.done() and not t.cancelled() and t.exception() is None:
            out.append(t.result())
        else:
            out.append(Page(u, u, 0, "", "", "", "", error="still fetching (abandoned)"))
    return out
