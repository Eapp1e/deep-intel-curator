#!/usr/bin/env python3
"""Channel A Multi-Source Concurrent Harvester (Zero-Config Defaults + L1 Optional Adapters).

Built-in keyless collectors: hackernews, arxiv, openalex, hf_papers, github, reddit, v2ex, juejin, devto, rss.
Optional L1 env-gated adapters: searxng, tavily, exa, brave.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import html
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

from _common import (
    INTENTS,
    PERSPECTIVES,
    RESOURCES_DIR,
    detect_domain_pack,
    ensure_utf8_stdio,
    load_effective_source_matrix,
    load_profile,
    load_yaml,
    parse_date_utc,
    read_json,
    resolve_feed_url,
    run_state_dir,
)

ensure_utf8_stdio()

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
RSS_GENERIC_STOPWORDS = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "into", "about", "over", "new", "best", "top",
    "guide", "review", "reviews", "report", "analysis", "comparison", "2024", "2025", "2026", "2027",
    "how", "what", "why", "对比", "指南", "评测", "报告", "分析", "推荐", "最新", "2025年", "2026年",
})
TECH_ONLY_RSS_CATEGORIES = frozenset({"ai", "engineering", "security"})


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


def _make_item(
    *, title: str, url: str, snippet: str, channel: str, rank: int, perspective: str = "domain_analysis",
    publisher: str = "", author: str = "", published_at: str = "", lang: str = "", engagement: dict[str, Any] | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "title": title, "url": url, "snippet": snippet, "published_at": published_at,
        "channel": channel, "perspective": perspective, "rank": rank, "engagement": engagement or {},
    }
    if author:
        row["author"] = author
    if publisher:
        row["publisher"] = publisher
    if lang:
        row["lang"] = lang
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
            title=_clean_text(h.get("title"), 240),
            url=h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}",
            snippet=_clean_text(h.get("story_text") or f"HN discussion: https://news.ycombinator.com/item?id={h.get('objectID')}", 500),
            author=str(h.get("author") or ""), publisher="Hacker News", published_at=str(h.get("created_at") or "")[:10],
            channel="hackernews", perspective="community_feedback", rank=idx,
            engagement={"points": int(h.get("points") or 0), "comments": int(h.get("num_comments") or 0)},
        )
        for idx, h in enumerate((data or {}).get("hits", [])[:limit], 1)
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
        resp = requests.get(
            "https://export.arxiv.org/api/query",
            params={"search_query": expr, "start": 0, "max_results": max(limit * 2, 15) if days else limit, "sortBy": sort_by, "sortOrder": "descending"},
            headers=HEADERS, timeout=15,
        )
        resp.raise_for_status()
        out = []
        for idx, e in enumerate(ET.fromstring(resp.text).findall(f"{ATOM_NS}entry"), 1):
            title, link = _clean_text(e.findtext(f"{ATOM_NS}title"), 240), (e.findtext(f"{ATOM_NS}id") or "").strip()
            pub = (e.findtext(f"{ATOM_NS}published") or "")[:10]
            if cutoff and pub and (dt := parse_date_utc(pub)) and dt < cutoff:
                continue
            if title and link:
                authors = [a.findtext(f"{ATOM_NS}name") or "" for a in e.findall(f"{ATOM_NS}author")]
                out.append(_make_item(
                    title=title, url=link.replace("http://", "https://"), snippet=_clean_text(e.findtext(f"{ATOM_NS}summary"), 600),
                    author=", ".join(a for a in authors[:3] if a), publisher="arXiv", published_at=pub,
                    channel="arxiv", perspective="primary_official", rank=idx,
                ))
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
            title=f"{r['full_name']}: {_clean_text(r.get('description'), 180)}", url=r["html_url"],
            snippet=_clean_text(r.get("description") or "", 500), author=(r.get("owner") or {}).get("login", ""),
            publisher="GitHub", published_at=str(r.get("pushed_at") or "")[:10], channel="github", perspective="primary_official",
            rank=idx, engagement={"stars": int(r.get("stargazers_count") or 0), "forks": int(r.get("forks_count") or 0)},
        )
        for idx, r in enumerate((data or {}).get("items", [])[:limit], 1)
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
        summary = _clean_text(row.get("summary") or paper.get("summary"), 600)
        pub = str(row.get("publishedAt") or paper.get("publishedAt") or "")[:10]
        if not pid or not title or (cutoff and pub and (dt := parse_date_utc(pub)) and dt < cutoff):
            continue
        authors = [a.get("name", "") for a in (paper.get("authors") or []) if isinstance(a, dict)]
        it = _make_item(
            title=title, url=f"https://arxiv.org/abs/{pid}", snippet=summary, author=", ".join(a for a in authors[:3] if a),
            publisher="Hugging Face Daily Papers", published_at=pub, channel="hf_papers", perspective="primary_official",
            rank=idx, engagement={"upvotes": int(paper.get("upvotes") or row.get("upvotes") or 0), "comments": int(row.get("numComments") or 0)},
        )
        (matched if (not terms or any(t in f"{title} {summary}".lower() for t in terms)) else fallback).append(it)
    chosen = matched[:limit] if matched else fallback[: min(limit, 5)]
    return chosen, ("ok" if chosen else "empty")


def harvest_reddit(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    t_param = "all" if days is None else ("week" if days <= 7 else ("month" if days <= 31 else ("year" if days <= 366 else "all")))
    children, last_err = [], ""
    for base in ("https://www.reddit.com/search.json", "https://old.reddit.com/search.json"):
        data, err = _http_json("GET", base, params={"q": query, "sort": "relevance", "t": t_param, "limit": min(25, limit)}, headers={"User-Agent": "deep-intel-curator/0.1 (research skill)"}, timeout=10)
        if not err and isinstance(data, dict):
            children, last_err = data.get("data", {}).get("children", []), ""
            break
        last_err = err
    if last_err and not children:
        return [], f"blocked_use_site_search (site:reddit.com {query}): {last_err[:90]}"
    items = []
    for idx, ch in enumerate(children[:limit], 1):
        d = ch.get("data", {})
        c_ts = d.get("created_utc")
        items.append(_make_item(
            title=_clean_text(d.get("title"), 240),
            url=f"https://www.reddit.com{d['permalink']}" if d.get("permalink") else d.get("url", ""),
            snippet=_clean_text(d.get("selftext") or d.get("title"), 500), author=str(d.get("author") or ""),
            publisher=f"r/{d.get('subreddit', 'reddit')}", published_at=datetime.fromtimestamp(c_ts, tz=timezone.utc).strftime("%Y-%m-%d") if c_ts else "",
            channel="reddit", perspective="community_feedback", rank=idx,
            engagement={"score": int(d.get("score") or 0), "num_comments": int(d.get("num_comments") or 0)},
        ))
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
        items.append(_make_item(
            title=_clean_text(src.get("title"), 240), url=f"https://www.v2ex.com/t/{tid}", snippet=_clean_text(src.get("content"), 500),
            author=str(src.get("member") or ""), publisher="V2EX", published_at=pub, lang="zh",
            channel="v2ex", perspective="community_feedback", rank=idx, engagement={"replies": int(src.get("replies") or 0)},
        ))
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
        items.append(_make_item(
            title=_clean_text(info.get("title"), 240), url=f"https://juejin.cn/post/{aid}", snippet=_clean_text(info.get("brief_content"), 500),
            author=str((model.get("author_user_info") or {}).get("user_name", "")), publisher="掘金", published_at=pub, lang="zh",
            channel="juejin", perspective="community_feedback", rank=idx,
            engagement={"likes": int(info.get("digg_count") or 0), "comments": int(info.get("comment_count") or 0), "saves": int(info.get("collect_count") or 0), "views": int(info.get("view_count") or 0)},
        ))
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
        items.append(_make_item(
            title=title, url=r.get("url", ""), snippet=desc, author=(r.get("user") or {}).get("name", ""),
            publisher="Dev.to", published_at=str(r.get("published_at") or "")[:10], channel="devto", rank=idx,
            engagement={"reactions": int(r.get("positive_reactions_count") or 0), "comments": int(r.get("comments_count") or 0)},
        ))
        if len(items) >= limit:
            break
    return items, ("ok" if items else "empty")


def _parse_feed_xml(xml_text: str, source_name: str, default_lang: str) -> list[dict[str, Any]]:
    def _row(idx: int, title: str, link: str, desc: str, pub_raw: str) -> dict[str, Any]:
        return _make_item(
            title=title, url=link.strip(), snippet=desc, publisher=source_name,
            published_at=_extract_date_or_url_fallback(pub_raw, link), lang=default_lang, channel="rss", rank=idx,
        )

    try:
        import feedparser  # type: ignore

        return [
            _row(idx, t, ln, _clean_text(getattr(e, "summary", "") or getattr(e, "description", ""), 500), getattr(e, "published", "") or getattr(e, "updated", "") or getattr(e, "date", ""))
            for idx, e in enumerate(feedparser.parse(xml_text).entries, 1)
            if (t := _clean_text(getattr(e, "title", ""), 240)) and (ln := (getattr(e, "link", "") or "").strip())
        ]
    except ImportError:
        pass

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    if rss_items := root.findall(".//item"):
        return [
            _row(idx, t, ln, _clean_text(n.findtext("description") or n.findtext(f"{CONTENT_NS}encoded"), 500),
                 n.findtext("pubDate") or n.findtext(f"{DC_NS}date") or n.findtext("published") or n.findtext("updated") or "")
            for idx, n in enumerate(rss_items, 1)
            if (t := _clean_text(n.findtext("title"), 240)) and (ln := (n.findtext("link") or "").strip())
        ]
    if rdf_items := root.findall(f".//{RSS1_NS}item"):
        return [
            _row(idx, t, ln, _clean_text(n.findtext(f"{RSS1_NS}description") or n.findtext(f"{CONTENT_NS}encoded"), 500),
                 n.findtext(f"{DC_NS}date") or n.findtext(f"{PRISM_NS}publicationDate") or "")
            for idx, n in enumerate(rdf_items, 1)
            if (t := _clean_text(n.findtext(f"{RSS1_NS}title"), 240))
            and (ln := (n.findtext(f"{RSS1_NS}link") or n.attrib.get("{http://www.w3.org/1999/02/22-rdf-syntax-ns#}about") or "").strip())
        ]
    out = []
    for idx, e in enumerate(root.findall(f".//{ATOM_NS}entry"), 1):
        title = _clean_text(e.findtext(f"{ATOM_NS}title"), 240)
        links = e.findall(f"{ATOM_NS}link")
        link = next((ln.attrib.get("href", "") for ln in links if ln.attrib.get("href") and ln.attrib.get("rel", "alternate") == "alternate"), "") or next((ln.attrib.get("href", "") for ln in links if ln.attrib.get("href")), "")
        if title and link:
            out.append(_row(idx, title, link, _clean_text(e.findtext(f"{ATOM_NS}summary") or e.findtext(f"{ATOM_NS}content"), 500), e.findtext(f"{ATOM_NS}published") or e.findtext(f"{ATOM_NS}updated") or ""))
    return out


def harvest_rss_registry(
    query: str, limit: int = 20, days: int | None = None, *, zh_query: str | None = None, category: str | None = None,
    domain_pack: str = "universal", discovered_platforms: dict[str, dict[str, Any]] | None = None,
    registry_path: Path = RESOURCES_DIR / "sources_registry.yaml", keyword_filter: bool = True,
) -> tuple[list[dict[str, Any]], str]:
    reg, prof_cfg = load_yaml(registry_path, {}) or {}, load_profile()
    sources = [{**s, "feed_url": fu} for s in (reg.get("sources") or []) if (fu := resolve_feed_url(str(s.get("feed_url") or ""), prof_cfg))]
    disc_feeds = [
        {"name": p.get("name", d), "url": f"https://{d}", "feed_url": fu, "category": "run_discovered", "lang": p.get("lang", "en"), "tier": "S" if float(p.get("authority", 7.0)) >= 9.0 else "A"}
        for d, p in (discovered_platforms or {}).items() if (fu := resolve_feed_url(str(p.get("feed_url") or ""), prof_cfg))
    ]
    if category:
        cl = category.lower()
        sources = [s for s in sources if cl in str(s.get("category", "")).lower() or any(cl in str(t).lower() for t in (s.get("tags") or []))]
    elif domain_pack == "universal":
        sources = [s for s in sources if str(s.get("category", "")).lower() not in TECH_ONLY_RSS_CATEGORIES]
    sources = disc_feeds + sources
    if not sources:
        return [], "empty"

    def _terms(q_str: str) -> tuple[list[str], int]:
        raw_t = [t.lower() for t in re.findall(r"[a-zA-Z0-9\u4e00-\u9fff]{2,}", q_str or "")]
        final_t = [t for t in raw_t if t not in RSS_GENERIC_STOPWORDS and not re.fullmatch(r"20\d{2}", t)] or raw_t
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
    params: dict[str, Any] = {"q": query, "format": "json"}
    if days:
        params["time_range"] = "week" if days <= 7 else ("month" if days <= 31 else "year")
    data, err = _http_json("GET", f"{base}/search", params=params)
    if err:
        return [], err
    items = [_make_item(title=_clean_text(r.get("title"), 240), url=r["url"], snippet=_clean_text(r.get("content"), 500), published_at=str(r.get("publishedDate") or "")[:10], channel="searxng", rank=i) for i, r in enumerate((data or {}).get("results", [])[:limit], 1) if r.get("url")]
    return items, ("ok" if items else "empty")


def harvest_tavily(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    key = os.environ.get("TAVILY_API_KEY", "").strip()
    if not key:
        return [], "unconfigured"
    body: dict[str, Any] = {"api_key": key, "query": query, "search_depth": "advanced", "max_results": limit, **({"days": days} if days else {})}
    data, err = _http_json("POST", "https://api.tavily.com/search", json_body=body, timeout=15)
    if err:
        return [], err
    items = [_make_item(title=_clean_text(r.get("title"), 240), url=r["url"], snippet=_clean_text(r.get("content"), 600), published_at=str(r.get("published_date") or "")[:10], channel="tavily", rank=i) for i, r in enumerate((data or {}).get("results", [])[:limit], 1) if r.get("url")]
    return items, ("ok" if items else "empty")


def harvest_exa(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    key = os.environ.get("EXA_API_KEY", "").strip()
    if not key:
        return [], "unconfigured"
    body: dict[str, Any] = {"query": query, "numResults": limit, "type": "auto", "contents": {"highlights": {"maxCharacters": 500}}}
    if days:
        body["startPublishedDate"] = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00.000Z")
    data, err = _http_json("POST", "https://api.exa.ai/search", json_body=body, headers={"x-api-key": key, "Content-Type": "application/json"}, timeout=15)
    if err:
        return [], err
    items = [_make_item(title=_clean_text(r.get("title"), 240), url=r["url"], snippet=_clean_text(" ".join(r.get("highlights") or []), 600), author=str(r.get("author") or ""), published_at=str(r.get("publishedDate") or "")[:10], channel="exa", rank=i) for i, r in enumerate((data or {}).get("results", [])[:limit], 1) if r.get("url")]
    return items, ("ok" if items else "empty")


def harvest_brave(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    key = os.environ.get("BRAVE_API_KEY", "").strip()
    if not key:
        return [], "unconfigured"
    params: dict[str, Any] = {"q": query, "count": min(20, limit)}
    if days:
        params["freshness"] = "pw" if days <= 7 else ("pm" if days <= 31 else "py")
    data, err = _http_json("GET", "https://api.search.brave.com/res/v1/web/search", params=params, headers={"X-Subscription-Token": key, "Accept": "application/json"})
    if err:
        return [], err
    items = [_make_item(title=_clean_text(r.get("title"), 240), url=r["url"], snippet=_clean_text(r.get("description"), 500), published_at=str(r.get("page_age") or "")[:10], channel="brave", rank=i) for i, r in enumerate(((data or {}).get("web") or {}).get("results", [])[:limit], 1) if r.get("url")]
    return items, ("ok" if items else "empty")


COLLECTORS = {
    "hackernews": harvest_hackernews, "arxiv": harvest_arxiv, "openalex": harvest_openalex,
    "hf_papers": harvest_hf_papers, "github": harvest_github, "reddit": harvest_reddit,
    "v2ex": harvest_v2ex, "juejin": harvest_juejin, "devto": harvest_devto, "rss": harvest_rss_registry,
    "searxng": harvest_searxng, "tavily": harvest_tavily, "exa": harvest_exa, "brave": harvest_brave,
}
DEFAULT_CHANNELS = ["hackernews", "arxiv", "hf_papers", "github", "v2ex", "juejin", "rss"]


def cmd_harvest(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve() if args.run_dir else None
    man = read_json(run_state_dir(run_dir) / "run_manifest.json", {}) if run_dir else {}
    effective_intent = args.intent or (man or {}).get("intent") or "general"
    effective_pack = args.domain if args.domain and args.domain != "auto" else ((man or {}).get("domain_pack") or detect_domain_pack(args.query, "auto"))
    matrix = load_effective_source_matrix(domain_pack=effective_pack, run_dir=run_dir)
    bundle = (matrix.get("intent_bundles") or {}).get(effective_intent) or (matrix.get("intent_bundles") or {}).get("general") or {}
    discovered = matrix.get("discovered_platforms") or {}
    zh_q = (args.zh_query or "").strip() or args.query
    recommended: list[str] = []

    if args.channels == "default":
        default_ch = ["rss"] if matrix["active_domain_pack"] == "universal" else DEFAULT_CHANNELS
        channels = [c for c in (bundle.get("channel_a") or default_ch) if c in COLLECTORS]
        for dom, prof in list(discovered.items())[:6]:
            recommended.append(f"site:{dom} {zh_q if str(prof.get('lang', '')).lower() == 'zh' else args.query}")
        for lk, lsites in (bundle.get("channel_b_sites") or {}).items():
            for se in lsites:
                qs = f"{se} {zh_q if lk == 'zh' else args.query}"
                if qs not in recommended:
                    recommended.append(qs)
        for env_k, ch in (("SEARXNG_URL", "searxng"), ("TAVILY_API_KEY", "tavily"), ("EXA_API_KEY", "exa"), ("BRAVE_API_KEY", "brave")):
            if os.environ.get(env_k) and ch not in channels:
                channels.append(ch)
    else:
        channels = [c.strip().lower() for c in args.channels.split(",") if c.strip()]
        if "all" in channels:
            channels = list(COLLECTORS.keys())
    if unknown := [c for c in channels if c not in COLLECTORS]:
        raise SystemExit(f"ERROR: Unknown channel(s): {unknown}. Valid: {sorted(COLLECTORS)}")

    def _run_ch(ch: str) -> tuple[str, list[dict[str, Any]], str]:
        if ch == "rss":
            items, st = harvest_rss_registry(
                args.query, limit=args.limit, days=args.days, zh_query=args.zh_query, category=args.category,
                domain_pack=matrix["active_domain_pack"], discovered_platforms=discovered,
                registry_path=Path(args.registry) if args.registry else RESOURCES_DIR / "sources_registry.yaml",
                keyword_filter=not args.no_rss_filter,
            )
        else:
            items, st = COLLECTORS[ch](zh_q if ch in {"v2ex", "juejin"} else args.query, limit=args.limit, days=args.days)
        if args.perspective:
            for it in items:
                it["perspective"] = args.perspective
        return ch, items, st

    all_items: list[dict[str, Any]] = []
    channel_report: dict[str, dict[str, Any]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(1, len(channels)))) as pool:
        for fut in concurrent.futures.as_completed([pool.submit(_run_ch, ch) for ch in channels]):
            ch, items, st = fut.result()
            channel_report[ch] = {"status": st, "count": len(items)}
            all_items.extend(items)

    ingest_summary = None
    if run_dir:
        ledger_py = str(Path(__file__).resolve().parent / "ledger.py")
        if all_items:
            p_in = subprocess.run([sys.executable, ledger_py, "ingest", "--run-dir", str(run_dir), "--channel", "harvester", "--perspective", args.perspective or "domain_analysis"], input=json.dumps(all_items, ensure_ascii=False), text=True, encoding="utf-8", capture_output=True, check=False)
            if p_in.returncode == 0 and p_in.stdout.strip():
                ingest_summary = json.loads(p_in.stdout)
        subprocess.run([sys.executable, ledger_py, "add-hop", "--run-dir", str(run_dir), "--hop-type", args.hop_type, "--perspective", args.perspective or "domain_analysis", "--channel", ",".join(channels), "--query", args.query, "--hits-count", str(len(all_items)), "--summary", f"Channel A harvest across {len(channels)} sources -> {len(all_items)} items"], capture_output=True, text=True, encoding="utf-8", check=False)

    if args.out:
        Path(args.out).write_text(json.dumps(all_items, ensure_ascii=False, indent=2), encoding="utf-8")
    out: dict[str, Any] = {"status": "ok", "query": args.query, "domain_pack": matrix["active_domain_pack"], "intent": effective_intent, "total_items": len(all_items), "channels": channel_report}
    if recommended:
        out["recommended_channel_b_breadth_queries"] = recommended
    if ingest_summary:
        out["ingest_summary"] = ingest_summary
    if not run_dir and not args.out:
        out["items"] = all_items
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="harvester.py", description="Multi-source zero-key + L1 concurrent harvester")
    sub = p.add_subparsers(dest="cmd", required=True)
    ph = sub.add_parser("harvest", help="Harvest items across channels for a query")
    ph.add_argument("--query", required=True)
    ph.add_argument("--zh-query")
    ph.add_argument("--channels", default="default", help="default, all, or comma list of: " + ",".join(sorted(COLLECTORS)))
    ph.add_argument("--intent", choices=INTENTS)
    ph.add_argument("--domain", default="auto")
    ph.add_argument("--limit", type=int, default=10)
    ph.add_argument("--days", type=int)
    ph.add_argument("--category")
    ph.add_argument("--no-rss-filter", action="store_true")
    ph.add_argument("--perspective", choices=PERSPECTIVES)
    ph.add_argument("--hop-type", choices=["seed", "expand", "verify", "contradict", "delta"], default="seed")
    ph.add_argument("--run-dir")
    ph.add_argument("--registry")
    ph.add_argument("--out")
    ph.set_defaults(func=cmd_harvest)
    return p


def main() -> int:
    args = build_parser().parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
