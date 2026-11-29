#!/usr/bin/env python3
"""Channel A Multi-Source Concurrent Harvester (Zero-Config Defaults + L1 Optional Adapters).

Built-in keyless collectors (ported/adapted from mvanhorn/last30days-skill MIT):
  - hackernews : HN Algolia Search API (points + comments)
  - arxiv      : Official arXiv Atom API (quoted phrase + AND fallback, pure stdlib XML)
  - github     : GitHub Repositories Search API (stars + forks)
  - reddit     : Reddit public search JSON (score + num_comments)
  - v2ex       : SOV2EX keyless Chinese developer search (replies)
  - juejin     : Juejin keyless Chinese developer search (likes + comments + saves + views)
  - devto      : Dev.to public articles API (reactions + comments)
  - rss        : Concurrent RSS/Atom feed reader driven by resources/sources_registry.yaml

Optional L1 search adapters (auto-activate when env vars are set):
  - searxng    : SEARXNG_URL
  - tavily     : TAVILY_API_KEY
  - exa        : EXA_API_KEY
  - brave      : BRAVE_API_KEY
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
import time
import urllib.parse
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
)

ensure_utf8_stdio()

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, application/xml, text/xml, */*",
}

ATOM_NS = "{http://www.w3.org/2005/Atom}"
RSS1_NS = "{http://purl.org/rss/1.0/}"
DC_NS = "{http://purl.org/dc/elements/1.1/}"
PRISM_NS = "{http://prismstandard.org/namespaces/basic/2.0/}"
CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}"
URL_DATE_RE = re.compile(r"/(20\d{2})[-/](\d{2})[-/](\d{2})(?:/|$)")


def _clean_text(raw: Any, limit: int = 500) -> str:
    txt = html.unescape(str(raw or ""))
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt[:limit]


def _epoch_days_ago(days: int | None) -> int | None:
    if days is None or days <= 0:
        return None
    dt = datetime.now(timezone.utc) - timedelta(days=days)
    return int(dt.timestamp())


# ---------------------------------------------------------------------------
# Keyless Collectors
# ---------------------------------------------------------------------------

def harvest_hackernews(query: str, limit: int = 12, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    params: dict[str, Any] = {
        "query": query,
        "tags": "story",
        "hitsPerPage": min(50, max(10, limit * 2)),
    }
    since = _epoch_days_ago(days)
    if since:
        params["numericFilters"] = f"created_at_i>{since}"
    try:
        resp = requests.get("https://hn.algolia.com/api/v1/search", params=params, headers=HEADERS, timeout=12)
        resp.raise_for_status()
        hits = resp.json().get("hits", [])
    except Exception as exc:
        return [], f"error: {exc}"

    items: list[dict[str, Any]] = []
    for idx, h in enumerate(hits[:limit], 1):
        obj_id = h.get("objectID")
        url = h.get("url") or f"https://news.ycombinator.com/item?id={obj_id}"
        items.append({
            "title": _clean_text(h.get("title"), 240),
            "url": url,
            "snippet": _clean_text(h.get("story_text") or f"HN discussion: https://news.ycombinator.com/item?id={obj_id}", 500),
            "author": str(h.get("author") or ""),
            "publisher": "Hacker News",
            "published_at": str(h.get("created_at") or "")[:10],
            "channel": "hackernews",
            "perspective": "community_feedback",
            "rank": idx,
            "engagement": {
                "points": int(h.get("points") or 0),
                "comments": int(h.get("num_comments") or 0),
            },
        })
    return items, "ok" if items else "empty"


def _reconstruct_openalex_abstract(inv_idx: dict[str, list[int]] | None, limit: int = 500) -> str:
    if not isinstance(inv_idx, dict) or not inv_idx:
        return ""
    pairs: list[tuple[int, str]] = []
    for word, positions in inv_idx.items():
        if isinstance(positions, list):
            for pos in positions:
                pairs.append((int(pos), str(word)))
    pairs.sort(key=lambda x: x[0])
    return _clean_text(" ".join(w for _, w in pairs), limit)


def harvest_openalex(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    """Universal zero-key OpenAlex collector covering 250M+ peer-reviewed works across ALL disciplines."""
    params: dict[str, Any] = {
        "search": query,
        "per-page": min(25, max(10, limit * 2)),
        "sort": "relevance_score:desc",
    }
    filters = ["type:article|preprint|review"]
    if days and days > 0:
        since_str = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
        filters.append(f"from_publication_date:{since_str}")
    params["filter"] = ",".join(filters)
    try:
        resp = requests.get(
            "https://api.openalex.org/works",
            params=params,
            headers={"User-Agent": "deep-intel-curator/0.1 (mailto:research@example.org)"},
            timeout=15,
        )
        resp.raise_for_status()
        works = resp.json().get("results", [])
    except Exception as exc:
        return [], f"error: {exc}"

    items: list[dict[str, Any]] = []
    for idx, w in enumerate(works, 1):
        title = _clean_text(w.get("display_name") or w.get("title"), 240)
        oa = w.get("open_access") or {}
        loc = w.get("primary_location") or {}
        src_obj = loc.get("source") or {}
        url = (
            oa.get("oa_url")
            or loc.get("landing_page_url")
            or w.get("doi")
            or w.get("id")
            or ""
        ).strip()
        if not title or not url:
            continue
        abstract = _reconstruct_openalex_abstract(w.get("abstract_inverted_index"), 500)
        venue = str(src_obj.get("display_name") or "OpenAlex")
        authors = [
            (a.get("author") or {}).get("display_name", "")
            for a in (w.get("authorships") or [])[:3]
            if isinstance(a, dict)
        ]
        cited = int(w.get("cited_by_count") or 0)
        items.append({
            "title": title,
            "url": url,
            "snippet": abstract or f"{venue} ({cited} citations)",
            "author": ", ".join(a for a in authors if a),
            "publisher": venue,
            "published_at": str(w.get("publication_date") or "")[:10],
            "channel": "openalex",
            "perspective": "primary_official",
            "rank": idx,
            "engagement": {"citations": cited},
        })
        if len(items) >= limit:
            break
    return items, ("ok" if items else "empty")


def harvest_arxiv(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    phrase = " ".join(query.replace('"', " ").split())
    if not phrase:
        return [], "empty"

    def _query_arxiv(search_expr: str, sort_by: str = "relevance") -> list[dict[str, Any]]:
        url = "https://export.arxiv.org/api/query"
        params = {
            "search_query": search_expr,
            "start": 0,
            "max_results": max(limit * 2, 15) if days else limit,
            "sortBy": sort_by,
            "sortOrder": "descending",
        }
        resp = requests.get(url, params=params, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)) if days else None
        out: list[dict[str, Any]] = []
        for idx, entry in enumerate(root.findall(f"{ATOM_NS}entry"), 1):
            title = _clean_text(entry.findtext(f"{ATOM_NS}title"), 240)
            link = (entry.findtext(f"{ATOM_NS}id") or "").strip()
            summary = _clean_text(entry.findtext(f"{ATOM_NS}summary"), 600)
            pub = (entry.findtext(f"{ATOM_NS}published") or "")[:10]
            if cutoff and pub:
                dt = parse_date_utc(pub)
                if dt and dt < cutoff:
                    continue
            authors = [a.findtext(f"{ATOM_NS}name") or "" for a in entry.findall(f"{ATOM_NS}author")]
            if title and link:
                out.append({
                    "title": title,
                    "url": link.replace("http://", "https://"),
                    "snippet": summary,
                    "author": ", ".join(a for a in authors[:3] if a),
                    "publisher": "arXiv",
                    "published_at": pub,
                    "channel": "arxiv",
                    "perspective": "primary_official",
                    "rank": idx,
                    "engagement": {},
                })
        return out

    try:
        items = _query_arxiv(f'all:"{phrase}"', sort_by="relevance")
        if not items and days:
            # When a tight recency window is requested, query by submittedDate descending
            items = _query_arxiv(f'all:"{phrase}"', sort_by="submittedDate")
        if not items and len(phrase.split()) > 1:
            and_expr = " AND ".join(f"all:{tok}" for tok in phrase.split()[:6])
            items = _query_arxiv(and_expr, sort_by="submittedDate" if days else "relevance")
        return items[:limit], ("ok" if items else "empty")
    except Exception as exc:
        return [], f"error: {exc}"


def harvest_github(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    q = query
    if days:
        since_str = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
        q = f"{query} pushed:>={since_str}"
    hdrs = dict(HEADERS)
    hdrs["Accept"] = "application/vnd.github+json"
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    try:
        resp = requests.get(
            "https://api.github.com/search/repositories",
            params={"q": q, "sort": "stars", "order": "desc", "per_page": min(30, limit)},
            headers=hdrs,
            timeout=12,
        )
        resp.raise_for_status()
        repos = resp.json().get("items", [])
    except Exception as exc:
        return [], f"error: {exc}"

    items: list[dict[str, Any]] = []
    for idx, r in enumerate(repos[:limit], 1):
        items.append({
            "title": f"{r['full_name']}: {_clean_text(r.get('description'), 180)}",
            "url": r["html_url"],
            "snippet": _clean_text(r.get("description") or "", 500),
            "author": (r.get("owner") or {}).get("login", ""),
            "publisher": "GitHub",
            "published_at": str(r.get("pushed_at") or "")[:10],
            "channel": "github",
            "perspective": "primary_official",
            "rank": idx,
            "engagement": {
                "stars": int(r.get("stargazers_count") or 0),
                "forks": int(r.get("forks_count") or 0),
            },
        })
    return items, "ok" if items else "empty"


def harvest_hf_papers(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    """Keyless Hugging Face Daily Papers JSON collector (trending AI papers with community upvotes)."""
    try:
        resp = requests.get(
            "https://huggingface.co/api/daily_papers",
            params={"limit": min(60, max(25, limit * 4))},
            headers=HEADERS,
            timeout=15,
        )
        resp.raise_for_status()
        rows = resp.json()
        if not isinstance(rows, list):
            return [], "error: unexpected response"
    except Exception as exc:
        return [], f"error: {exc}"

    terms = [t.lower() for t in re.findall(r"[a-zA-Z0-9\u4e00-\u9fff]{2,}", query)]
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)) if days else None

    matched: list[dict[str, Any]] = []
    fallback: list[dict[str, Any]] = []
    for idx, row in enumerate(rows, 1):
        paper = row.get("paper") or {}
        pid = paper.get("id") or ""
        title = _clean_text(row.get("title") or paper.get("title"), 240)
        summary = _clean_text(row.get("summary") or paper.get("summary"), 600)
        pub = str(row.get("publishedAt") or paper.get("publishedAt") or "")[:10]
        if cutoff and pub:
            dt = parse_date_utc(pub)
            if dt and dt < cutoff:
                continue
        if not pid or not title:
            continue
        authors = [a.get("name", "") for a in (paper.get("authors") or []) if isinstance(a, dict)]
        item = {
            "title": title,
            "url": f"https://arxiv.org/abs/{pid}",
            "snippet": summary,
            "author": ", ".join(a for a in authors[:3] if a),
            "publisher": "Hugging Face Daily Papers",
            "published_at": pub,
            "channel": "hf_papers",
            "perspective": "primary_official",
            "rank": idx,
            "engagement": {
                "upvotes": int(paper.get("upvotes") or row.get("upvotes") or 0),
                "comments": int(row.get("numComments") or 0),
            },
        }
        blob = f"{title} {summary}".lower()
        if not terms or any(t in blob for t in terms):
            matched.append(item)
        else:
            fallback.append(item)

    chosen = matched[:limit] if matched else fallback[: min(limit, 5)]
    return chosen, ("ok" if chosen else "empty")


def harvest_reddit(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    t_param = "all"
    if days is not None:
        if days <= 7:
            t_param = "week"
        elif days <= 31:
            t_param = "month"
        elif days <= 366:
            t_param = "year"
    hdrs = {"User-Agent": "deep-intel-curator/0.1 (research skill)"}
    children: list[dict[str, Any]] = []
    last_err = ""
    for base in ("https://www.reddit.com/search.json", "https://old.reddit.com/search.json"):
        try:
            resp = requests.get(
                base,
                params={"q": query, "sort": "relevance", "t": t_param, "limit": min(25, limit)},
                headers=hdrs,
                timeout=10,
            )
            resp.raise_for_status()
            children = resp.json().get("data", {}).get("children", [])
            last_err = ""
            break
        except Exception as exc:
            last_err = str(exc)
    if last_err and not children:
        return [], f"blocked_use_site_search (site:reddit.com {query}): {last_err[:90]}"

    items: list[dict[str, Any]] = []
    for idx, ch in enumerate(children[:limit], 1):
        d = ch.get("data", {})
        permalink = d.get("permalink", "")
        url = f"https://www.reddit.com{permalink}" if permalink else d.get("url", "")
        created = d.get("created_utc")
        pub = datetime.fromtimestamp(created, tz=timezone.utc).strftime("%Y-%m-%d") if created else ""
        items.append({
            "title": _clean_text(d.get("title"), 240),
            "url": url,
            "snippet": _clean_text(d.get("selftext") or d.get("title"), 500),
            "author": str(d.get("author") or ""),
            "publisher": f"r/{d.get('subreddit', 'reddit')}",
            "published_at": pub,
            "channel": "reddit",
            "perspective": "community_feedback",
            "rank": idx,
            "engagement": {
                "score": int(d.get("score") or 0),
                "num_comments": int(d.get("num_comments") or 0),
            },
        })
    return items, "ok" if items else "empty"


def harvest_v2ex(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    """Ported from mvanhorn/last30days-skill/scripts/lib/v2ex.py (SOV2EX keyless search)."""
    clean_q = " ".join(query.replace('"', " ").split())
    params: dict[str, Any] = {
        "q": clean_q,
        "size": min(40, max(10, limit)),
        "sort": "sumup",
        "operator": "and",
    }
    since = _epoch_days_ago(days)
    if since:
        params["gte"] = since
    try:
        resp = requests.get("https://www.sov2ex.com/api/search", params=params, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        hits = data.get("hits", []) if isinstance(data, dict) else []
    except Exception as exc:
        return [], f"error: {exc}"

    items: list[dict[str, Any]] = []
    for idx, hit in enumerate(hits[:limit], 1):
        src = hit.get("_source") or {}
        tid = src.get("id")
        if tid is None:
            continue
        created = src.get("created")
        pub = ""
        if isinstance(created, (int, float)):
            pub = datetime.fromtimestamp(created, tz=timezone.utc).strftime("%Y-%m-%d")
        elif isinstance(created, str):
            pub = created[:10]
        items.append({
            "title": _clean_text(src.get("title"), 240),
            "url": f"https://www.v2ex.com/t/{tid}",
            "snippet": _clean_text(src.get("content"), 500),
            "author": str(src.get("member") or ""),
            "publisher": "V2EX",
            "published_at": pub,
            "lang": "zh",
            "channel": "v2ex",
            "perspective": "community_feedback",
            "rank": idx,
            "engagement": {"replies": int(src.get("replies") or 0)},
        })
    return items, "ok" if items else "empty"


def harvest_juejin(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    """Ported from mvanhorn/last30days-skill/scripts/lib/juejin.py (keyless POST search)."""
    url = "https://api.juejin.cn/search_api/v1/search?aid=2608&spider=0"
    body = {
        "key_word": query,
        "id_type": 2,      # Articles
        "cursor": "0",
        "limit": min(20, max(10, limit)),
        "search_type": 0,
        "sort_type": 1 if days and days <= 45 else 0,
        "version": 1,
    }
    try:
        resp = requests.post(
            url,
            json=body,
            headers={**HEADERS, "Content-Type": "application/json"},
            timeout=15,
        )
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("err_no") != 0:
            return [], f"error: {payload.get('err_msg') or payload.get('err_no')}"
        rows = payload.get("data") or []
    except Exception as exc:
        return [], f"error: {exc}"

    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)) if days else None
    items: list[dict[str, Any]] = []
    for idx, row in enumerate(rows, 1):
        model = row.get("result_model") or {}
        info = model.get("article_info") or {}
        aid = info.get("article_id")
        if not aid:
            continue
        ctime = info.get("ctime")
        pub = ""
        if ctime:
            try:
                dt = datetime.fromtimestamp(int(ctime), tz=timezone.utc)
                if cutoff and dt < cutoff:
                    continue
                pub = dt.strftime("%Y-%m-%d")
            except Exception:
                pass
        author = (model.get("author_user_info") or {}).get("user_name", "")
        items.append({
            "title": _clean_text(info.get("title"), 240),
            "url": f"https://juejin.cn/post/{aid}",
            "snippet": _clean_text(info.get("brief_content"), 500),
            "author": str(author),
            "publisher": "掘金",
            "published_at": pub,
            "lang": "zh",
            "channel": "juejin",
            "perspective": "community_feedback",
            "rank": idx,
            "engagement": {
                "likes": int(info.get("digg_count") or 0),
                "comments": int(info.get("comment_count") or 0),
                "saves": int(info.get("collect_count") or 0),
                "views": int(info.get("view_count") or 0),
            },
        })
        if len(items) >= limit:
            break
    return items, "ok" if items else "empty"


def harvest_devto(query: str, limit: int = 8, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    tag = re.sub(r"[^a-z0-9]", "", query.lower().split()[0]) if query.split() else ""
    params: dict[str, Any] = {"per_page": min(20, max(10, limit * 2))}
    if tag:
        params["tag"] = tag
    if days:
        params["top"] = max(1, min(365, days))
    try:
        resp = requests.get("https://dev.to/api/articles", params=params, headers=HEADERS, timeout=12)
        resp.raise_for_status()
        rows = resp.json()
    except Exception as exc:
        return [], f"error: {exc}"

    terms = [t.lower() for t in re.findall(r"[a-zA-Z0-9\u4e00-\u9fff]{2,}", query)]
    items: list[dict[str, Any]] = []
    for idx, r in enumerate(rows, 1):
        title = _clean_text(r.get("title"), 240)
        desc = _clean_text(r.get("description"), 500)
        blob = f"{title} {desc} {' '.join(r.get('tag_list') or [])}".lower()
        if terms and not any(t in blob for t in terms):
            continue
        items.append({
            "title": title,
            "url": r.get("url", ""),
            "snippet": desc,
            "author": (r.get("user") or {}).get("name", ""),
            "publisher": "Dev.to",
            "published_at": str(r.get("published_at") or "")[:10],
            "channel": "devto",
            "perspective": "domain_analysis",
            "rank": idx,
            "engagement": {
                "reactions": int(r.get("positive_reactions_count") or 0),
                "comments": int(r.get("comments_count") or 0),
            },
        })
        if len(items) >= limit:
            break
    return items, "ok" if items else "empty"


# ---------------------------------------------------------------------------
# Built-in Zero-Dependency RSS/Atom Reader (uses feedparser if installed)
# ---------------------------------------------------------------------------

def _extract_date_or_url_fallback(pub_raw: str, link: str) -> str:
    dt = parse_date_utc(pub_raw)
    if dt:
        return dt.strftime("%Y-%m-%d")
    m = URL_DATE_RE.search(link or "")
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return ""


def _parse_feed_xml(xml_text: str, source_name: str, default_lang: str) -> list[dict[str, Any]]:
    try:
        import feedparser  # type: ignore

        parsed = feedparser.parse(xml_text)
        out: list[dict[str, Any]] = []
        for idx, e in enumerate(parsed.entries, 1):
            link = (getattr(e, "link", "") or "").strip()
            title = _clean_text(getattr(e, "title", ""), 240)
            summary = _clean_text(getattr(e, "summary", "") or getattr(e, "description", ""), 500)
            pub_raw = getattr(e, "published", "") or getattr(e, "updated", "") or getattr(e, "date", "")
            if title and link:
                out.append({
                    "title": title,
                    "url": link,
                    "snippet": summary,
                    "publisher": source_name,
                    "published_at": _extract_date_or_url_fallback(pub_raw, link),
                    "lang": default_lang,
                    "channel": "rss",
                    "perspective": "domain_analysis",
                    "rank": idx,
                    "engagement": {},
                })
        return out
    except ImportError:
        pass

    # Pure stdlib ElementTree parser supporting RSS 2.0 + RSS 1.0 (RDF) + Atom
    out = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    # RSS 2.0 <item>
    rss_items = root.findall(".//item")
    if rss_items:
        for idx, node in enumerate(rss_items, 1):
            title = _clean_text(node.findtext("title"), 240)
            link = (node.findtext("link") or "").strip()
            desc = _clean_text(
                node.findtext("description") or node.findtext(f"{CONTENT_NS}encoded"),
                500,
            )
            pub_raw = (
                node.findtext("pubDate")
                or node.findtext(f"{DC_NS}date")
                or node.findtext("published")
                or node.findtext("updated")
                or ""
            )
            if title and link:
                out.append({
                    "title": title,
                    "url": link,
                    "snippet": desc,
                    "publisher": source_name,
                    "published_at": _extract_date_or_url_fallback(pub_raw, link),
                    "lang": default_lang,
                    "channel": "rss",
                    "perspective": "domain_analysis",
                    "rank": idx,
                    "engagement": {},
                })
        return out

    # RSS 1.0 / RDF <item xmlns="http://purl.org/rss/1.0/"> (Nature, academic journals)
    rdf_items = root.findall(f".//{RSS1_NS}item")
    if rdf_items:
        for idx, node in enumerate(rdf_items, 1):
            title = _clean_text(node.findtext(f"{RSS1_NS}title"), 240)
            link = (node.findtext(f"{RSS1_NS}link") or node.attrib.get("{http://www.w3.org/1999/02/22-rdf-syntax-ns#}about") or "").strip()
            desc = _clean_text(
                node.findtext(f"{RSS1_NS}description") or node.findtext(f"{CONTENT_NS}encoded"),
                500,
            )
            pub_raw = (
                node.findtext(f"{DC_NS}date")
                or node.findtext(f"{PRISM_NS}publicationDate")
                or ""
            )
            if title and link:
                out.append({
                    "title": title,
                    "url": link,
                    "snippet": desc,
                    "publisher": source_name,
                    "published_at": _extract_date_or_url_fallback(pub_raw, link),
                    "lang": default_lang,
                    "channel": "rss",
                    "perspective": "domain_analysis",
                    "rank": idx,
                    "engagement": {},
                })
        return out

    # Atom <entry>
    for idx, entry in enumerate(root.findall(f".//{ATOM_NS}entry"), 1):
        title = _clean_text(entry.findtext(f"{ATOM_NS}title"), 240)
        link = ""
        for ln in entry.findall(f"{ATOM_NS}link"):
            href = ln.attrib.get("href", "")
            if href and ln.attrib.get("rel", "alternate") == "alternate":
                link = href
                break
            if href and not link:
                link = href
        desc = _clean_text(entry.findtext(f"{ATOM_NS}summary") or entry.findtext(f"{ATOM_NS}content"), 500)
        pub_raw = entry.findtext(f"{ATOM_NS}published") or entry.findtext(f"{ATOM_NS}updated") or ""
        if title and link:
            out.append({
                "title": title,
                "url": link.strip(),
                "snippet": desc,
                "publisher": source_name,
                "published_at": _extract_date_or_url_fallback(pub_raw, link),
                "lang": default_lang,
                "channel": "rss",
                "perspective": "domain_analysis",
                "rank": idx,
                "engagement": {},
            })
    return out


RSS_GENERIC_STOPWORDS = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "into", "about", "over",
    "new", "best", "top", "guide", "review", "reviews", "report", "analysis",
    "comparison", "2024", "2025", "2026", "2027", "how", "what", "why",
    "对比", "指南", "评测", "报告", "分析", "推荐", "最新", "2025年", "2026年",
})

TECH_ONLY_RSS_CATEGORIES = frozenset({"ai", "engineering", "security"})


def harvest_rss_registry(
    query: str,
    limit: int = 20,
    days: int | None = None,
    *,
    zh_query: str | None = None,
    category: str | None = None,
    domain_pack: str = "universal",
    discovered_platforms: dict[str, dict[str, Any]] | None = None,
    registry_path: Path = RESOURCES_DIR / "sources_registry.yaml",
    keyword_filter: bool = True,
) -> tuple[list[dict[str, Any]], str]:
    reg = load_yaml(registry_path, {}) or {}
    prof_cfg = load_profile()
    sources = []
    for s in (reg.get("sources") or []):
        f_resolved = resolve_feed_url(str(s.get("feed_url") or ""), prof_cfg)
        if f_resolved:
            entry = dict(s)
            entry["feed_url"] = f_resolved
            sources.append(entry)

    # Include any RSS/Atom feed URLs dynamically registered for this run (highest priority)
    disc_feeds: list[dict[str, Any]] = []
    for dom, prof in (discovered_platforms or {}).items():
        f_url = resolve_feed_url(str(prof.get("feed_url") or ""), prof_cfg)
        if f_url:
            disc_feeds.append({
                "name": prof.get("name", dom),
                "url": f"https://{dom}",
                "feed_url": f_url,
                "category": "run_discovered",
                "lang": prof.get("lang", "en"),
                "tier": "S" if float(prof.get("authority", 7.0)) >= 9.0 else "A",
            })

    if category:
        cat_l = category.lower()
        sources = [
            s for s in sources
            if cat_l in str(s.get("category", "")).lower()
            or any(cat_l in str(t).lower() for t in (s.get("tags") or []))
        ]
    elif domain_pack == "universal":
        sources = [
            s for s in sources
            if str(s.get("category", "")).lower() not in TECH_ONLY_RSS_CATEGORIES
        ]

    sources = disc_feeds + sources
    if not sources:
        return [], "empty"

    def _extract_terms(q_str: str) -> tuple[list[str], int]:
        raw_t = [t.lower() for t in re.findall(r"[a-zA-Z0-9\u4e00-\u9fff]{2,}", q_str or "")]
        meaningful = [t for t in raw_t if t not in RSS_GENERIC_STOPWORDS and not re.fullmatch(r"20\d{2}", t)]
        final_t = meaningful or raw_t
        return final_t, (2 if len(final_t) >= 4 else 1)

    en_terms, en_min_hits = _extract_terms(query)
    zh_terms, zh_min_hits = _extract_terms(f"{zh_query or ''} {query}".strip()) if zh_query else (en_terms, en_min_hits)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)) if days else None

    def _fetch_one(src: dict[str, Any]) -> list[dict[str, Any]]:
        try:
            resp = requests.get(src["feed_url"], headers=HEADERS, timeout=10)
            resp.raise_for_status()
            resp.encoding = resp.apparent_encoding or "utf-8"
            parsed = _parse_feed_xml(resp.text, src.get("name", "RSS"), src.get("lang", "en"))
        except Exception:
            return []
        use_terms, use_min = (zh_terms, zh_min_hits) if str(src.get("lang", "")).lower() == "zh" else (en_terms, en_min_hits)
        matched: list[dict[str, Any]] = []
        for item in parsed[:15]:
            if cutoff and item.get("published_at"):
                dt = parse_date_utc(item["published_at"])
                if dt and dt < cutoff:
                    continue
            if keyword_filter and use_terms:
                blob = f"{item['title']} {item['snippet']}".lower()
                hit_cnt = sum(1 for t in use_terms if t in blob)
                if hit_cnt < use_min:
                    continue
            if src.get("tier") == "S":
                item["perspective"] = "primary_official"
            matched.append(item)
        return matched[:5]

    all_items: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(_fetch_one, s) for s in sources[:24]]
        for fut in concurrent.futures.as_completed(futs):
            try:
                all_items.extend(fut.result())
            except Exception:
                pass
    return all_items[:limit], ("ok" if all_items else "empty")


# ---------------------------------------------------------------------------
# Optional L1 Search Adapters (env-gated: SearXNG, Tavily, Exa, Brave)
# ---------------------------------------------------------------------------

def harvest_searxng(query: str, limit: int = 12, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    base = os.environ.get("SEARXNG_URL", "").rstrip("/")
    if not base:
        return [], "unconfigured"
    params: dict[str, Any] = {"q": query, "format": "json"}
    if days:
        params["time_range"] = "week" if days <= 7 else ("month" if days <= 31 else "year")
    try:
        resp = requests.get(f"{base}/search", params=params, headers=HEADERS, timeout=12)
        resp.raise_for_status()
        results = resp.json().get("results", [])
    except Exception as exc:
        return [], f"error: {exc}"
    items = [
        {
            "title": _clean_text(r.get("title"), 240),
            "url": r.get("url", ""),
            "snippet": _clean_text(r.get("content"), 500),
            "published_at": str(r.get("publishedDate") or "")[:10],
            "channel": "searxng",
            "perspective": "domain_analysis",
            "rank": idx,
            "engagement": {},
        }
        for idx, r in enumerate(results[:limit], 1)
        if r.get("url")
    ]
    return items, ("ok" if items else "empty")


def harvest_tavily(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    key = os.environ.get("TAVILY_API_KEY", "").strip()
    if not key:
        return [], "unconfigured"
    body: dict[str, Any] = {
        "api_key": key,
        "query": query,
        "search_depth": "advanced",
        "max_results": limit,
    }
    if days:
        body["days"] = days
    try:
        resp = requests.post("https://api.tavily.com/search", json=body, timeout=15)
        resp.raise_for_status()
        results = resp.json().get("results", [])
    except Exception as exc:
        return [], f"error: {exc}"
    items = [
        {
            "title": _clean_text(r.get("title"), 240),
            "url": r.get("url", ""),
            "snippet": _clean_text(r.get("content"), 600),
            "published_at": str(r.get("published_date") or "")[:10],
            "channel": "tavily",
            "perspective": "domain_analysis",
            "rank": idx,
            "engagement": {},
        }
        for idx, r in enumerate(results[:limit], 1)
        if r.get("url")
    ]
    return items, ("ok" if items else "empty")


def harvest_exa(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    key = os.environ.get("EXA_API_KEY", "").strip()
    if not key:
        return [], "unconfigured"
    body: dict[str, Any] = {
        "query": query,
        "numResults": limit,
        "type": "auto",
        "contents": {"highlights": {"maxCharacters": 500}},
    }
    if days:
        body["startPublishedDate"] = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00.000Z")
    try:
        resp = requests.post(
            "https://api.exa.ai/search",
            json=body,
            headers={"x-api-key": key, "Content-Type": "application/json"},
            timeout=15,
        )
        resp.raise_for_status()
        results = resp.json().get("results", [])
    except Exception as exc:
        return [], f"error: {exc}"
    items = [
        {
            "title": _clean_text(r.get("title"), 240),
            "url": r.get("url", ""),
            "snippet": _clean_text(" ".join(r.get("highlights") or []), 600),
            "author": str(r.get("author") or ""),
            "published_at": str(r.get("publishedDate") or "")[:10],
            "channel": "exa",
            "perspective": "domain_analysis",
            "rank": idx,
            "engagement": {},
        }
        for idx, r in enumerate(results[:limit], 1)
        if r.get("url")
    ]
    return items, ("ok" if items else "empty")


def harvest_brave(query: str, limit: int = 10, days: int | None = None) -> tuple[list[dict[str, Any]], str]:
    key = os.environ.get("BRAVE_API_KEY", "").strip()
    if not key:
        return [], "unconfigured"
    params: dict[str, Any] = {"q": query, "count": min(20, limit)}
    if days:
        params["freshness"] = "pw" if days <= 7 else ("pm" if days <= 31 else "py")
    try:
        resp = requests.get(
            "https://api.search.brave.com/res/v1/web/search",
            params=params,
            headers={"X-Subscription-Token": key, "Accept": "application/json"},
            timeout=12,
        )
        resp.raise_for_status()
        results = (resp.json().get("web") or {}).get("results", [])
    except Exception as exc:
        return [], f"error: {exc}"
    items = [
        {
            "title": _clean_text(r.get("title"), 240),
            "url": r.get("url", ""),
            "snippet": _clean_text(r.get("description"), 500),
            "published_at": str(r.get("page_age") or "")[:10],
            "channel": "brave",
            "perspective": "domain_analysis",
            "rank": idx,
            "engagement": {},
        }
        for idx, r in enumerate(results[:limit], 1)
        if r.get("url")
    ]
    return items, ("ok" if items else "empty")


COLLECTORS = {
    "hackernews": harvest_hackernews,
    "arxiv": harvest_arxiv,
    "openalex": harvest_openalex,
    "hf_papers": harvest_hf_papers,
    "github": harvest_github,
    "reddit": harvest_reddit,
    "v2ex": harvest_v2ex,
    "juejin": harvest_juejin,
    "devto": harvest_devto,
    "rss": harvest_rss_registry,
    "searxng": harvest_searxng,
    "tavily": harvest_tavily,
    "exa": harvest_exa,
    "brave": harvest_brave,
}

DEFAULT_CHANNELS = ["hackernews", "arxiv", "hf_papers", "github", "v2ex", "juejin", "rss"]


def cmd_harvest(args: argparse.Namespace) -> int:
    run_dir_path = Path(args.run_dir).expanduser().resolve() if args.run_dir else None
    man = read_json(run_dir_path / "run_manifest.json", {}) if run_dir_path else {}
    effective_intent = args.intent or (man or {}).get("intent") or "general"
    effective_pack = args.domain if args.domain and args.domain != "auto" else (
        (man or {}).get("domain_pack") or detect_domain_pack(args.query, "auto")
    )

    matrix = load_effective_source_matrix(domain_pack=effective_pack, run_dir=run_dir_path)
    intent_bundles = matrix.get("intent_bundles") or {}
    discovered_platforms = matrix.get("discovered_platforms") or {}
    recommended_site_queries: list[str] = []

    bundle = intent_bundles.get(effective_intent) or intent_bundles.get("general") or {}
    zh_q = (args.zh_query or "").strip() or args.query
    if args.channels == "default":
        default_ch = ["rss"] if matrix["active_domain_pack"] == "universal" else DEFAULT_CHANNELS
        channels = [c for c in (bundle.get("channel_a") or default_ch) if c in COLLECTORS]
        for dom, prof in list(discovered_platforms.items())[:6]:
            q_for_dom = zh_q if str(prof.get("lang", "")).lower() == "zh" else args.query
            recommended_site_queries.append(f"site:{dom} {q_for_dom}")
        for lang_key, lang_sites in (bundle.get("channel_b_sites") or {}).items():
            q_for_lang = zh_q if lang_key == "zh" else args.query
            for site_expr in lang_sites:
                q_str = f"{site_expr} {q_for_lang}"
                if q_str not in recommended_site_queries:
                    recommended_site_queries.append(q_str)
    else:
        channels = [c.strip().lower() for c in args.channels.split(",") if c.strip()]
        if "all" in channels:
            channels = list(COLLECTORS.keys())

    unknown = [c for c in channels if c not in COLLECTORS]
    if unknown:
        raise SystemExit(f"ERROR: Unknown channel(s): {unknown}. Valid: {sorted(COLLECTORS)}")

    if args.channels == "default":
        for env_key, ch in (
            ("SEARXNG_URL", "searxng"),
            ("TAVILY_API_KEY", "tavily"),
            ("EXA_API_KEY", "exa"),
            ("BRAVE_API_KEY", "brave"),
        ):
            if os.environ.get(env_key) and ch not in channels:
                channels.append(ch)

    all_items: list[dict[str, Any]] = []
    channel_report: dict[str, dict[str, Any]] = {}

    def _run_ch(ch: str) -> tuple[str, list[dict[str, Any]], str]:
        if ch == "rss":
            items, status = harvest_rss_registry(
                args.query,
                limit=args.limit,
                days=args.days,
                zh_query=args.zh_query,
                category=args.category,
                domain_pack=matrix["active_domain_pack"],
                discovered_platforms=discovered_platforms,
                registry_path=Path(args.registry) if args.registry else RESOURCES_DIR / "sources_registry.yaml",
                keyword_filter=not args.no_rss_filter,
            )
        else:
            ch_query = zh_q if ch in {"v2ex", "juejin"} else args.query
            items, status = COLLECTORS[ch](ch_query, limit=args.limit, days=args.days)
        if args.perspective:
            for it in items:
                it["perspective"] = args.perspective
        return ch, items, status

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(1, len(channels)))) as pool:
        futs = [pool.submit(_run_ch, ch) for ch in channels]
        for fut in concurrent.futures.as_completed(futs):
            ch, items, status = fut.result()
            channel_report[ch] = {"status": status, "count": len(items)}
            all_items.extend(items)

    ingest_summary = None
    if args.run_dir:
        run_dir = Path(args.run_dir).expanduser().resolve()
        ledger_script = Path(__file__).resolve().parent / "ledger.py"
        if all_items:
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ledger_script),
                    "ingest",
                    "--run-dir",
                    str(run_dir),
                    "--channel",
                    "harvester",
                    "--perspective",
                    args.perspective or "domain_analysis",
                ],
                input=json.dumps(all_items, ensure_ascii=False),
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                ingest_summary = json.loads(proc.stdout)
        # Record a hop for each channel that produced results or ran cleanly
        subprocess.run(
            [
                sys.executable,
                str(ledger_script),
                "add-hop",
                "--run-dir",
                str(run_dir),
                "--hop-type",
                args.hop_type,
                "--perspective",
                args.perspective or "domain_analysis",
                "--channel",
                ",".join(channels),
                "--query",
                args.query,
                "--hits-count",
                str(len(all_items)),
                "--summary",
                f"Channel A harvest across {len(channels)} sources -> {len(all_items)} items",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )

    if args.out:
        Path(args.out).write_text(json.dumps(all_items, ensure_ascii=False, indent=2), encoding="utf-8")

    output: dict[str, Any] = {
        "status": "ok",
        "query": args.query,
        "domain_pack": matrix["active_domain_pack"],
        "intent": effective_intent or "general",
        "total_items": len(all_items),
        "channels": channel_report,
    }
    if recommended_site_queries:
        output["recommended_channel_b_breadth_queries"] = recommended_site_queries
    if ingest_summary:
        output["ingest_summary"] = ingest_summary
    if not args.run_dir and not args.out:
        output["items"] = all_items

    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="harvester.py", description="Multi-source zero-key + L1 concurrent harvester")
    sub = p.add_subparsers(dest="cmd", required=True)

    ph = sub.add_parser("harvest", help="Harvest items across channels for a query")
    ph.add_argument("--query", required=True, help="Primary/English query string")
    ph.add_argument("--zh-query", help="Optional Chinese query routed automatically to V2EX, Juejin, zh RSS, and zh site sweeps")
    ph.add_argument(
        "--channels",
        default="default",
        help="Comma-separated channels (default, all, or subset of: " + ",".join(sorted(COLLECTORS)) + ")",
    )
    ph.add_argument(
        "--intent",
        choices=INTENTS,
        help="Auto-select Channel A sources and Channel B site-scoped breadth queries from active source matrix",
    )
    ph.add_argument(
        "--domain",
        default="auto",
        help="Domain pack: auto (default), universal, tech_ai_coding, or installed pack id",
    )
    ph.add_argument("--limit", type=int, default=10, help="Max items per channel")
    ph.add_argument("--days", type=int, help="Optional recency lookback window in days")
    ph.add_argument("--category", help="Filter RSS registry feeds by category/tag")
    ph.add_argument("--no-rss-filter", action="store_true", help="Keep all recent RSS items regardless of query keyword")
    ph.add_argument("--perspective", choices=PERSPECTIVES, help="Override perspective tag for harvested items")
    ph.add_argument("--hop-type", choices=["seed", "expand", "verify", "contradict", "delta"], default="seed")
    ph.add_argument("--run-dir", help="Auto-ingest into run_dir and record hop")
    ph.add_argument("--registry", help="Custom sources_registry.yaml path")
    ph.add_argument("--out", help="Write raw harvested items JSON to file")
    ph.set_defaults(func=cmd_harvest)
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
