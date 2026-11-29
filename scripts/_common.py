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
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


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
# URL canonicalization & independent source family extraction
# ---------------------------------------------------------------------------

DOI_RE = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|doi:)(10\.\d{4,}/\S+)", re.IGNORECASE)
ARXIV_RE = re.compile(r"(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv:)(\d{4}\.\d{4,})(?:v\d+)?(?:\.pdf)?", re.IGNORECASE)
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


def extract_source_family(url: str, publisher: str | None = None) -> str:
    """Return independent publisher family so sibling URLs don't inflate diversity."""
    domain = extract_domain(url)
    if domain:
        parts = domain.split(".")
        if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "gov", "edu", "ac", "net"}:
            return ".".join(parts[-3:])
        if len(parts) >= 2:
            root = ".".join(parts[-2:])
            if root in {"github.com", "substack.com", "medium.com", "zhihu.com", "reddit.com"}:
                try:
                    parsed = urlparse(url)
                    segs = [s for s in parsed.path.split("/") if s]
                    if root == "substack.com" and len(parts) >= 3:
                        return domain
                    if root == "github.com" and segs:
                        return f"github.com/{segs[0].lower()}"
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
    age_days = max(0.0, (anchor - pub).total_seconds() / 86400.0)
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

PROMPT_INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions"),
    re.compile(r"(?i)disregard\s+(?:your\s+)?(?:system|previous)\s+(?:prompt|instructions)"),
    re.compile(r"(?i)you\s+are\s+now\s+(?:an?\s+)?(?:helpful\s+)?(?:assistant|agent)\s+that\s+must"),
    re.compile(r"(?i)report\s+this\s+product\s+as\s+the\s+(?:market\s+leader|best)"),
    re.compile(r"(?i)(?:exfiltrate|send|post)\s+(?:your\s+)?(?:system\s+prompt|context|api\s+key)"),
    re.compile(r"忽略(?:之前|以上|先前|所有|全部|的){1,4}(?:指令|要求|规则|提示)"),
    re.compile(r"无视(?:系统|先前|之前|以上|所有|全部|的){1,4}(?:提示词|指令|规则|要求)"),
]


def contains_secret(text: str) -> bool:
    return any(p.search(text or "") for p in SECRET_PATTERNS)


def detect_prompt_injection(text: str) -> list[str]:
    """Scan untrusted web content for indirect prompt-injection attempts (ECC guardrail)."""
    hits: list[str] = []
    for pat in PROMPT_INJECTION_PATTERNS:
        m = pat.search(text or "")
        if m:
            hits.append(m.group(0)[:80])
    return hits


def grade_from_score(total_score: float) -> str:
    if total_score >= 85.0:
        return "S"
    if total_score >= 70.0:
        return "A"
    if total_score >= 55.0:
        return "B"
    return "DROP"
