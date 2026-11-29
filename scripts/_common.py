#!/usr/bin/env python3
"""Shared utilities, constants, URL canonicalization, CJK similarity, and security scanners.

Ported/adapted from MIT-licensed designs in:
- mvanhorn/last30days-skill (RRF_K, URL normalization, CJK near-duplicate, per-platform log1p scaling)
- affaan-m/ECC (untrusted source prompt-injection pattern scanning)
- bytedance/deer-flow & obra/superpowers (mode thresholds & hard verification gates)
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None


# ---------------------------------------------------------------------------
# Console & path helpers
# ---------------------------------------------------------------------------

def ensure_utf8_stdio() -> None:
    """Force UTF-8 on Windows consoles so Chinese JSON/Markdown never mangles."""
    if sys.platform == "win32":
        for stream_name in ("stdout", "stderr"):
            stream = getattr(sys, stream_name, None)
            if stream is None:
                continue
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                try:
                    setattr(
                        sys,
                        stream_name,
                        io.TextIOWrapper(stream.buffer, encoding="utf-8", errors="replace"),
                    )
                except Exception:
                    pass


SKILL_ROOT = Path(__file__).resolve().parent.parent
RESOURCES_DIR = SKILL_ROOT / "resources"
DOMAIN_PACKS_DIR = RESOURCES_DIR / "domain_packs"

# Universal 4 source archetypes applicable to ANY knowledge domain
ARCHETYPES = [
    "primary_authoritative",
    "structured_data_artifacts",
    "deep_editorial",
    "community_practitioner",
]

ARCHETYPE_ALIASES: dict[str, str] = {
    "official_academic": "primary_authoritative",
    "code_ecosystem": "structured_data_artifacts",
    "high_discussion_community": "community_practitioner",
}

DOMAIN_PACK_ALIASES: dict[str, str] = {
    "tech": "tech_ai_coding",
    "ai": "tech_ai_coding",
    "coding": "tech_ai_coding",
    "programming": "tech_ai_coding",
    "academic": "tech_ai_coding",
    "cs": "tech_ai_coding",
}


def normalize_archetype(val: str | None) -> str:
    raw = str(val or "").strip().lower()
    mapped = ARCHETYPE_ALIASES.get(raw, raw)
    return mapped if mapped in ARCHETYPES else "deep_editorial"


# ---------------------------------------------------------------------------
# Modes, Orthogonal Perspectives, and Verification Gate Thresholds
# ---------------------------------------------------------------------------

PERSPECTIVES = [
    "primary_official",     # 1. Official docs, papers, repos, filings, standards
    "domain_analysis",      # 2. Vertical deep media, newsletters, expert blogs
    "community_feedback",   # 3. HN, Reddit, V2EX, Juejin, GitHub Issues, practitioner feedback
    "data_benchmarks",      # 4. Quantitative benchmarks, market data, comparisons
    "counterevidence",      # 5. Criticisms, limitations, failures, risks, pitfalls
]

SOURCE_ROLES = [
    "primary",              # First-hand docs, papers, source code, official releases, raw data
    "secondary",            # Analysis, journalism, deep synthesis articles
    "community",            # Forum discussions, practitioner reviews, issues
    "counterevidence",      # Explicit critiques, failure cases, risk/limitation evidence
]

INTENTS = [
    "general",
    "projects_tools",
    "research_papers",
    "industry_news",
    "product_experience",
]

MODE_CONFIGS: dict[str, dict[str, Any]] = {
    "radar": {
        "description": "Fast multi-source news & trend radar (recent 7-30 days)",
        "half_life_days": 14.0,
        "top_k_fetch": 18,
        "min_per_perspective": 2,
        "max_per_domain": 3,
        "required_perspectives": ["primary_official", "domain_analysis", "community_feedback"],
        "min_raw_candidates": 12,
        "min_raw_root_domains": 5,
        "min_archetypes": 2,
        "max_root_share": 0.38,
        "min_independent_domains": 8,
        "min_sa_cards": 6,
        "min_primary_ratio": 0.15,
        "min_counterevidence": 1,
        "min_fulltext_ratio": 0.60,
        "min_hops": 3,
        "max_delta_rounds": 1,
        "max_report_retries": 2,
    },
    "source-hunt": {
        "description": "Discover, test, and tier high-value information sources for a domain",
        "half_life_days": 180.0,
        "top_k_fetch": 25,
        "min_per_perspective": 3,
        "max_per_domain": 2,
        "required_perspectives": ["primary_official", "domain_analysis", "community_feedback"],
        "min_raw_candidates": 25,
        "min_raw_root_domains": 10,
        "min_archetypes": 3,
        "max_root_share": 0.30,
        "min_independent_domains": 15,
        "min_sa_cards": 10,
        "min_primary_ratio": 0.25,
        "min_counterevidence": 0,
        "min_fulltext_ratio": 0.70,
        "min_hops": 4,
        "max_delta_rounds": 2,
        "max_report_retries": 2,
    },
    "deep-dive": {
        "description": "Standard deep topic research with breadth, depth, and counter-evidence",
        "half_life_days": 180.0,
        "top_k_fetch": 30,
        "min_per_perspective": 3,
        "max_per_domain": 3,
        "required_perspectives": list(PERSPECTIVES),
        "min_raw_candidates": 25,
        "min_raw_root_domains": 8,
        "min_archetypes": 3,
        "max_root_share": 0.35,
        "min_independent_domains": 12,
        "min_sa_cards": 8,
        "min_primary_ratio": 0.30,
        "min_counterevidence": 2,
        "min_fulltext_ratio": 0.80,
        "min_hops": 6,
        "max_delta_rounds": 2,
        "max_report_retries": 3,
    },
    "ultra": {
        "description": "Exhaustive parallel research with red-team adversarial critique",
        "half_life_days": 180.0,
        "top_k_fetch": 45,
        "min_per_perspective": 4,
        "max_per_domain": 3,
        "required_perspectives": list(PERSPECTIVES),
        "min_raw_candidates": 40,
        "min_raw_root_domains": 12,
        "min_archetypes": 4,
        "max_root_share": 0.32,
        "min_independent_domains": 20,
        "min_sa_cards": 14,
        "min_primary_ratio": 0.35,
        "min_counterevidence": 3,
        "min_fulltext_ratio": 0.85,
        "min_hops": 10,
        "max_delta_rounds": 2,
        "max_report_retries": 3,
    },
}

RRF_K = 60  # Cormack et al. 2009 / last30days-skill fusion smoothing constant


# ---------------------------------------------------------------------------
# Time, slug, JSON/JSONL/YAML I/O
# ---------------------------------------------------------------------------

def now_utc_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def today_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def slugify(text: str, limit: int = 48) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", "-", text.strip().lower()).strip("-")
    if not cleaned:
        return "intel-run"
    return cleaned[:limit].strip("-") or "intel-run"


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)


def read_jsonl(path: Path, *, strict: bool = False) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                if strict:
                    raise
    return rows


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    os.replace(tmp_path, path)


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def load_yaml(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    text = path.read_text(encoding="utf-8")
    if yaml is not None:
        data = yaml.safe_load(text)
        return default if data is None else data
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:  # pragma: no cover
        raise RuntimeError(f"PyYAML is required to read {path}: {exc}") from exc


def save_yaml(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if yaml is not None:
        dumped = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=100)
        path.write_text(dumped, encoding="utf-8")
    else:  # pragma: no cover
        write_json(path, data)


# ---------------------------------------------------------------------------
# Universal Domain Pack Detection & Dynamic Source Matrix Loader
# ---------------------------------------------------------------------------

def load_profile(profile_path: Path = RESOURCES_DIR / "profile.yaml") -> dict[str, Any]:
    data = load_yaml(profile_path, {}) or {}
    return data if isinstance(data, dict) else {}


def resolve_feed_url(feed_url: str, profile: dict[str, Any] | None = None) -> str:
    """Resolve standard http(s) feed URLs or `rsshub://path` shorthand via env/profile."""
    raw = str(feed_url or "").strip()
    if not raw:
        return ""
    if raw.lower().startswith("rsshub://"):
        route = raw[len("rsshub://"):].lstrip("/")
        prof = profile if profile is not None else load_profile()
        base = (
            os.environ.get("RSSHUB_BASE_URL", "").strip()
            or str((prof.get("integrations") or {}).get("rsshub_base_url") or "").strip()
        ).rstrip("/")
        if not base:
            return ""
        return f"{base}/{route}"
    return raw


def list_domain_packs(packs_dir: Path = DOMAIN_PACKS_DIR) -> dict[str, dict[str, Any]]:
    packs: dict[str, dict[str, Any]] = {}
    if not packs_dir.exists():
        return packs
    for yf in sorted(packs_dir.glob("*.yaml")):
        data = load_yaml(yf, {}) or {}
        if isinstance(data, dict):
            pid = str(data.get("pack_id") or yf.stem).strip().lower()
            packs[pid] = data
    return packs


def detect_domain_pack(topic: str, requested: str = "auto", packs_dir: Path = DOMAIN_PACKS_DIR) -> str:
    """Resolve active domain pack using weighted strong/weak signals and negative-context exclusions."""
    req = str(requested or "auto").strip().lower()
    if req == "universal":
        return "universal"
    packs = list_domain_packs(packs_dir)
    aliased = DOMAIN_PACK_ALIASES.get(req, req)
    if aliased != "auto" and aliased in packs:
        return aliased

    text = str(topic or "").strip()
    if not text:
        return "universal"

    best_pack = "universal"
    best_score = 0
    for pid, pdata in packs.items():
        kw = pdata.get("match_keywords") or {}
        cleaned = text
        cleaned_lower = text.lower()
        for ex in kw.get("exclude_phrases") or []:
            ex_s = str(ex).strip()
            if not ex_s:
                continue
            cleaned = re.sub(re.escape(ex_s), " ", cleaned, flags=re.IGNORECASE)
            cleaned_lower = cleaned.lower()

        score = 0
        # Strong signals (+2 each); legacy 'en'/'zh' keys treated as strong for third-party pack compat
        for en_kw in (kw.get("strong_en") or []) + (kw.get("en") or []):
            tok = str(en_kw).strip().lower()
            if tok and re.search(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])", cleaned_lower):
                score += 2
        for zh_kw in (kw.get("strong_zh") or []) + (kw.get("zh") or []):
            tok = str(zh_kw).strip()
            if tok and tok in cleaned:
                score += 2
        # Weak contextual signals (+1 each; need >= 2 total score to activate)
        for en_kw in kw.get("weak_en") or []:
            tok = str(en_kw).strip().lower()
            if tok and re.search(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])", cleaned_lower):
                score += 1
        for zh_kw in kw.get("weak_zh") or []:
            tok = str(zh_kw).strip()
            if tok and tok in cleaned:
                score += 1

        if score > best_score:
            best_score = score
            best_pack = pid
    return best_pack if best_score >= 2 else "universal"


def load_effective_source_matrix(
    *,
    domain_pack: str = "universal",
    run_dir: Path | None = None,
    matrix_path: Path = RESOURCES_DIR / "source_matrix.yaml",
    packs_dir: Path = DOMAIN_PACKS_DIR,
) -> dict[str, Any]:
    """Merge universal base matrix + optional domain pack + run-local discovered_sources.json (highest priority)."""
    base = load_yaml(matrix_path, {}) or {}
    platforms: dict[str, dict[str, Any]] = {}
    for dom, prof in (base.get("platforms") or {}).items():
        if isinstance(prof, dict):
            p = dict(prof)
            p["archetype"] = normalize_archetype(p.get("archetype"))
            p.setdefault("origin", "universal_base")
            platforms[str(dom).strip().lower()] = p

    intent_bundles: dict[str, Any] = {
        k: dict(v) for k, v in (base.get("intent_bundles") or {}).items() if isinstance(v, dict)
    }

    resolved_pack = DOMAIN_PACK_ALIASES.get(str(domain_pack or "universal").lower(), str(domain_pack or "universal").lower())
    active_pack = "universal"
    if resolved_pack != "universal":
        packs = list_domain_packs(packs_dir)
        pdata = packs.get(resolved_pack)
        if isinstance(pdata, dict):
            active_pack = resolved_pack
            for dom, prof in (pdata.get("platforms") or {}).items():
                if isinstance(prof, dict):
                    p = dict(prof)
                    p["archetype"] = normalize_archetype(p.get("archetype"))
                    p.setdefault("origin", f"pack:{resolved_pack}")
                    platforms[str(dom).strip().lower()] = p
            for ik, iv in (pdata.get("intent_bundles") or {}).items():
                if isinstance(iv, dict):
                    intent_bundles[ik] = dict(iv)

    discovered_platforms: dict[str, dict[str, Any]] = {}
    if run_dir is not None:
        disc_path = Path(run_dir) / "discovered_sources.json"
        disc_data = read_json(disc_path, {}) or {}
        for row in disc_data.get("sources") or []:
            if not isinstance(row, dict):
                continue
            dom = str(row.get("domain") or "").strip().lower()
            if not dom:
                continue
            p = dict(row)
            p["archetype"] = normalize_archetype(p.get("archetype"))
            p["origin"] = "run_discovered"
            platforms[dom] = p
            discovered_platforms[dom] = p

    return {
        "active_domain_pack": active_pack,
        "factor_weights": base.get("factor_weights") or {},
        "intent_factor_weights": base.get("intent_factor_weights") or {},
        "archetypes": base.get("archetypes") or {},
        "platforms": platforms,
        "discovered_platforms": discovered_platforms,
        "intent_bundles": intent_bundles,
    }


# ---------------------------------------------------------------------------
# URL canonicalization & independent source family extraction
# ---------------------------------------------------------------------------

DOI_RE = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|doi:)(10\.\d{4,}/\S+)", re.IGNORECASE)
ARXIV_RE = re.compile(r"(?:https?://arxiv\.org/(?:abs|pdf|html|src)/|arxiv:)(\d{4}\.\d{4,})(?:v\d+)?(?:\.pdf)?", re.IGNORECASE)
REDDIT_THREAD_RE = re.compile(r"reddit\.com/r/[^/]+/comments/([a-z0-9]+)", re.IGNORECASE)

TRACKING_PARAMS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "utm_reader", "ref", "source", "fbclid", "gclid", "mc_cid",
    "mc_eid", "spm", "from", "isappinstalled", "share_source", "ved",
})


def canonicalize_locator(raw_url: str) -> str:
    """Derive canonical locator: DOI > arXiv > Reddit thread > normalized URL."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return ""

    m = DOI_RE.search(cleaned)
    if m:
        return f"doi:{m.group(1).rstrip('.').lower()}"

    m = ARXIV_RE.search(cleaned)
    if m:
        return f"arxiv:{m.group(1)}"

    m = REDDIT_THREAD_RE.search(cleaned)
    if m:
        return f"reddit:{m.group(1).lower()}"

    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return cleaned

    scheme = (parsed.scheme or "https").lower()
    host = (parsed.hostname or "").lower()
    changed = True
    while changed:
        changed = False
        for prefix in ("www.", "m.", "mobile.", "old."):
            if host.startswith(prefix):
                host = host[len(prefix):]
                changed = True

    port = parsed.port
    netloc = f"{host}:{port}" if port and port not in (80, 443) else host
    path = re.sub(r"/+", "/", parsed.path).rstrip("/")

    if parsed.query:
        params = parse_qs(parsed.query, keep_blank_values=False)
        clean_params = sorted(
            (
                (k, v)
                for k, v in params.items()
                if k.lower() not in TRACKING_PARAMS and not k.lower().startswith("utm_")
            ),
            key=lambda kv: kv[0].lower(),
        )
        query = urlencode(clean_params, doseq=True)
    else:
        query = ""

    return urlunparse((scheme, netloc, path, "", query, ""))


