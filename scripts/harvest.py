#!/usr/bin/env python3
"""Channel A Concurrent Collectors + Deterministic 7-Factor Rule Scoring, Dedup & RRF Selection."""
from __future__ import annotations

import concurrent.futures
import html
import math
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

from _core import (
    ARCHETYPES,
    MODE_CONFIGS,
    PERSPECTIVES,
    RRF_K,
    SOURCES_CONFIG_PATH,
    detect_domain_pack,
    extract_domain,
    extract_source_family,
    load_effective_source_matrix,
    log1p_safe,
    normalize_archetype,
    parse_date_utc,
    recency_decay_score,
    text_similarity,
)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "application/json, application/xml, text/xml, */*",
}
ATOM_NS = "{http://www.w3.org/2005/Atom}"
RSS1_NS = "{http://purl.org/rss/1.0/}"
DC_NS = "{http://purl.org/dc/elements/1.1/}"
PRISM_NS = "{http://prismstandard.org/namespaces/basic/2.0/}"
CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}"
URL_DATE_RE = re.compile(r"/(20\d{2})[-/](\d{2})[-/](\d{2})(?:/|$)")
RSS_STOPWORDS = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "into", "about", "over", "new", "best", "top",
    "guide", "review", "reviews", "report", "analysis", "comparison", "2024", "2025", "2026", "2027",
    "how", "what", "why", "对比", "指南", "评测", "报告", "分析", "推荐", "最新", "2025年", "2026年",
})
TECH_RSS_CATS = frozenset({"ai", "engineering", "security"})


def _clean_text(raw: Any, limit: int = 500) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(str(raw or "")))).strip()[:limit]


def _epoch_days_ago(days: int | None) -> int | None:
    return int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp()) if days and days > 0 else None


def _http_json(method: str, url: str, *, params: dict[str, Any] | None = None, json_body: dict[str, Any] | None = None, headers: dict[str, str] | None = None, timeout: int = 12) -> tuple[Any, str]:
    try:
        resp = requests.request(method, url, params=params, json=json_body, headers=headers or HEADERS, timeout=timeout)
        resp.raise_for_status()
        return resp.json(), ""
    except Exception as exc:
        return None, f"error: {exc}"


