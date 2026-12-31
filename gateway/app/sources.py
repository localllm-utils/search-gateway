import logging
import os
import re
from urllib.parse import unquote, urlsplit

import httpx

from . import config

log = logging.getLogger("gateway.sources")

_GH_BLOB = re.compile(r"^https?://github\.com/([^/]+)/([^/]+)/blob/([^/]+)/(.+)$")
_GH_REPO = re.compile(r"^https?://github\.com/([^/]+)/([^/#?]+)/?(?:[#?].*)?$")
_GH_ISSUE = re.compile(r"^https?://github\.com/([^/]+)/([^/]+)/(issues|pull|discussions)/(\d+)")

_gh_headers = {"Accept": "application/vnd.github+json", "User-Agent": "search-gateway"}
if os.environ.get("GITHUB_TOKEN"):
    _gh_headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]


def github_rewrite(url: str) -> str | None:
    m = _GH_BLOB.match(url)
    if m:
        o, r, ref, path = m.groups()
        return f"https://raw.githubusercontent.com/{o}/{r}/{ref}/{path}"
    return None


def github_api(url: str) -> tuple[str, str] | None:
    m = _GH_ISSUE.match(url)
    if m:
        o, r, kind, num = m.groups()
        if kind == "discussions":
            return None
        with httpx.Client(headers=_gh_headers, timeout=10) as c:
            base = f"https://api.github.com/repos/{o}/{r}"
            it = c.get(f"{base}/issues/{num}")
            if it.status_code != 200:
                return None
            it = it.json()
            parts = [f"# {it.get('title','')} (#{num}, {it.get('state')})",
                     f"Author: {(it.get('user') or {}).get('login','')}  Created: {it.get('created_at','')}",
                     "", it.get("body") or ""]
            cm = c.get(f"{base}/issues/{num}/comments", params={"per_page": 30})
            if cm.status_code == 200:
                for cmt in cm.json():
                    parts.append(f"\n---\n**{(cmt.get('user') or {}).get('login','')}** ({cmt.get('created_at','')}):\n{cmt.get('body') or ''}")
            return it.get("title", ""), "\n".join(parts)
    m = _GH_REPO.match(url)
    if m and m.group(2) not in ("topics", "orgs", "search", "features", "marketplace"):
        o, r = m.groups()
        with httpx.Client(headers={**_gh_headers, "Accept": "application/vnd.github.raw+json"}, timeout=10) as c:
            rd = c.get(f"https://api.github.com/repos/{o}/{r}/readme")
            if rd.status_code == 200 and rd.text.strip():
                return f"{o}/{r} README", rd.text
    return None


_WIKI = re.compile(r"^https?://(\w+)\.(?:m\.)?wikipedia\.org/wiki/(.+)$")
_zims: dict[str, object] = {}


def _zim(lang: str):
    if lang not in config.WIKIPEDIA_LANGUAGES:
        return None
    if lang in _zims:
        return _zims[lang]
    arch = None
    try:
        from libzim.reader import Archive
        d = config.ZIM_DIR
        for f in sorted(os.listdir(d), reverse=True):
            if f.startswith(f"wikipedia_{lang}_all_nopic_") and f.endswith(".zim"):
                arch = Archive(os.path.join(d, f))
                log.info("zim %s: %s", lang, f)
                break
    except Exception as e:
        log.warning("zim %s unavailable: %s", lang, e)
    _zims[lang] = arch
    return arch


def wikipedia_zim(url: str) -> tuple[str, str] | None:
    m = _WIKI.match(url)
    if not m:
        return None
    lang, title = m.group(1), unquote(m.group(2)).split("#")[0]
    arch = _zim(lang)
    if arch is None:
        return None
    for path in (title, title.replace(" ", "_"), "A/" + title):
        try:
            entry = arch.get_entry_by_path(path)
            if entry.is_redirect:
                entry = entry.get_redirect_entry()
            html = bytes(entry.get_item().content).decode("utf-8", "replace")
            return entry.title, html
        except KeyError:
            continue
        except Exception as e:
            log.warning("zim read %s: %s", path, e)
            return None
    return None


async def crawl4ai_html(url: str) -> tuple[int, str] | None:
    if not config.CRAWL4AI_URL:
        return None
    headers = {}
    if config.CRAWL4AI_TOKEN:
        headers["Authorization"] = "Bearer " + config.CRAWL4AI_TOKEN
    body = {
        "urls": [url],
        "browser_config": {"type": "BrowserConfig", "params": {"headless": True, "enable_stealth": True}},
        "crawler_config": {"type": "CrawlerRunConfig", "params": {"cache_mode": "bypass", "page_timeout": int(config.CRAWL4AI_TIMEOUT * 1000),
                                                                   "wait_until": "domcontentloaded", "remove_overlay_elements": True}},
    }
    try:
        async with httpx.AsyncClient(timeout=config.CRAWL4AI_TIMEOUT + 15) as c:
            r = await c.post(f"{config.CRAWL4AI_URL}/crawl", json=body, headers=headers)
            if r.status_code != 200:
                log.info("crawl4ai %s -> http %s %s", url, r.status_code, r.text[:200])
                return None
            data = r.json()
            res = (data.get("results") or [None])[0]
            if not res or not res.get("success", True):
                log.info("crawl4ai %s failed: %s", url, (res or {}).get("error_message", "")[:200])
                return None
            html = res.get("html") or res.get("cleaned_html") or ""
            if not html and isinstance(res.get("markdown"), dict):
                html = "<pre>" + (res["markdown"].get("raw_markdown") or "") + "</pre>"
            return int(res.get("status_code") or 200), html
    except Exception as e:
        log.info("crawl4ai %s error: %s", url, e)
        return None


_REDDIT = re.compile(r"^https?://(?:www\.|old\.)?reddit\.com/(r/[^/]+/comments/[^/]+)(?:/[^/?#]*)?/?")


def reddit_json(url: str) -> tuple[str, str] | None:
    m = _REDDIT.match(url)
    if not m:
        return None
    from curl_cffi import requests as curl
    r = curl.get(f"https://www.reddit.com/{m.group(1)}.json", params={"limit": 40, "raw_json": 1},
                 impersonate="chrome", timeout=(config.CONNECT_TIMEOUT, config.FETCH_TIMEOUT))
    if r.status_code != 200:
        log.info("reddit json %s -> %s", url, r.status_code)
        return None
    data = r.json()
    post = data[0]["data"]["children"][0]["data"]
    parts = [f"# {post.get('title','')}", f"r/{post.get('subreddit','')} · u/{post.get('author','')} · score {post.get('score',0)}", "",
             post.get("selftext") or (post.get("url") or "")]
    comments = []
    for ch in data[1]["data"]["children"] if len(data) > 1 else []:
        d = ch.get("data") or {}
        if ch.get("kind") == "t1" and d.get("body"):
            comments.append((d.get("score", 0), d.get("author", ""), d["body"]))
    comments.sort(key=lambda c: -c[0])
    for score, author, body in comments[:15]:
        parts.append(f"\n---\n**u/{author}** (score {score}):\n{body}")
    return post.get("title", ""), "\n".join(parts)