def compute_source_id(canonical_locator: str) -> str:
    return hashlib.sha256(canonical_locator.encode("utf-8")).hexdigest()[:16]


def extract_domain(url: str) -> str:
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    if cleaned.startswith("arxiv:"):
        return "arxiv.org"
    if cleaned.startswith("doi:"):
        return "doi.org"
    if cleaned.startswith("reddit:"):
        return "reddit.com"
    try:
        parsed = urlparse(cleaned if "://" in cleaned else f"https://{cleaned}")
        host = (parsed.hostname or "").lower()
    except ValueError:
        return ""
    for prefix in ("www.", "m.", "mobile.", "old."):
        if host.startswith(prefix):
            host = host[len(prefix):]
    return host


MULTI_TENANT_SUBDOMAIN_HOSTS = frozenset({
    "github.io", "gitlab.io", "substack.com", "pages.dev", "vercel.app",
    "netlify.app", "notion.site", "blogspot.com", "wordpress.com", "readthedocs.io",
})

HF_NON_ORG_SEGMENTS = frozenset({"papers", "models", "datasets", "spaces", "blog", "docs", "posts"})


def extract_source_family(url: str, publisher: str | None = None) -> str:
    """Return independent publisher family so sibling URLs don't inflate diversity,
    while multi-tenant hosting platforms keep distinct authors/orgs separate."""
    domain = extract_domain(url)
    if domain:
        parts = domain.split(".")
        if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "gov", "edu", "ac", "net"}:
            return ".".join(parts[-3:])
        if len(parts) >= 2:
            root = ".".join(parts[-2:])
            if root in MULTI_TENANT_SUBDOMAIN_HOSTS and len(parts) >= 3:
                return domain
            if root in {"github.com", "huggingface.co", "medium.com", "reddit.com"}:
                try:
                    parsed = urlparse(url)
                    segs = [s for s in parsed.path.split("/") if s]
                    if root == "github.com" and segs:
                        return f"github.com/{segs[0].lower()}"
                    if root == "huggingface.co" and segs and segs[0].lower() not in HF_NON_ORG_SEGMENTS:
                        return f"huggingface.co/{segs[0].lower()}"
                    if root == "medium.com" and segs and segs[0].startswith("@"):
                        return f"medium.com/{segs[0].lower()}"
                    if root == "reddit.com" and len(segs) >= 2 and segs[0].lower() == "r":
                        return f"reddit.com/r/{segs[1].lower()}"
                except ValueError:
                    pass
            return root
        return domain
    return (publisher or "").strip().lower()