def _make_item(*, title: str, url: str, snippet: str, channel: str, rank: int, perspective: str = "domain_analysis", publisher: str = "", author: str = "", published_at: str = "", lang: str = "", engagement: dict[str, Any] | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {
        "title": title, "url": url, "snippet": snippet, "published_at": published_at,
        "channel": channel, "perspective": perspective, "rank": rank, "engagement": engagement or {},
    }
    for k, v in (("author", author), ("publisher", publisher), ("lang", lang)):
        if v:
            row[k] = v
    return row


def _extract_date_or_url_fallback(pub_raw: str, link: str) -> str:
    if dt := parse_date_utc(pub_raw):
        return dt.strftime("%Y-%m-%d")
    if m := URL_DATE_RE.search(link or ""):
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return ""


def _reconstruct_openalex_abstract(inv_idx: dict[str, list[int]] | None, limit: int = 500) -> str:
    if not isinstance(inv_idx, dict) or not inv_idx:
        return ""
    pairs = sorted((int(pos), str(word)) for word, positions in inv_idx.items() if isinstance(positions, list) for pos in positions)
    return _clean_text(" ".join(w for _, w in pairs), limit)


def harvest_hackernews(query: str, limit: int = 12, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    params: dict[str, Any] = {"query": query, "tags": "story", "hitsPerPage": min(50, max(10, limit * 2))}
    if since := _epoch_days_ago(days):
        params["numericFilters"] = f"created_at_i>{since}"
    data, err = _http_json("GET", "https://hn.algolia.com/api/v1/search", params=params)
    if err:
        return [], err
    items = [
        _make_item(
            title=_clean_text(h.get("title"), 240), url=h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}",
            snippet=_clean_text(h.get("story_text") or f"HN discussion: https://news.ycombinator.com/item?id={h.get('objectID')}", 500),
            author=str(h.get("author") or ""), publisher="Hacker News", published_at=str(h.get("created_at") or "")[:10],
            channel="hackernews", perspective="community_feedback", rank=i,
            engagement={"points": int(h.get("points") or 0), "comments": int(h.get("num_comments") or 0)},
        )
        for i, h in enumerate((data or {}).get("hits", [])[:limit], 1)
    ]
    return items, ("ok" if items else "empty")


def harvest_openalex(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    filters = ["type:article|preprint|review"]
    if days and days > 0:
        filters.append(f"from_publication_date:{(datetime.now(timezone.utc) - timedelta(days=days)).strftime('%Y-%m-%d')}")
    data, err = _http_json(
        "GET", "https://api.openalex.org/works",
        params={"search": query, "per-page": min(25, max(10, limit * 2)), "sort": "relevance_score:desc", "filter": ",".join(filters)},
        headers={"User-Agent": "deep-intel-curator/0.1 (mailto:research@example.org)"}, timeout=15,
    )
    if err:
        return [], err
    items: list[dict[str, Any]] = []
    for idx, w in enumerate((data or {}).get("results", []), 1):
        title = _clean_text(w.get("display_name") or w.get("title"), 240)
        oa, loc = w.get("open_access") or {}, w.get("primary_location") or {}
        url = (oa.get("oa_url") or loc.get("landing_page_url") or w.get("doi") or w.get("id") or "").strip()
        if not title or not url:
            continue
        venue = str((loc.get("source") or {}).get("display_name") or "OpenAlex")
        cited = int(w.get("cited_by_count") or 0)
        authors = [(a.get("author") or {}).get("display_name", "") for a in (w.get("authorships") or [])[:3] if isinstance(a, dict)]
        items.append(_make_item(
            title=title, url=url, snippet=_reconstruct_openalex_abstract(w.get("abstract_inverted_index"), 500) or f"{venue} ({cited} citations)",
            author=", ".join(a for a in authors if a), publisher=venue, published_at=str(w.get("publication_date") or "")[:10],
            channel="openalex", perspective="primary_official", rank=idx, engagement={"citations": cited},
        ))
        if len(items) >= limit:
            break
    return items, ("ok" if items else "empty")


def harvest_arxiv(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    phrase = " ".join(query.replace('"', " ").split())
    if not phrase:
        return [], "empty"
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)) if days else None

    def _run(expr: str, sort_by: str) -> list[dict[str, Any]]:
        resp = requests.get("https://export.arxiv.org/api/query", params={"search_query": expr, "start": 0, "max_results": max(limit * 2, 15) if days else limit, "sortBy": sort_by, "sortOrder": "descending"}, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        out = []
        for idx, e in enumerate(ET.fromstring(resp.text).findall(f"{ATOM_NS}entry"), 1):
            title, link, pub = _clean_text(e.findtext(f"{ATOM_NS}title"), 240), (e.findtext(f"{ATOM_NS}id") or "").strip(), (e.findtext(f"{ATOM_NS}published") or "")[:10]
            if cutoff and pub and (dt := parse_date_utc(pub)) and dt < cutoff:
                continue
            if title and link:
                authors = [a.findtext(f"{ATOM_NS}name") or "" for a in e.findall(f"{ATOM_NS}author")]
                out.append(_make_item(title=title, url=link.replace("http://", "https://"), snippet=_clean_text(e.findtext(f"{ATOM_NS}summary"), 600), author=", ".join(a for a in authors[:3] if a), publisher="arXiv", published_at=pub, channel="arxiv", perspective="primary_official", rank=idx))
        return out

    try:
        items = _run(f'all:"{phrase}"', "relevance")
        if not items and days:
            items = _run(f'all:"{phrase}"', "submittedDate")
        if not items and len(phrase.split()) > 1:
            items = _run(" AND ".join(f"all:{t}" for t in phrase.split()[:6]), "submittedDate" if days else "relevance")
        return items[:limit], ("ok" if items else "empty")
    except Exception as exc:
        return [], f"error: {exc}"


def harvest_github(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    q = f"{query} pushed:>={(datetime.now(timezone.utc) - timedelta(days=days)).strftime('%Y-%m-%d')}" if days else query
    hdrs = {**HEADERS, "Accept": "application/vnd.github+json"}
    if token := (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")):
        hdrs["Authorization"] = f"Bearer {token}"
    data, err = _http_json("GET", "https://api.github.com/search/repositories", params={"q": q, "sort": "stars", "order": "desc", "per_page": min(30, limit)}, headers=hdrs)
    if err:
        return [], err
    items = [
        _make_item(
            title=f"{r['full_name']}: {_clean_text(r.get('description'), 180)}", url=r["html_url"], snippet=_clean_text(r.get("description") or "", 500),
            author=(r.get("owner") or {}).get("login", ""), publisher="GitHub", published_at=str(r.get("pushed_at") or "")[:10],
            channel="github", perspective="primary_official", rank=i,
            engagement={"stars": int(r.get("stargazers_count") or 0), "forks": int(r.get("forks_count") or 0)},
        )
        for i, r in enumerate((data or {}).get("items", [])[:limit], 1)
    ]
    return items, ("ok" if items else "empty")


def harvest_hf_papers(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    rows, err = _http_json("GET", "https://huggingface.co/api/daily_papers", params={"limit": min(60, max(25, limit * 4))}, timeout=15)
    if err or not isinstance(rows, list):
        return [], err or "error: unexpected response"
    terms = [t.lower() for t in re.findall(r"[a-zA-Z0-9\u4e00-\u9fff]{2,}", query)]
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)) if days else None
    matched, fallback = [], []
    for idx, row in enumerate(rows, 1):
        paper = row.get("paper") or {}
        pid, title = paper.get("id") or "", _clean_text(row.get("title") or paper.get("title"), 240)
        summary, pub = _clean_text(row.get("summary") or paper.get("summary"), 600), str(row.get("publishedAt") or paper.get("publishedAt") or "")[:10]
        if not pid or not title or (cutoff and pub and (dt := parse_date_utc(pub)) and dt < cutoff):
            continue
        authors = [a.get("name", "") for a in (paper.get("authors") or []) if isinstance(a, dict)]
        it = _make_item(title=title, url=f"https://arxiv.org/abs/{pid}", snippet=summary, author=", ".join(a for a in authors[:3] if a), publisher="Hugging Face Daily Papers", published_at=pub, channel="hf_papers", perspective="primary_official", rank=idx, engagement={"upvotes": int(paper.get("upvotes") or row.get("upvotes") or 0), "comments": int(row.get("numComments") or 0)})
        (matched if (not terms or any(t in f"{title} {summary}".lower() for t in terms)) else fallback).append(it)
    chosen = matched[:limit] if matched else fallback[: min(limit, 5)]
    return chosen, ("ok" if chosen else "empty")


def harvest_reddit(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    t_param = "all" if days is None else ("week" if days <= 7 else ("month" if days <= 31 else ("year" if days <= 366 else "all")))
    children, last_err = [], ""
    for base in ("https://www.reddit.com/search.json", "https://old.reddit.com/search.json"):
        data, err = _http_json("GET", base, params={"q": query, "sort": "relevance", "t": t_param, "limit": min(25, limit)}, headers={"User-Agent": "deep-intel-curator/0.1"}, timeout=10)
        if not err and isinstance(data, dict):
            children, last_err = data.get("data", {}).get("children", []), ""
            break
        last_err = err
    if last_err and not children:
        return [], f"blocked_use_site_search: {last_err[:90]}"
    items = []
    for idx, ch in enumerate(children[:limit], 1):
        d = ch.get("data", {})
        c_ts = d.get("created_utc")
        items.append(_make_item(title=_clean_text(d.get("title"), 240), url=f"https://www.reddit.com{d['permalink']}" if d.get("permalink") else d.get("url", ""), snippet=_clean_text(d.get("selftext") or d.get("title"), 500), author=str(d.get("author") or ""), publisher=f"r/{d.get('subreddit', 'reddit')}", published_at=datetime.fromtimestamp(c_ts, tz=timezone.utc).strftime("%Y-%m-%d") if c_ts else "", channel="reddit", perspective="community_feedback", rank=idx, engagement={"score": int(d.get("score") or 0), "num_comments": int(d.get("num_comments") or 0)}))
    return items, ("ok" if items else "empty")


def harvest_v2ex(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    params: dict[str, Any] = {"q": " ".join(query.replace('"', " ").split()), "size": min(40, max(10, limit)), "sort": "sumup", "operator": "and"}
    if since := _epoch_days_ago(days):
        params["gte"] = since
    data, err = _http_json("GET", "https://www.sov2ex.com/api/search", params=params, timeout=15)
    if err:
        return [], err
    items = []
    for idx, hit in enumerate((data.get("hits", []) if isinstance(data, dict) else [])[:limit], 1):
        src = hit.get("_source") or {}
        if (tid := src.get("id")) is None:
            continue
        cr = src.get("created")
        pub = datetime.fromtimestamp(cr, tz=timezone.utc).strftime("%Y-%m-%d") if isinstance(cr, (int, float)) else (cr[:10] if isinstance(cr, str) else "")
        items.append(_make_item(title=_clean_text(src.get("title"), 240), url=f"https://www.v2ex.com/t/{tid}", snippet=_clean_text(src.get("content"), 500), author=str(src.get("member") or ""), publisher="V2EX", published_at=pub, lang="zh", channel="v2ex", perspective="community_feedback", rank=idx, engagement={"replies": int(src.get("replies") or 0)}))
    return items, ("ok" if items else "empty")


def harvest_juejin(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    body = {"key_word": query, "id_type": 2, "cursor": "0", "limit": min(20, max(10, limit)), "search_type": 0, "sort_type": 1 if days and days <= 45 else 0, "version": 1}
    payload, err = _http_json("POST", "https://api.juejin.cn/search_api/v1/search?aid=2608&spider=0", json_body=body, headers={**HEADERS, "Content-Type": "application/json"}, timeout=15)
    if err:
        return [], err
    if (payload or {}).get("err_no") != 0:
        return [], f"error: {payload.get('err_msg') or payload.get('err_no')}"
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)) if days else None
    items = []
    for idx, row in enumerate((payload or {}).get("data") or [], 1):
        model = row.get("result_model") or {}
        info = model.get("article_info") or {}
        if not (aid := info.get("article_id")):
            continue
        pub = ""
        if ctime := info.get("ctime"):
            try:
                dt = datetime.fromtimestamp(int(ctime), tz=timezone.utc)
                if cutoff and dt < cutoff:
                    continue
                pub = dt.strftime("%Y-%m-%d")
            except Exception:
                pass
        items.append(_make_item(title=_clean_text(info.get("title"), 240), url=f"https://juejin.cn/post/{aid}", snippet=_clean_text(info.get("brief_content"), 500), author=str((model.get("author_user_info") or {}).get("user_name", "")), publisher="掘金", published_at=pub, lang="zh", channel="juejin", perspective="community_feedback", rank=idx, engagement={"likes": int(info.get("digg_count") or 0), "comments": int(info.get("comment_count") or 0), "saves": int(info.get("collect_count") or 0), "views": int(info.get("view_count") or 0)}))
        if len(items) >= limit:
            break
    return items, ("ok" if items else "empty")


def harvest_devto(query: str, limit: int = 8, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    params: dict[str, Any] = {"per_page": min(20, max(10, limit * 2))}
    if query.split() and (tag := re.sub(r"[^a-z0-9]", "", query.lower().split()[0])):
        params["tag"] = tag
    if days:
        params["top"] = max(1, min(365, days))
    rows, err = _http_json("GET", "https://dev.to/api/articles", params=params)
    if err:
        return [], err
    terms = [t.lower() for t in re.findall(r"[a-zA-Z0-9\u4e00-\u9fff]{2,}", query)]
    items = []
    for idx, r in enumerate(rows or [], 1):
        title, desc = _clean_text(r.get("title"), 240), _clean_text(r.get("description"), 500)
        if terms and not any(t in f"{title} {desc} {' '.join(r.get('tag_list') or [])}".lower() for t in terms):
            continue
        items.append(_make_item(title=title, url=r.get("url", ""), snippet=desc, author=(r.get("user") or {}).get("name", ""), publisher="Dev.to", published_at=str(r.get("published_at") or "")[:10], channel="devto", rank=idx, engagement={"reactions": int(r.get("positive_reactions_count") or 0), "comments": int(r.get("comments_count") or 0)}))
        if len(items) >= limit:
            break
    return items, ("ok" if items else "empty")


def _parse_feed_xml(xml_text: str, source_name: str, default_lang: str) -> list[dict[str, Any]]:
    def _row(idx: int, title: str, link: str, desc: str, pub_raw: str) -> dict[str, Any]:
        return _make_item(title=title, url=link.strip(), snippet=desc, publisher=source_name, published_at=_extract_date_or_url_fallback(pub_raw, link), lang=default_lang, channel="rss", rank=idx)

    try:
        import feedparser  # type: ignore

        return [_row(idx, t, ln, _clean_text(getattr(e, "summary", "") or getattr(e, "description", ""), 500), getattr(e, "published", "") or getattr(e, "updated", "") or getattr(e, "date", "")) for idx, e in enumerate(feedparser.parse(xml_text).entries, 1) if (t := _clean_text(getattr(e, "title", ""), 240)) and (ln := (getattr(e, "link", "") or "").strip())]
    except ImportError:
        pass

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    if rss_items := root.findall(".//item"):
        return [_row(i, t, ln, _clean_text(n.findtext("description") or n.findtext(f"{CONTENT_NS}encoded"), 500), n.findtext("pubDate") or n.findtext(f"{DC_NS}date") or n.findtext("published") or "") for i, n in enumerate(rss_items, 1) if (t := _clean_text(n.findtext("title"), 240)) and (ln := (n.findtext("link") or "").strip())]
    if rdf_items := root.findall(f".//{RSS1_NS}item"):
        return [_row(i, t, ln, _clean_text(n.findtext(f"{RSS1_NS}description") or n.findtext(f"{CONTENT_NS}encoded"), 500), n.findtext(f"{DC_NS}date") or n.findtext(f"{PRISM_NS}publicationDate") or "") for i, n in enumerate(rdf_items, 1) if (t := _clean_text(n.findtext(f"{RSS1_NS}title"), 240)) and (ln := (n.findtext(f"{RSS1_NS}link") or n.attrib.get("{http://www.w3.org/1999/02/22-rdf-syntax-ns#}about") or "").strip())]
    out = []
    for idx, e in enumerate(root.findall(f".//{ATOM_NS}entry"), 1):
        title, links = _clean_text(e.findtext(f"{ATOM_NS}title"), 240), e.findall(f"{ATOM_NS}link")
        link = next((ln.attrib.get("href", "") for ln in links if ln.attrib.get("href") and ln.attrib.get("rel", "alternate") == "alternate"), "") or next((ln.attrib.get("href", "") for ln in links if ln.attrib.get("href")), "")
        if title and link:
            out.append(_row(idx, title, link, _clean_text(e.findtext(f"{ATOM_NS}summary") or e.findtext(f"{ATOM_NS}content"), 500), e.findtext(f"{ATOM_NS}published") or e.findtext(f"{ATOM_NS}updated") or ""))
    return out


def harvest_rss(query: str, limit: int = 20, days: int | None = None, *, zh_query: str | None = None, domain_pack: str = "universal", discovered_platforms: dict[str, dict[str, Any]] | None = None, rss_feeds: list[dict[str, Any]] | None = None, keyword_filter: bool = True) -> tuple[list[dict[str, Any]], str]:
    sources = [s for s in (rss_feeds or []) if str(s.get("feed_url") or "").startswith(("http://", "https://"))]
    disc_feeds = [
        {"name": p.get("name", d), "url": f"https://{d}", "feed_url": fu, "category": "run_discovered", "lang": p.get("lang", "en"), "tier": "S" if float(p.get("authority", 7.0)) >= 9.0 else "A"}
        for d, p in (discovered_platforms or {}).items() if (fu := str(p.get("feed_url") or "").strip()).startswith(("http://", "https://"))
    ]
    if domain_pack == "universal":
        sources = [s for s in sources if str(s.get("category", "")).lower() not in TECH_RSS_CATS]
    sources = disc_feeds + sources
    if not sources:
        return [], "empty"

    def _terms(q_str: str) -> tuple[list[str], int]:
        raw_t = [t.lower() for t in re.findall(r"[a-zA-Z0-9\u4e00-\u9fff]{2,}", q_str or "")]
        final_t = [t for t in raw_t if t not in RSS_STOPWORDS and not re.fullmatch(r"20\d{2}", t)] or raw_t
        return final_t, (2 if len(final_t) >= 4 else 1)

    en_t, en_min = _terms(query)
    zh_t, zh_min = _terms(f"{zh_query or ''} {query}".strip()) if zh_query else (en_t, en_min)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)) if days else None

    def _fetch_one(src: dict[str, Any]) -> list[dict[str, Any]]:
        try:
            resp = requests.get(src["feed_url"], headers=HEADERS, timeout=10)
            resp.raise_for_status()
            resp.encoding = resp.apparent_encoding or "utf-8"
            parsed = _parse_feed_xml(resp.text, src.get("name", "RSS"), src.get("lang", "en"))
        except Exception:
            return []
        use_t, use_min = (zh_t, zh_min) if str(src.get("lang", "")).lower() == "zh" else (en_t, en_min)
        matched = []
        for it in parsed[:15]:
            if cutoff and it.get("published_at") and (dt := parse_date_utc(it["published_at"])) and dt < cutoff:
                continue
            if keyword_filter and use_t and sum(1 for t in use_t if t in f"{it['title']} {it['snippet']}".lower()) < use_min:
                continue
            if src.get("tier") == "S":
                it["perspective"] = "primary_official"
            matched.append(it)
        return matched[:5]

    all_items: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for fut in concurrent.futures.as_completed([pool.submit(_fetch_one, s) for s in sources[:24]]):
            try:
                all_items.extend(fut.result())
            except Exception:
                pass
    return all_items[:limit], ("ok" if all_items else "empty")


def harvest_searxng(query: str, limit: int = 12, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    base = os.environ.get("SEARXNG_URL", "").rstrip("/")
    if not base:
        return [], "unconfigured"
    params: dict[str, Any] = {"q": query, "format": "json", **({"time_range": "week" if days <= 7 else ("month" if days <= 31 else "year")} if days else {})}
    data, err = _http_json("GET", f"{base}/search", params=params)
    return ([], err) if err else ([_make_item(title=_clean_text(r.get("title"), 240), url=r["url"], snippet=_clean_text(r.get("content"), 500), published_at=str(r.get("publishedDate") or "")[:10], channel="searxng", rank=i) for i, r in enumerate((data or {}).get("results", [])[:limit], 1) if r.get("url")], "ok")


def harvest_tavily(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    key = os.environ.get("TAVILY_API_KEY", "").strip()
    if not key:
        return [], "unconfigured"
    data, err = _http_json("POST", "https://api.tavily.com/search", json_body={"api_key": key, "query": query, "search_depth": "advanced", "max_results": limit, **({"days": days} if days else {})}, timeout=15)
    return ([], err) if err else ([_make_item(title=_clean_text(r.get("title"), 240), url=r["url"], snippet=_clean_text(r.get("content"), 600), published_at=str(r.get("published_date") or "")[:10], channel="tavily", rank=i) for i, r in enumerate((data or {}).get("results", [])[:limit], 1) if r.get("url")], "ok")


def harvest_exa(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    key = os.environ.get("EXA_API_KEY", "").strip()
    if not key:
        return [], "unconfigured"
    body: dict[str, Any] = {"query": query, "numResults": limit, "type": "auto", "contents": {"highlights": {"maxCharacters": 500}}, **({"startPublishedDate": (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00.000Z")} if days else {})}
    data, err = _http_json("POST", "https://api.exa.ai/search", json_body=body, headers={"x-api-key": key, "Content-Type": "application/json"}, timeout=15)
    return ([], err) if err else ([_make_item(title=_clean_text(r.get("title"), 240), url=r["url"], snippet=_clean_text(" ".join(r.get("highlights") or []), 600), author=str(r.get("author") or ""), published_at=str(r.get("publishedDate") or "")[:10], channel="exa", rank=i) for i, r in enumerate((data or {}).get("results", [])[:limit], 1) if r.get("url")], "ok")


def harvest_brave(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    key = os.environ.get("BRAVE_API_KEY", "").strip()
    if not key:
        return [], "unconfigured"
    params: dict[str, Any] = {"q": query, "count": min(20, limit), **({"freshness": "pw" if days <= 7 else ("pm" if days <= 31 else "py")} if days else {})}
    data, err = _http_json("GET", "https://api.search.brave.com/res/v1/web/search", params=params, headers={"X-Subscription-Token": key, "Accept": "application/json"})
    return ([], err) if err else ([_make_item(title=_clean_text(r.get("title"), 240), url=r["url"], snippet=_clean_text(r.get("description"), 500), published_at=str(r.get("page_age") or "")[:10], channel="brave", rank=i) for i, r in enumerate(((data or {}).get("web") or {}).get("results", [])[:limit], 1) if r.get("url")], "ok")


COLLECTORS = {
    "hackernews": harvest_hackernews, "arxiv": harvest_arxiv, "openalex": harvest_openalex,
    "hf_papers": harvest_hf_papers, "github": harvest_github, "reddit": harvest_reddit,
    "v2ex": harvest_v2ex, "juejin": harvest_juejin, "devto": harvest_devto, "rss": harvest_rss,
    "searxng": harvest_searxng, "tavily": harvest_tavily, "exa": harvest_exa, "brave": harvest_brave,
}
DEFAULT_TECH_CHANNELS = ["hackernews", "arxiv", "hf_papers", "github", "v2ex", "juejin", "rss"]


def harvest_channels(
    query: str, *, zh_query: str | None = None, channels_arg: str = "default", intent: str = "general",
    domain_pack: str = "universal", run_dir: Path | None = None, limit: int = 10, days: int | None = None,
    perspective: str | None = None, no_rss_filter: bool = False,
) -> dict[str, Any]:
    matrix = load_effective_source_matrix(domain_pack=domain_pack, run_dir=run_dir)
    bundle = (matrix.get("intent_bundles") or {}).get(intent) or (matrix.get("intent_bundles") or {}).get("general") or {}
    discovered = matrix.get("discovered_platforms") or {}
    zh_q = (zh_query or "").strip() or query
    recommended: list[str] = []

    if channels_arg == "default":
        default_ch = ["openalex", "rss"] if matrix["active_domain_pack"] == "universal" else DEFAULT_TECH_CHANNELS
        channels = [c for c in (bundle.get("channel_a") or default_ch) if c in COLLECTORS]
        for dom, prof in list(discovered.items())[:6]:
            recommended.append(f"site:{dom} {zh_q if str(prof.get('lang', '')).lower() == 'zh' else query}")
        for lk, lsites in (bundle.get("channel_b_sites") or {}).items():
            for se in lsites:
                qs = f"{se} {zh_q if lk == 'zh' else query}"
                if qs not in recommended:
                    recommended.append(qs)
        for env_k, ch in (("SEARXNG_URL", "searxng"), ("TAVILY_API_KEY", "tavily"), ("EXA_API_KEY", "exa"), ("BRAVE_API_KEY", "brave")):
            if os.environ.get(env_k) and ch not in channels:
                channels.append(ch)
    else:
        channels = [c.strip().lower() for c in channels_arg.split(",") if c.strip()]
        if "all" in channels:
            channels = list(COLLECTORS.keys())
    if unknown := [c for c in channels if c not in COLLECTORS]:
        raise SystemExit(f"ERROR: Unknown channel(s): {unknown}. Valid: {sorted(COLLECTORS)}")

    def _run(ch: str) -> tuple[str, list[dict[str, Any]], str]:
        if ch == "rss":
            items, st = harvest_rss(query, limit=limit, days=days, zh_query=zh_query, domain_pack=matrix["active_domain_pack"], discovered_platforms=discovered, rss_feeds=matrix.get("rss_feeds"), keyword_filter=not no_rss_filter)
        else:
            items, st = COLLECTORS[ch](zh_q if ch in {"v2ex", "juejin"} else query, limit=limit, days=days)
        if perspective:
            for it in items:
                it["perspective"] = perspective
        return ch, items, st

    all_items: list[dict[str, Any]] = []
    report: dict[str, dict[str, Any]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(1, len(channels)))) as pool:
        for fut in concurrent.futures.as_completed([pool.submit(_run, ch) for ch in channels]):
            ch, items, st = fut.result()
            report[ch] = {"status": st, "count": len(items)}
            all_items.extend(items)
    return {"domain_pack": matrix["active_domain_pack"], "channels": channels, "channel_report": report, "items": all_items, "recommended_channel_b": recommended}


# ---------------------------------------------------------------------------
# Stage 3a Deterministic 7-Factor Rule Scoring, Dedup, RRF & Top-K Selection
# ---------------------------------------------------------------------------

SOURCE_FACTORS = ("authority", "comprehensiveness", "discussion_volume", "info_volume", "signal_to_noise", "timeliness", "verifiability")
DEFAULT_FACTOR_WEIGHTS = {"authority": 0.22, "comprehensiveness": 0.16, "discussion_volume": 0.14, "info_volume": 0.10, "signal_to_noise": 0.16, "timeliness": 0.10, "verifiability": 0.12}
ENGAGEMENT_WEIGHTS: dict[str, list[tuple[str, float]]] = {
    "hackernews": [("points", 0.55), ("comments", 0.45)], "hf_papers": [("upvotes", 0.65), ("comments", 0.35)],
    "openalex": [("citations", 1.0)], "reddit": [("score", 0.55), ("num_comments", 0.45)],
    "github": [("stars", 0.65), ("forks", 0.20), ("comments", 0.15)], "v2ex": [("replies", 1.0)],
    "juejin": [("likes", 0.40), ("comments", 0.25), ("saves", 0.15), ("views", 0.20)],
    "devto": [("reactions", 0.60), ("comments", 0.40)], "x": [("likes", 0.55), ("reposts", 0.25), ("replies", 0.20)],
    "youtube": [("views", 0.50), ("likes", 0.35), ("comments", 0.15)],
}
PLATFORM_LOG_REF = {"hackernews": 6.2, "hf_papers": 4.8, "openalex": 6.5, "reddit": 7.6, "github": 9.2, "v2ex": 4.8, "juejin": 6.8, "devto": 5.5, "x": 9.2, "youtube": 10.3}
NO_ENGAGEMENT_PARITY = frozenset({
    "arxiv.org", "openreview.net", "semanticscholar.org", "paperswithcode.com", "pubmed.ncbi.nlm.nih.gov",
    "clinicaltrials.gov", "who.int", "sec.gov", "federalreserve.gov", "worldbank.org", "imf.org",
    "openai.com", "deepmind.google", "anthropic.com", "ai.meta.com", "nature.com", "science.org",
    "thelancet.com", "nejm.org", "ieee.org", "acm.org", "lilianweng.github.io", "martinfowler.com",
    "simonwillison.net", "interconnects.ai", "importai.substack.com", "semianalysis.com", "metr.org",
    "reuters.com", "arstechnica.com", "technologyreview.com", "ft.com", "caixin.com",
})
CLICKBAIT_RE = [re.compile(r"(?i)\b(shocking|unbelievable|you won't believe|secret trick|10x overnight|miracle)\b"), re.compile(r"(震惊|重磅炸弹|彻夜难眠|全网疯传|不转不是|竟然|惊呆|割韭菜必看|太可怕了)")]
PROMO_RE = [re.compile(r"(?i)\b(promo code|coupon code|affiliate link|sponsored post|limited[- ]time offer|buy now)\b"), re.compile(r"(限时免费领取|私信领|回复领取|优惠码|加微信领|免费领资料|软广|推广合作|点击下方链接领)")]
SIGNAL_RE = [
    re.compile(r"\b\d+(?:\.\d+)?%"),
    re.compile(r"\b(?:benchmark|ablation|latency|throughput|dataset|github\.com|arxiv|doi|rfc|clinical|trial|filing|standard|iso\s*\d+|v\d+\.\d+)\b", re.I),
    re.compile(r"(实测|基准测试|源码|架构|论文|财报|年报|临床|国标|法条|数据对比|统计|复现|避坑|拆解|测评)"),
]
PRIMARY_URL_RE = re.compile(r"(?:arxiv\.org/(?:abs|pdf)/|openreview\.net/forum|github\.com/[^/]+/[^/]+(?:/releases)?|doi\.org/|pubmed\.ncbi|clinicaltrials\.gov|/whitepaper|/guidelines|/regulation|/annual[-_]report|/filing|/spec/|/rfc\d+)", re.I)
_STRUCTURED_DOMS = frozenset({"github.com", "gitlab.com", "huggingface.co", "paperswithcode.com", "producthunt.com", "clinicaltrials.gov", "statista.com", "worldbank.org", "imf.org", "wikipedia.org"})
_PRIMARY_DOMS = frozenset({"arxiv.org", "openreview.net", "semanticscholar.org", "nature.com", "science.org", "thelancet.com", "nejm.org", "ieee.org", "acm.org", "pubmed.ncbi.nlm.nih.gov", "who.int", "sec.gov"})
_COMMUNITY_DOMS = frozenset({"news.ycombinator.com", "reddit.com", "v2ex.com", "linux.do", "zhihu.com", "xiaohongshu.com", "juejin.cn", "bilibili.com", "lobste.rs", "stackoverflow.com", "x.com", "twitter.com", "dev.to", "xueqiu.com", "jisilu.cn", "smzdm.com", "douban.com", "quora.com"})


def root_domain_of(domain: str) -> str:
    parts = [p for p in (domain or "").lower().split(".") if p]
    if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "gov", "edu", "ac", "net"}:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else (domain or "").lower()


def resolve_factor_weights(matrix: dict[str, Any], intent: str = "general") -> dict[str, float]:
    raw_w = (matrix.get("intent_factor_weights") or {}).get(intent) or matrix.get("factor_weights") or DEFAULT_FACTOR_WEIGHTS
    weights = {f: float(raw_w.get(f, DEFAULT_FACTOR_WEIGHTS[f])) for f in SOURCE_FACTORS}
    total = sum(weights.values()) or 1.0
    return {f: weights[f] / total for f in SOURCE_FACTORS}


def compute_platform_index(prof: dict[str, Any], weights: dict[str, float], intent: str = "general") -> tuple[float, float, dict[str, float]]:
    factors = {k: float(prof.get(k, 7.0)) for k in SOURCE_FACTORS}
    weighted_10 = sum(factors[k] * float(weights.get(k, 0.0)) for k in SOURCE_FACTORS)
    affinity = 0.0
    if intent and intent != "general" and (bf := [str(x).strip() for x in (prof.get("best_for") or [])]):
        affinity = 0.45 if bf[0] == intent else (0.15 if intent in bf else -0.65)
    cal = min(10.0, max(1.0, weighted_10 + affinity))
    return round(cal * 10.0, 2), round(min(20.0, max(5.0, cal * 2.0)), 2), factors


def _suffixes(domain: str) -> list[str]:
    parts = domain.split(".") if domain else []
    return [domain, *(".".join(parts[i:]) for i in range(1, len(parts) - 1))] if parts else []


def _match_key(domain: str, mapping: dict[str, Any]) -> Any:
    return next((mapping[k] for k in _suffixes(domain) if k in mapping), None)


def _match_set(domain: str, s: set[str] | frozenset[str]) -> bool:
    return any(k in s for k in _suffixes(domain))


def infer_source_archetype(domain: str, url: str, platforms: dict[str, dict[str, Any]]) -> str:
    if isinstance(prof := _match_key(domain, platforms), dict) and prof.get("archetype"):
        return normalize_archetype(prof.get("archetype"))
    d, u = (domain or "").lower(), (url or "").lower()
    if d in _STRUCTURED_DOMS or any(t in u for t in ("/benchmark", "/dataset", "/filing", "/annual-report", "/specs", "/database", "/data/")):
        return "structured_data_artifacts"
    if d in _PRIMARY_DOMS or d.endswith((".gov", ".gov.cn", ".edu", ".edu.cn", ".ac.uk", ".int")) or d.startswith(("docs.", "developer.", "developers.", "spec.", "research.", "standards.")) or any(t in u for t in ("/whitepaper", "/guidelines", "/regulation", "/standard", "/rfc")):
        return "primary_authoritative"
    if d in _COMMUNITY_DOMS or any(t in u for t in ("/forum", "/community", "/discuss", "/t/topic", "/question/", "/comments/")):
        return "community_practitioner"
    return "deep_editorial"


def score_and_select(
    raw_items: list[dict[str, Any]], *, mode: str, anchor_date: str, intent: str = "general",
    domain_pack: str = "auto", run_dir: Path | None = None, config_path: Path = SOURCES_CONFIG_PATH,
    half_life_override: float | None = None, dedup_threshold: float = 0.72, top_k_override: int | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cfg = MODE_CONFIGS[mode]
    half_life = half_life_override if half_life_override is not None else float(cfg["half_life_days"])
    top_k = top_k_override if top_k_override is not None else int(cfg["top_k_fetch"])
    min_per_persp, max_per_family, max_per_root = int(cfg["min_per_perspective"]), int(cfg["max_per_domain"]), max(3, math.ceil(top_k * 0.28))

    pack = detect_domain_pack(" ".join(f"{r.get('title', '')} {r.get('domain', '')}" for r in raw_items[:15]), "auto", config_path) if domain_pack == "auto" else domain_pack
    eff = load_effective_source_matrix(domain_pack=pack, run_dir=run_dir, config_path=config_path)
    tiers, platforms, fweights = eff["tiers"], eff["platforms"], resolve_factor_weights(eff, intent)

    tier_map: dict[str, str] = {str(dom).strip().lower(): lbl for tk, lbl in (("tier_s", "S"), ("tier_a", "A"), ("tier_b", "B"), ("tier_c", "C")) for dom in (tiers.get(tk) or [])}
    rank_ord = {"S": 4, "A": 3, "B": 2, "C": 1}
    for src in eff.get("rss_feeds") or []:
        if dom := extract_domain(src.get("url") or src.get("feed_url") or ""):
            t = str(src.get("tier", "A")).upper()
            if t in rank_ord and (dom not in tier_map or rank_ord[t] > rank_ord[tier_map[dom]]):
                tier_map[dom] = t
    blacklist = {str(d).strip().lower() for d in (tiers.get("blacklist") or [])}

    dropped, eligible = [], []
    for row in raw_items:
        dom = row.get("domain") or extract_domain(row.get("raw_url", ""))
        if _match_set(dom, blacklist):
            dropped.append({"source_id": row["source_id"], "raw_url": row.get("raw_url", ""), "domain": dom, "title": row.get("title", ""), "drop_stage": "rule_blacklist", "drop_reason": f"Blacklisted content farm / low-signal domain: {dom}"})
            continue
        arch = infer_source_archetype(dom, row.get("raw_url", ""), platforms)
        prof = _match_key(dom, platforms)
        tier = _match_key(dom, tier_map)
        if tier is None:
            if isinstance(prof, dict):
                af = float(prof.get("authority", 7.0))
                tier = "S" if af >= 9.0 else ("A" if af >= 7.6 else ("B" if af >= 6.0 else "C"))
            elif dom.endswith((".gov", ".gov.cn", ".edu", ".edu.cn", ".ac.uk", ".int")) or dom.startswith(("docs.", "developer.", "developers.", "spec.", "research.", "standards.")):
                tier = "S"
            elif any(t in row.get("raw_url", "").lower() for t in ("/docs/", "/whitepaper", "/guidelines", "/releases/tag/", "/annual-report")):
                tier = "A"
            else:
                tier = "C"
        if isinstance(prof, dict):
            c100, auth_pts, factors = compute_platform_index(prof, fweights, intent=intent)
        else:
            auth_pts = {"S": 19.0, "A": 15.0, "B": 11.0, "C": 6.0}[tier]
            c100, factors = round(auth_pts * 5.0, 2), None
        eligible.append({
            **row, "domain": dom, "root_domain": root_domain_of(dom),
            "source_family": row.get("source_family") or extract_source_family(row.get("raw_url", ""), row.get("publisher")),
            "domain_tier": tier, "source_archetype": arch, "source_index_100": c100, "scoring_intent": intent, "_auth_pts": auth_pts,
            **({"source_factors": factors} if factors else {}),
        })

    eligible.sort(key=lambda x: (-x["_auth_pts"], -int(x.get("corroboration_count", 1)), -len(x.get("snippet", "")), x["source_id"]))
    clustered: list[dict[str, Any]] = []
    for item in eligible:
        ct = f"{item.get('title', '')} {item.get('snippet', '')[:160]}".strip()
        rep = next((r for r in clustered if ct and text_similarity(ct, f"{r.get('title', '')} {r.get('snippet', '')[:160]}".strip()) >= dedup_threshold), None)
        if rep is not None:
            new_ch = [ch for ch in item.get("channels_seen", []) if ch not in rep["channels_seen"]]
            if new_ch or item.get("domain_tier") in {"S", "A"}:
                rep["corroboration_count"] = int(rep.get("corroboration_count", 1)) + 1
            else:
                rep["syndicated_clones_collapsed"] = int(rep.get("syndicated_clones_collapsed", 0)) + 1
            rep["channels_seen"].extend(new_ch)
            rep["perspectives_seen"].extend(p for p in item.get("perspectives_seen", []) if p not in rep["perspectives_seen"])
            for sk, rk in (item.get("stream_ranks") or {}).items():
                if sk not in rep.setdefault("stream_ranks", {}) or rk < rep["stream_ranks"][sk]:
                    rep["stream_ranks"][sk] = rk
            dropped.append({"source_id": item["source_id"], "raw_url": item.get("raw_url", ""), "domain": item.get("domain", ""), "title": item.get("title", ""), "drop_stage": "near_duplicate", "drop_reason": f"Near-duplicate collapsed into {rep['source_id']} ({rep['domain']})"})
        else:
            clustered.append(item)

    raw_rrf = {
        it["source_id"]: sum(1.0 / (RRF_K + max(1, int(rk))) for rk in (it.get("stream_ranks") or {"web:domain_analysis": 10}).values())
        * (1.0 + 0.25 * min(3, max(1, int(it.get("corroboration_count", 1))) - 1) + (0.15 if len(set(it.get("channels_seen") or [])) >= 2 else 0.0))
        for it in clustered
    }
    max_rrf = max(raw_rrf.values(), default=1.0) or 1.0
    scored = []
    for item in clustered:
        auth_pts = float(item.pop("_auth_pts"))
        rec_pts = recency_decay_score(item.get("published_at"), anchor_date, half_life_days=half_life, max_points=10.0)
        rrf_pts = round((raw_rrf.get(item["source_id"], 0.0) / max_rrf) * 7.0, 2)
        eng, best_norm = item.get("engagement") or {}, 0.0
        if eng:
            for ch in item.get("channels_seen") or ["web"]:
                if ws := ENGAGEMENT_WEIGHTS.get(ch):
                    if (wsum := sum(log1p_safe(eng.get(f)) * w for f, w in ws)) > 0:
                        best_norm = max(best_norm, min(1.0, wsum / PLATFORM_LOG_REF.get(ch, 7.6)))
            if best_norm == 0.0 and (gv := max((log1p_safe(eng.get(k)) for k in ("score", "points", "stars", "likes", "upvotes", "replies", "comments")), default=0.0)) > 0:
                best_norm = min(1.0, gv / 7.6)
        if best_norm > 0.0:
            eng_pts = round(best_norm * 8.0, 2)
        else:
            prof = _match_key(item["domain"], platforms)
            no_vote = isinstance(prof, dict) and prof.get("archetype") in {"primary_authoritative", "structured_data_artifacts", "deep_editorial"} and prof.get("access") != "api_keyless" and float(prof.get("authority", 0)) >= 7.5
            eng_pts = 3.2 if (no_vote or _match_set(item["domain"], NO_ENGAGEMENT_PARITY) or item["domain"].endswith((".edu", ".edu.cn", ".gov", ".gov.cn", ".int", ".ac.uk"))) else 0.0
        ce_pts = round(min(15.0, rrf_pts + eng_pts), 2)
        title, snip, u = item.get("title", ""), item.get("snippet", ""), item.get("raw_url", "")
        comb = f"{title} {snip}"
        sig = 2.4 + min(1.8, sum(bool(p.search(comb)) for p in SIGNAL_RE) * 0.65) + (0.45 if PRIMARY_URL_RE.search(u) else 0.0) + (0.35 if len(snip) >= 180 else 0.0)
        sig -= min(2.4, sum(bool(p.search(title)) for p in CLICKBAIT_RE) * 1.2) + min(2.4, sum(bool(p.search(comb)) for p in PROMO_RE) * 1.2) + (0.75 if len(title) < 8 else 0.0)
        sig_pts = round(min(5.0, max(0.0, sig)), 2)
        item["rule_score"] = round(min(50.0, auth_pts + rec_pts + ce_pts + sig_pts), 2)
        item["rule_score_breakdown"] = {"authority_7factor": auth_pts, "recency": rec_pts, "rrf_corroboration": rrf_pts, "engagement": eng_pts, "corroboration_engagement_capped": ce_pts, "signal_density": sig_pts}
        item["selected_for_fetch"] = False
        scored.append(item)
    scored.sort(key=lambda x: (-x["rule_score"], -int(x.get("corroboration_count", 1)), x["source_id"]))

    sel_ids: set[str] = set()
    fam_cnt: dict[str, int] = {}
    root_cnt: dict[str, int] = {}

    def _pick(c: dict[str, Any], *, enforce_root: bool = True) -> bool:
        sid, fam, root = c["source_id"], c.get("source_family") or c.get("domain", ""), c.get("root_domain") or root_domain_of(c.get("domain", ""))
        if sid in sel_ids or len(sel_ids) >= top_k or fam_cnt.get(fam, 0) >= max_per_family or (enforce_root and root_cnt.get(root, 0) >= max_per_root):
            return False
        sel_ids.add(sid)
        fam_cnt[fam] = fam_cnt.get(fam, 0) + 1
        root_cnt[root] = root_cnt.get(root, 0) + 1
        return True

    for persp in PERSPECTIVES:
        taken = 0
        for c in scored:
            if persp in (c.get("perspectives_seen") or []) and _pick(c):
                taken += 1
                if taken >= min_per_persp:
                    break
    for arch in ARCHETYPES:
        taken = sum(1 for c in scored if c["source_id"] in sel_ids and c.get("source_archetype") == arch)
        for c in scored:
            if taken >= 2:
                break
            if c.get("source_archetype") == arch and _pick(c):
                taken += 1
    for c in scored:
        if len(sel_ids) >= top_k:
            break
        _pick(c, enforce_root=True)
    min_viable = min(6, top_k, len(scored))
    if len(sel_ids) < min_viable:
        for c in scored:
            if len(sel_ids) >= min_viable:
                break
            _pick(c, enforce_root=False)
    for idx, c in enumerate(scored, 1):
        c["rule_rank"], c["selected_for_fetch"] = idx, (c["source_id"] in sel_ids)
    return scored, dropped