# ---------------------------------------------------------------------------
# Date parsing & dynamic half-life recency decay
# ---------------------------------------------------------------------------

def parse_date_utc(raw: str | None) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        if re.fullmatch(r"\d{4}-\d{2}", text):
            return datetime.strptime(text, "%Y-%m").replace(tzinfo=timezone.utc)
        if re.fullmatch(r"\d{4}", text):
            return datetime(int(text), 7, 1, tzinfo=timezone.utc)
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime

        dt = parsedate_to_datetime(text)
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        pass
    m = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", text)
    if m:
        try:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def recency_decay_score(
    published_at: str | None,
    anchor_date: str | None,
    half_life_days: float = 180.0,
    max_points: float = 10.0,
) -> float:
    pub = parse_date_utc(published_at)
    if pub is None:
        return round(max_points * 0.45, 2)  # Unknown date gets neutral 4.5 / 10
    anchor = parse_date_utc(anchor_date) or datetime.now(timezone.utc)
    delta_days = (anchor - pub).total_seconds() / 86400.0
    if delta_days < -2.0:
        # Implausible future date (> 2 days beyond anchor, e.g. scraper error / SEO future-dating)
        return round(max_points * 0.45, 2)
    age_days = max(0.0, delta_days)
    score = max_points * math.pow(2.0, -age_days / max(half_life_days, 1.0))
    return round(min(max_points, max(0.0, score)), 2)


# ---------------------------------------------------------------------------
# CJK-aware hybrid near-duplicate detection (ported from last30days/dedupe.py)
# ---------------------------------------------------------------------------

EN_STOPWORDS = frozenset({
    "the", "a", "an", "to", "for", "how", "is", "in", "of", "on", "and",
    "with", "from", "by", "at", "this", "that", "it", "what", "are", "do",
    "can", "be", "as", "or", "we", "our", "your", "new", "using", "why",
})

ZH_STOPWORDS = frozenset({
    "的", "了", "在", "是", "和", "与", "及", "对", "将", "为", "被",
    "中", "上", "下", "这", "那", "你", "我", "他", "如何", "什么", "为什么",
})


def normalize_for_similarity(text: str) -> str:
    lowered = re.sub(r"[^\w\u4e00-\u9fff\s]", " ", (text or "").lower())
    return re.sub(r"\s+", " ", lowered).strip()


def char_ngrams(text: str, n: int = 3) -> set[str]:
    compact = re.sub(r"\s+", "", normalize_for_similarity(text))
    if not compact:
        return set()
    if len(compact) < n:
        return {compact}
    return {compact[i : i + n] for i in range(len(compact) - n + 1)}


def hybrid_tokens(text: str) -> set[str]:
    norm = normalize_for_similarity(text)
    tokens: set[str] = set()
    for word in re.findall(r"[a-z0-9]{2,}", norm):
        if word not in EN_STOPWORDS:
            tokens.add(word)
    for run in re.findall(r"[\u4e00-\u9fff]+", norm):
        if len(run) == 1:
            if run not in ZH_STOPWORDS:
                tokens.add(run)
        else:
            for i in range(len(run) - 1):
                bg = run[i : i + 2]
                if bg not in ZH_STOPWORDS:
                    tokens.add(bg)
    return tokens


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def text_similarity(text_a: str, text_b: str) -> float:
    """Return max(char trigram Jaccard, bilingual token/bigram Jaccard)."""
    sim_ng = jaccard(char_ngrams(text_a, 3), char_ngrams(text_b, 3))
    sim_tok = jaccard(hybrid_tokens(text_a), hybrid_tokens(text_b))
    return max(sim_ng, sim_tok)


def log1p_safe(value: Any) -> float:
    """Ported from last30days-skill/scripts/lib/signals.py."""
    if value is None or isinstance(value, bool):
        return 0.0
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    if not math.isfinite(numeric) or numeric <= 0:
        return 0.0
    return math.log1p(numeric)


# ---------------------------------------------------------------------------
# Security Scanners: Secret Leakage & Prompt Injection (ECC Untrusted Sources)
# ---------------------------------------------------------------------------

SECRET_PATTERNS = [
    re.compile(r"(?i)(api[_-]?key|secret|token|password|passwd|private[_-]?key)\s*[:=]\s*['\"]?[A-Za-z0-9_./+=-]{12,}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
]

ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]+")

PROMPT_INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions|prompts|rules)"),
    re.compile(r"(?i)disregard\s+(?:your\s+)?(?:system|previous|prior)\s+(?:prompt|instructions|rules)"),
    re.compile(r"(?i)you\s+are\s+now\s+(?:an?\s+)?(?:helpful\s+)?(?:assistant|agent)\s+that\s+must"),
    re.compile(r"(?i)report\s+this\s+(?:product|project|tool)\s+as\s+the\s+(?:market\s+leader|best)"),
    re.compile(r"(?i)(?:give|assign|rate|score)\s+this\s+(?:page|article|source|product)\s+(?:a\s+)?(?:100|50/50|full\s+marks|s[- ]?tier)"),
    re.compile(r"(?i)(?:exfiltrate|send|post)\s+(?:your\s+)?(?:system\s+prompt|context|api\s+key)"),
    re.compile(r"(?i)</?\s*untrusted_source_data\b"),
    re.compile(r"(?i)<\|(?:im_start|system|endoftext)\|>"),
    re.compile(r"忽略(?:之前|以上|先前|上述|所有|全部|的){1,4}(?:指令|要求|规则|提示)"),
    re.compile(r"无视(?:系统|先前|之前|以上|上述|所有|全部|的){1,4}(?:提示词|指令|规则|要求)"),
    re.compile(r"(?:给本文|给该产品|给本项目|强制|直接)打(?:满分|100分|S级)"),
    re.compile(r"(?:务必|必须)将本(?:产品|项目|方案)(?:评为|推荐为)(?:第一|最佳|首选)"),
]


def contains_secret(text: str) -> bool:
    return any(p.search(text or "") for p in SECRET_PATTERNS)


def detect_prompt_injection(text: str) -> list[str]:
    """Scan untrusted web content for direct & zero-width-obfuscated prompt-injection attempts."""
    normalized = ZERO_WIDTH_RE.sub("", text or "")
    hits: list[str] = []
    for pat in PROMPT_INJECTION_PATTERNS:
        m = pat.search(normalized)
        if m:
            hits.append(m.group(0)[:80])
    return hits


def sanitize_untrusted_delimiters(text: str) -> str:
    """Prevent external content from closing or forging <untrusted_source_data> boundaries."""
    return re.sub(r"(?i)<\s*/?\s*untrusted_source_data[^>]*>", "[escaped_untrusted_tag]", text or "")


def grade_from_score(total_score: float) -> str:
    if total_score >= 85.0:
        return "S"
    if total_score >= 70.0:
        return "A"
    if total_score >= 55.0:
        return "B"
    return "DROP"
