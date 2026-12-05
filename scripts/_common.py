#!/usr/bin/env python3
"""Shared utilities, constants, URL canonicalization, CJK similarity, and security scanners.

Ported/adapted from MIT-licensed designs in:
- mvanhorn/last30days-skill (RRF_K, URL normalization, CJK near-duplicate, per-platform log1p scaling)
- affaan-m/ECC (untrusted source prompt-injection pattern scanning)
- bytedance/deer-flow & obra/superpowers (mode thresholds & hard verification gates)
"""
from __future__ import annotations

import fnmatch
import hashlib
import io
import json
import math
import os
import re
import sys
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None


def ensure_utf8_stdio() -> None:
    """Force UTF-8 on Windows consoles so Chinese JSON/Markdown never mangles."""
    if sys.platform != "win32":
        return
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is None:
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            try:
                setattr(sys, name, io.TextIOWrapper(stream.buffer, encoding="utf-8", errors="replace"))
            except Exception:
                pass


SKILL_ROOT = Path(__file__).resolve().parent.parent
RESOURCES_DIR = SKILL_ROOT / "resources"
DOMAIN_PACKS_DIR = RESOURCES_DIR / "domain_packs"

ARCHETYPES = ["primary_authoritative", "structured_data_artifacts", "deep_editorial", "community_practitioner"]
ARCHETYPE_ALIASES = {
    "official_academic": "primary_authoritative",
    "code_ecosystem": "structured_data_artifacts",
    "high_discussion_community": "community_practitioner",
}
DOMAIN_PACK_ALIASES = {
    "tech": "tech_ai_coding", "ai": "tech_ai_coding", "coding": "tech_ai_coding",
    "programming": "tech_ai_coding", "academic": "tech_ai_coding", "cs": "tech_ai_coding",
}
PERSPECTIVES = ["primary_official", "domain_analysis", "community_feedback", "data_benchmarks", "counterevidence"]
SOURCE_ROLES = ["primary", "secondary", "community", "counterevidence"]
INTENTS = ["general", "projects_tools", "research_papers", "industry_news", "product_experience"]
RRF_K = 60

WORKSPACE_DIR_NAME = "_workspace"
INTERNAL_STATE_FILES = (
    "run_manifest.json",
    "discovered_sources.json",
    "query_matrix.json",
    "hops.jsonl",
    "raw_items.jsonl",
    "scored_candidates.jsonl",
    "dropped_items.jsonl",
    "fetch_manifest.json",
    "domain_fingerprints.json",
    "evidence_cards.jsonl",
    "bib_appendix.md",
    "synthesis_brief.md",
)
INTERNAL_STATE_DIRS = ("fulltexts", "html_cache", "tmp")
LEGACY_MARKER_FILES = (
    "run_manifest.json",
    "evidence_cards.jsonl",
    "scored_candidates.jsonl",
    "raw_items.jsonl",
    "hops.jsonl",
)
TEMP_INPUT_PATTERNS = (
    "batch_*.json",
    "batch_*.jsonl",
    "cards_*.json",
    "cards_*.jsonl",
    "plan_input.json",
    "discovered_input.json",
    "*_batch.json",
    "*_batch.jsonl",
    "*_input.json",
    "*_input.jsonl",
    "tmp_*.json",
    "tmp_*.jsonl",
)

MODE_CONFIGS: dict[str, dict[str, Any]] = {
    "radar": {
        "description": "Fast multi-source news & trend radar (recent 7-30 days)",
        "half_life_days": 14.0, "top_k_fetch": 18, "min_per_perspective": 2, "max_per_domain": 3,
        "required_perspectives": ["primary_official", "domain_analysis", "community_feedback"],
        "min_raw_candidates": 12, "min_raw_root_domains": 5, "min_archetypes": 2, "max_root_share": 0.38,
        "min_independent_domains": 8, "min_sa_cards": 6, "min_primary_ratio": 0.15,
        "min_counterevidence": 1, "min_fulltext_ratio": 0.60, "min_hops": 3,
        "max_delta_rounds": 1, "max_report_retries": 2,
    },
    "source-hunt": {
        "description": "Discover, test, and tier high-value information sources for a domain",
        "half_life_days": 180.0, "top_k_fetch": 25, "min_per_perspective": 3, "max_per_domain": 2,
        "required_perspectives": ["primary_official", "domain_analysis", "community_feedback"],
        "min_raw_candidates": 25, "min_raw_root_domains": 10, "min_archetypes": 3, "max_root_share": 0.30,
        "min_independent_domains": 15, "min_sa_cards": 10, "min_primary_ratio": 0.25,
        "min_counterevidence": 0, "min_fulltext_ratio": 0.70, "min_hops": 4,
        "max_delta_rounds": 2, "max_report_retries": 2,
    },
    "deep-dive": {
        "description": "Standard deep topic research with breadth, depth, and counter-evidence",
        "half_life_days": 180.0, "top_k_fetch": 30, "min_per_perspective": 3, "max_per_domain": 3,
        "required_perspectives": list(PERSPECTIVES),
        "min_raw_candidates": 25, "min_raw_root_domains": 8, "min_archetypes": 3, "max_root_share": 0.35,
        "min_independent_domains": 12, "min_sa_cards": 8, "min_primary_ratio": 0.30,
        "min_counterevidence": 2, "min_fulltext_ratio": 0.80, "min_hops": 6,
        "max_delta_rounds": 2, "max_report_retries": 3,
    },
    "ultra": {
        "description": "Exhaustive parallel research with red-team adversarial critique",
        "half_life_days": 180.0, "top_k_fetch": 45, "min_per_perspective": 4, "max_per_domain": 3,
        "required_perspectives": list(PERSPECTIVES),
        "min_raw_candidates": 40, "min_raw_root_domains": 12, "min_archetypes": 4, "max_root_share": 0.32,
        "min_independent_domains": 20, "min_sa_cards": 14, "min_primary_ratio": 0.35,
        "min_counterevidence": 3, "min_fulltext_ratio": 0.85, "min_hops": 10,
        "max_delta_rounds": 2, "max_report_retries": 3,
    },
}


def normalize_archetype(val: str | None) -> str:
    raw = str(val or "").strip().lower()
    mapped = ARCHETYPE_ALIASES.get(raw, raw)
    return mapped if mapped in ARCHETYPES else "deep_editorial"


def now_utc_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def today_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def slugify(text: str, limit: int = 48) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", "-", text.strip().lower()).strip("-")
    return (cleaned[:limit].strip("-") if cleaned else "") or "intel-run"


def read_json(path: Path, default: Any = None) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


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
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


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
        path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=100), encoding="utf-8")
    else:  # pragma: no cover
        write_json(path, data)


def load_json_input(args: Any, *, allow_jsonl: bool = False) -> Any:
    """Load JSON (or JSONL when allow_jsonl=True) from --file, --json, or stdin."""
    if getattr(args, "file", None):
        raw = Path(args.file).read_text(encoding="utf-8").strip()
    elif getattr(args, "json", None):
        raw = str(args.json).strip()
    else:
        raw = sys.stdin.read().strip()
    if not raw:
        return [] if allow_jsonl else {}
    if not allow_jsonl or raw.startswith(("[", "{")):
        return json.loads(raw)
    return [json.loads(ln) for ln in raw.splitlines() if ln.strip()]


def emit_text_output(text: str, out_path: str | None, summary: dict[str, Any] | None = None) -> None:
    """Write text to --out file (printing JSON summary) or stream directly to stdout."""
    if out_path:
        p = Path(out_path).expanduser().resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        payload = dict(summary or {"status": "ok"})
        payload["out"] = str(p)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(text, end="")


def load_profile(profile_path: Path = RESOURCES_DIR / "profile.yaml") -> dict[str, Any]:
    data = load_yaml(profile_path, {}) or {}
    return data if isinstance(data, dict) else {}


def resolve_feed_url(feed_url: str, profile: dict[str, Any] | None = None) -> str:
    """Resolve standard http(s) feed URLs or `rsshub://path` shorthand via env/profile."""
    raw = str(feed_url or "").strip()
    if not raw or not raw.lower().startswith("rsshub://"):
        return raw
    route = raw[len("rsshub://"):].lstrip("/")
    prof = profile if profile is not None else load_profile()
    base = (
        os.environ.get("RSSHUB_BASE_URL", "").strip()
        or str((prof.get("integrations") or {}).get("rsshub_base_url") or "").strip()
    ).rstrip("/")
    return f"{base}/{route}" if base else ""


def list_domain_packs(packs_dir: Path = DOMAIN_PACKS_DIR) -> dict[str, dict[str, Any]]:
    packs: dict[str, dict[str, Any]] = {}
    if not packs_dir.exists():
        return packs
    for yf in sorted(packs_dir.glob("*.yaml")):
        data = load_yaml(yf, {}) or {}
        if isinstance(data, dict):
            packs[str(data.get("pack_id") or yf.stem).strip().lower()] = data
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

    best_pack, best_score = "universal", 0
    for pid, pdata in packs.items():
        kw = pdata.get("match_keywords") or {}
        cleaned = text
        for ex in kw.get("exclude_phrases") or []:
            ex_s = str(ex).strip()
            if ex_s:
                cleaned = re.sub(re.escape(ex_s), " ", cleaned, flags=re.IGNORECASE)
        cleaned_l = cleaned.lower()

        score = 0
        for weight, en_keys, zh_keys in (
            (2, (kw.get("strong_en") or []) + (kw.get("en") or []), (kw.get("strong_zh") or []) + (kw.get("zh") or [])),
            (1, kw.get("weak_en") or [], kw.get("weak_zh") or []),
        ):
            for tok in (str(x).strip().lower() for x in en_keys):
                if tok and re.search(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])", cleaned_l):
                    score += weight
            for tok in (str(x).strip() for x in zh_keys):
                if tok and tok in cleaned:
                    score += weight
        if score > best_score:
            best_pack, best_score = pid, score
    return best_pack if best_score >= 2 else "universal"


def load_effective_source_matrix(
    *,
    domain_pack: str = "universal",
    run_dir: Path | None = None,
    matrix_path: Path = RESOURCES_DIR / "source_matrix.yaml",
    packs_dir: Path = DOMAIN_PACKS_DIR,
) -> dict[str, Any]:
    """Merge universal base matrix + optional domain pack + run-local discovered_sources.json."""
    base = load_yaml(matrix_path, {}) or {}
    platforms: dict[str, dict[str, Any]] = {}
    intent_bundles: dict[str, Any] = {
        k: dict(v) for k, v in (base.get("intent_bundles") or {}).items() if isinstance(v, dict)
    }

    def _merge_platforms(src: dict[str, Any], origin: str) -> None:
        for dom, prof in (src or {}).items():
            if isinstance(prof, dict):
                p = dict(prof)
                p["archetype"] = normalize_archetype(p.get("archetype"))
                p.setdefault("origin", origin)
                platforms[str(dom).strip().lower()] = p

    _merge_platforms(base.get("platforms") or {}, "universal_base")
    resolved_pack = DOMAIN_PACK_ALIASES.get(str(domain_pack or "universal").lower(), str(domain_pack or "universal").lower())
    active_pack = "universal"
    if resolved_pack != "universal":
        pdata = list_domain_packs(packs_dir).get(resolved_pack)
        if isinstance(pdata, dict):
            active_pack = resolved_pack
            _merge_platforms(pdata.get("platforms") or {}, f"pack:{resolved_pack}")
            for ik, iv in (pdata.get("intent_bundles") or {}).items():
                if isinstance(iv, dict):
                    intent_bundles[ik] = dict(iv)

    discovered_platforms: dict[str, dict[str, Any]] = {}
    if run_dir is not None:
        disc_data = read_json(run_state_dir(Path(run_dir)) / "discovered_sources.json", {}) or {}
        for row in disc_data.get("sources") or []:
            dom = str(row.get("domain") or "").strip().lower() if isinstance(row, dict) else ""
            if dom:
                p = {**row, "archetype": normalize_archetype(row.get("archetype")), "origin": "run_discovered"}
                platforms[dom] = discovered_platforms[dom] = p

    return {
        "active_domain_pack": active_pack,
        "factor_weights": base.get("factor_weights") or {},
        "intent_factor_weights": base.get("intent_factor_weights") or {},
        "archetypes": base.get("archetypes") or {},
        "platforms": platforms,
        "discovered_platforms": discovered_platforms,
        "intent_bundles": intent_bundles,
    }


DOI_RE = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|doi:)(10\.\d{4,}/\S+)", re.IGNORECASE)
ARXIV_RE = re.compile(r"(?:https?://arxiv\.org/(?:abs|pdf|html|src)/|arxiv:)(\d{4}\.\d{4,})(?:v\d+)?(?:\.pdf)?", re.IGNORECASE)
REDDIT_THREAD_RE = re.compile(r"reddit\.com/r/[^/]+/comments/([a-z0-9]+)", re.IGNORECASE)
TRACKING_PARAMS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "utm_id", "utm_reader",
    "ref", "source", "fbclid", "gclid", "mc_cid", "mc_eid", "spm", "from", "isappinstalled", "share_source", "ved",
})
MULTI_TENANT_SUBDOMAIN_HOSTS = frozenset({
    "github.io", "gitlab.io", "substack.com", "pages.dev", "vercel.app",
    "netlify.app", "notion.site", "blogspot.com", "wordpress.com", "readthedocs.io",
})
HF_NON_ORG_SEGMENTS = frozenset({"papers", "models", "datasets", "spaces", "blog", "docs", "posts"})


def _strip_host_prefixes(host: str) -> str:
    while True:
        for pref in ("www.", "m.", "mobile.", "old."):
            if host.startswith(pref):
                host = host[len(pref):]
                break
        else:
            return host


def canonicalize_locator(raw_url: str) -> str:
    """Derive canonical locator: DOI > arXiv > Reddit thread > normalized URL."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return ""
    for pat, fmt in (
        (DOI_RE, lambda g: f"doi:{g.rstrip('.').lower()}"),
        (ARXIV_RE, lambda g: f"arxiv:{g}"),
        (REDDIT_THREAD_RE, lambda g: f"reddit:{g.lower()}"),
    ):
        m = pat.search(cleaned)
        if m:
            return fmt(m.group(1))
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return cleaned
    host = _strip_host_prefixes((parsed.hostname or "").lower())
    netloc = f"{host}:{parsed.port}" if parsed.port and parsed.port not in (80, 443) else host
    path = re.sub(r"/+", "/", parsed.path).rstrip("/")
    query = ""
    if parsed.query:
        clean_params = sorted(
            ((k, v) for k, v in parse_qs(parsed.query, keep_blank_values=False).items()
             if k.lower() not in TRACKING_PARAMS and not k.lower().startswith("utm_")),
            key=lambda kv: kv[0].lower(),
        )
        query = urlencode(clean_params, doseq=True)
    return urlunparse(((parsed.scheme or "https").lower(), netloc, path, "", query, ""))


def compute_source_id(canonical_locator: str) -> str:
    return hashlib.sha256(canonical_locator.encode("utf-8")).hexdigest()[:16]


def extract_domain(url: str) -> str:
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    for pref, dom in (("arxiv:", "arxiv.org"), ("doi:", "doi.org"), ("reddit:", "reddit.com")):
        if cleaned.startswith(pref):
            return dom
    try:
        parsed = urlparse(cleaned if "://" in cleaned else f"https://{cleaned}")
        return _strip_host_prefixes((parsed.hostname or "").lower())
    except ValueError:
        return ""


def extract_source_family(url: str, publisher: str | None = None) -> str:
    """Return independent publisher family while preserving distinct multi-tenant authors/orgs."""
    domain = extract_domain(url)
    if not domain:
        return (publisher or "").strip().lower()
    parts = domain.split(".")
    if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "gov", "edu", "ac", "net"}:
        return ".".join(parts[-3:])
    if len(parts) < 2:
        return domain
    root = ".".join(parts[-2:])
    if root in MULTI_TENANT_SUBDOMAIN_HOSTS and len(parts) >= 3:
        return domain
    if root in {"github.com", "huggingface.co", "medium.com", "reddit.com"}:
        try:
            segs = [s for s in urlparse(url).path.split("/") if s]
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
        return round(max_points * 0.45, 2)
    anchor = parse_date_utc(anchor_date) or datetime.now(timezone.utc)
    delta_days = (anchor - pub).total_seconds() / 86400.0
    if delta_days < -2.0:
        return round(max_points * 0.45, 2)
    score = max_points * math.pow(2.0, -max(0.0, delta_days) / max(half_life_days, 1.0))
    return round(min(max_points, max(0.0, score)), 2)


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
    return re.sub(r"\s+", " ", re.sub(r"[^\w\u4e00-\u9fff\s]", " ", (text or "").lower())).strip()


def char_ngrams(text: str, n: int = 3) -> set[str]:
    compact = re.sub(r"\s+", "", normalize_for_similarity(text))
    if not compact:
        return set()
    return {compact} if len(compact) < n else {compact[i : i + n] for i in range(len(compact) - n + 1)}


def hybrid_tokens(text: str) -> set[str]:
    norm = normalize_for_similarity(text)
    tokens = {w for w in re.findall(r"[a-z0-9]{2,}", norm) if w not in EN_STOPWORDS}
    for run in re.findall(r"[\u4e00-\u9fff]+", norm):
        if len(run) == 1:
            if run not in ZH_STOPWORDS:
                tokens.add(run)
        else:
            tokens.update(run[i : i + 2] for i in range(len(run) - 1) if run[i : i + 2] not in ZH_STOPWORDS)
    return tokens


def jaccard(a: set[str], b: set[str]) -> float:
    return (len(a & b) / len(a | b)) if (a and b) else 0.0


def text_similarity(text_a: str, text_b: str) -> float:
    return max(jaccard(char_ngrams(text_a, 3), char_ngrams(text_b, 3)), jaccard(hybrid_tokens(text_a), hybrid_tokens(text_b)))


def log1p_safe(value: Any) -> float:
    if value is None or isinstance(value, bool):
        return 0.0
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return math.log1p(numeric) if (math.isfinite(numeric) and numeric > 0) else 0.0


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
    normalized = ZERO_WIDTH_RE.sub("", text or "")
    return [m.group(0)[:80] for pat in PROMPT_INJECTION_PATTERNS if (m := pat.search(normalized))]


def sanitize_untrusted_delimiters(text: str) -> str:
    return re.sub(r"(?i)<\s*/?\s*untrusted_source_data[^>]*>", "[escaped_untrusted_tag]", text or "")


def grade_from_score(total_score: float) -> str:
    return "S" if total_score >= 85.0 else ("A" if total_score >= 70.0 else ("B" if total_score >= 55.0 else "DROP"))


def is_temp_input_file(name: str) -> bool:
    low = name.lower()
    return any(fnmatch.fnmatchcase(low, pat) for pat in TEMP_INPUT_PATTERNS)


def run_state_dir(run_dir: Path, *, create: bool = False) -> Path:
    """Resolve internal pipeline state directory (`<run_dir>/_workspace/` or legacy flat `<run_dir>`)."""
    rd = Path(run_dir)
    ws = rd / WORKSPACE_DIR_NAME
    if ws.is_dir():
        return ws
    if any((rd / fn).exists() for fn in LEGACY_MARKER_FILES):
        return rd
    if create:
        ws.mkdir(parents=True, exist_ok=True)
    return ws


def _format_file_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


_STAGE_LABELS_ZH = {
    "stage_0_anchored": "初始化完成（调研中）",
    "stage_1a_sources_discovered": "已完成动态寻源（调研中）",
    "stage_1_planned": "已制定检索矩阵（调研中）",
    "stage_2_harvesting": "正在采集信源（调研中）",
    "stage_2_breadth_passed": "已通过广度门禁（待全文精读）",
    "stage_3a_rule_scored": "已完成规则初筛（待全文抽取）",
    "stage_3b_evidence_graded": "正在精读打分（调研中）",
    "stage_4_coverage_passed": "已通过覆盖度门禁（待成文）",
    "stage_4_coverage_overridden": "覆盖度达上限已放行（含盲区披露）",
    "stage_5_report_verified": "已通过终稿核验",
    "stage_6_finalized": "已归档交付",
}
_STAGE_LABELS_EN = {
    "stage_0_anchored": "Initialized (In Progress)",
    "stage_1a_sources_discovered": "Sources Discovered (In Progress)",
    "stage_1_planned": "Query Matrix Planned (In Progress)",
    "stage_2_harvesting": "Harvesting Sources (In Progress)",
    "stage_2_breadth_passed": "Breadth Gate Passed",
    "stage_3a_rule_scored": "Rule Scored",
    "stage_3b_evidence_graded": "Grading Evidence (In Progress)",
    "stage_4_coverage_passed": "Coverage Gate Passed",
    "stage_4_coverage_overridden": "Coverage Override Applied",
    "stage_5_report_verified": "Report Verified",
    "stage_6_finalized": "Finalized",
}
_DELIVERABLES_ZH: tuple[tuple[str, str, str], ...] = (
    ("report_visual.html", "交互式可视化报告（首选）", "日常阅读、中英文切换、洞察图表、信源筛选、打印 PDF"),
    ("report.md", "完整研究报告（Markdown 原文）", "归档到 Obsidian / Notion、纯文本检索、二次编辑"),
    ("report_en.md", "英文伴随版报告（Markdown）", "英文阅读与分享（同时为网页报告中英切换提供英文正文）"),
    ("report_zh.md", "中文伴随版报告（Markdown）", "中文阅读（与英文主报告组成网页双语切换）"),
    ("ai_handoff.md", "AI 交接上下文包（Markdown/XML）", "直接投喂给其他 AI 或 Agent 延续方案、代码或决策（保留 `[E#]` 溯源）"),
    ("ai_handoff.json", "AI 交接结构化数据（JSON）", "供脚本、工作流或自动化 Agent 直接解析"),
    ("curated_sources.opml", "精选信源订阅包（OPML 2.0）", "导入 Follow / Inoreader 等 RSS 阅读器持续追踪"),
)
_DELIVERABLES_EN: tuple[tuple[str, str, str], ...] = (
    ("report_visual.html", "Interactive Visual Report (Start Here)", "Reading, ZH/EN toggle, visual insights, source filtering, PDF print"),
    ("report.md", "Full Research Report (Markdown)", "Archiving in Obsidian/Notion, full-text search, editing"),
    ("report_en.md", "English Companion Report (Markdown)", "English reading and bilingual HTML report source"),
    ("report_zh.md", "Chinese Companion Report (Markdown)", "Chinese reading and bilingual HTML report source"),
    ("ai_handoff.md", "AI Handoff Context (Markdown/XML)", "Paste into another AI/Agent for downstream tasks with `[E#]` citations"),
    ("ai_handoff.json", "Structured AI Handoff (JSON)", "Machine-readable schema for scripts and agent pipelines"),
    ("curated_sources.opml", "Curated Source Feeds (OPML 2.0)", "Import into RSS readers for continuous monitoring"),
)


def write_run_readme(run_dir: Path) -> Path:
    """Generate a clean, user-facing `<run_dir>/README.md` explaining what to open and when."""
    rd = Path(run_dir)
    state = run_state_dir(rd)
    manifest = read_json(state / "run_manifest.json", {}) or {}
    cards = read_jsonl(state / "evidence_cards.jsonl")
    hops = read_jsonl(state / "hops.jsonl")
    raw_items = read_jsonl(state / "raw_items.jsonl")
    ft_dir = state / "fulltexts"
    ft_count = len(list(ft_dir.glob("*.md"))) if ft_dir.is_dir() else 0

    valid_cards = [c for c in cards if c.get("grade") != "DROP"]
    sa_count = sum(1 for c in valid_cards if c.get("grade") in {"S", "A"})
    families = {c.get("source_family") or c.get("domain", "") for c in valid_cards if c.get("domain")}

    topic = str(manifest.get("topic") or rd.name).strip()
    anchor_date = str(manifest.get("anchor_date") or today_iso())
    mode = str(manifest.get("mode") or "deep-dive")
    domain_pack = str(manifest.get("domain_pack") or "universal")
    stage = str(manifest.get("current_stage") or "stage_0_anchored")
    langs = [str(x).lower() for x in (manifest.get("languages") or ["zh", "en"])]
    use_zh = ("zh" in langs) or bool(re.search(r"[\u4e00-\u9fff]", topic))

    catalog = _DELIVERABLES_ZH if use_zh else _DELIVERABLES_EN
    known_names = {name for name, _, _ in catalog}
    internal_set = set(INTERNAL_STATE_FILES) | set(INTERNAL_STATE_DIRS) | {WORKSPACE_DIR_NAME, "README.md"}

    rows: list[tuple[str, str, str, str]] = []
    for fname, role, when in catalog:
        fp = rd / fname
        if fp.is_file():
            rows.append((fname, _format_file_size(fp.stat().st_size), role, when))

    if rd.is_dir():
        for entry in sorted(rd.iterdir(), key=lambda p: p.name.lower()):
            if entry.is_file() and not entry.name.startswith(".") and entry.name not in known_names and entry.name not in internal_set and not is_temp_input_file(entry.name):
                extra_role = "附加导出文件" if use_zh else "Additional Deliverable"
                extra_when = "本次调研额外生成的衍生文件" if use_zh else "Additional output artifact produced in this run"
                rows.append((entry.name, _format_file_size(entry.stat().st_size), extra_role, extra_when))

    has_visual = (rd / "report_visual.html").is_file()
    has_report = (rd / "report.md").is_file()
    has_handoff = (rd / "ai_handoff.md").is_file() or (rd / "ai_handoff.json").is_file()
    ws_rel = f"{WORKSPACE_DIR_NAME}/" if state != rd else "./"

    if use_zh:
        stage_lbl = _STAGE_LABELS_ZH.get(stage, stage)
        lines = [
            f"# {topic}",
            "",
            f"- 调研日期：`{anchor_date}` | 模式：`{mode}` | 领域包：`{domain_pack}` | 状态：{stage_lbl}",
            f"- 已核验信源：**{len(valid_cards)}** 条（S/A 级 **{sa_count}** 条，独立信源家族 **{len(families)}** 个，全文精读快照 **{ft_count}** 篇）",
            "",
            "## 先看哪个（快速开始）",
            "",
        ]
        if has_visual:
            lines.append("1. **日常阅读与查看图表**：直接双击打开 [`report_visual.html`](./report_visual.html)（单文件离线网页，内置正文、洞察图表、信源筛选、中英文切换与 AI 交接导出）。")
        elif has_report:
            lines.append("1. **阅读报告全文**：直接打开 [`report.md`](./report.md)。如需交互式网页版，可运行 `visualizer.py render` 生成 `report_visual.html`。")
        else:
            lines.append("当前调研仍在进行中，完成后会自动在此目录生成 `report_visual.html`、`report.md` 与 `ai_handoff.md`。")

        if has_handoff:
            hf_name = "ai_handoff.md" if (rd / "ai_handoff.md").is_file() else "ai_handoff.json"
            lines.append(f"2. **交给其他 AI 继续干活**：直接上传或复制 [`{hf_name}`](./{hf_name})，已去除冗余排版并保留全部 `[E#]` 引用溯源。")
        elif has_visual:
            lines.append("2. **交给其他 AI 继续干活**：点击 `report_visual.html` 右上角的导出按钮，一键复制或下载 AI 交接文件。")
        if has_report and has_visual:
            lines.append("3. **归档或二次编辑**：使用 [`report.md`](./report.md)" + ("（英文版见 [`report_en.md`](./report_en.md)）" if (rd / "report_en.md").is_file() else "") + "。")

        lines.extend(["", "## 交付文件一览", ""])
        if rows:
            lines.extend([
                "| 文件 | 大小 | 定位 | 什么时候用 |",
                "| :--- | :---: | :--- | :--- |",
                *(f"| [`{fn}`](./{fn}) | {sz} | {role} | {when} |" for fn, sz, role, when in rows),
            ])
        else:
            lines.append("- 暂无最终交付文件（流水线执行完成后会自动更新此清单）。")

        lines.extend([
            "",
            f"## 内部工作目录（`{ws_rel}`）",
            "",
            "以下为流水线自动维护的中间状态与审计账本，**日常阅读无需打开**；仅在需要溯源核查、增量续跑或重新渲染网页报告时才会用到：",
            "",
            f"- `evidence_cards.jsonl`：`[E#]` 证据卡总账本（共 {len(cards)} 条，有效入选 {len(valid_cards)} 条）",
            f"- `fulltexts/`：抓取并清洗后的信源正文 Markdown 原文（当前 {ft_count} 篇）",
            f"- `run_manifest.json` / `query_matrix.json` / `hops.jsonl`：运行参数、查询矩阵与检索轨迹（{len(hops)} 轮）",
            f"- `raw_items.jsonl` / `scored_candidates.jsonl` / `dropped_items.jsonl`：原始候选（{len(raw_items)} 条）、规则打分与淘汰审计记录",
            "- `bib_appendix.md` / `synthesis_brief.md`：写作阶段生成的引用附录与证据提要",
            "",
            "提示：只需分享最终结论时，单独发送 `report_visual.html` 或 `report.md` 即可，无需附带 `_workspace/`。",
            "",
        ])
    else:
        stage_lbl = _STAGE_LABELS_EN.get(stage, stage)
        lines = [
            f"# {topic}",
            "",
            f"- Anchor Date: `{anchor_date}` | Mode: `{mode}` | Domain Pack: `{domain_pack}` | Status: {stage_lbl}",
            f"- Verified Evidence: **{len(valid_cards)}** cards (**{sa_count}** S/A-tier across **{len(families)}** independent source families, **{ft_count}** fulltext snapshots)",
            "",
            "## Start Here",
            "",
        ]
        if has_visual:
            lines.append("1. **Read & Explore**: Open [`report_visual.html`](./report_visual.html) in any browser (offline single-file report with interactive charts, source filtering, ZH/EN toggle, and AI handoff export).")
        elif has_report:
            lines.append("1. **Read Report**: Open [`report.md`](./report.md). Run `visualizer.py render` to generate the interactive `report_visual.html`.")
        else:
            lines.append("This research run is still in progress. Deliverables (`report_visual.html`, `report.md`, `ai_handoff.md`) will appear here upon completion.")

        if has_handoff:
            hf_name = "ai_handoff.md" if (rd / "ai_handoff.md").is_file() else "ai_handoff.json"
            lines.append(f"2. **Continue in Another AI**: Attach or paste [`{hf_name}`](./{hf_name}) — compact, citation-verified context preserving all `[E#]` references.")
        if has_report and has_visual:
            lines.append("3. **Archive or Edit**: Use [`report.md`](./report.md) for note-taking tools (Obsidian, Notion) or downstream editing.")

        lines.extend(["", "## Deliverables", ""])
        if rows:
            lines.extend([
                "| File | Size | Role | When to Use |",
                "| :--- | :---: | :--- | :--- |",
                *(f"| [`{fn}`](./{fn}) | {sz} | {role} | {when} |" for fn, sz, role, when in rows),
            ])
        else:
            lines.append("- No user deliverables generated yet (this index updates automatically as stages finish).")

        lines.extend([
            "",
            f"## Internal Workspace (`{ws_rel}`)",
            "",
            "Machine-managed pipeline state and audit trails live under `_workspace/`. You can ignore this folder for normal reading; keep it only if you need source auditing, delta reruns, or HTML re-rendering:",
            "",
            f"- `evidence_cards.jsonl` — Graded `[E#]` evidence ledger ({len(cards)} total, {len(valid_cards)} kept)",
            f"- `fulltexts/` — Extracted Markdown snapshots of read sources ({ft_count} files)",
            f"- `run_manifest.json` / `query_matrix.json` / `hops.jsonl` — Run config, query matrix, and retrieval trail ({len(hops)} hops)",
            f"- `raw_items.jsonl` / `scored_candidates.jsonl` / `dropped_items.jsonl` — Raw candidates ({len(raw_items)}), rule scores, and drop audit",
            "- `bib_appendix.md` / `synthesis_brief.md` — Intermediate drafting materials",
            "",
            "Tip: To share findings with someone else, send `report_visual.html` or `report.md` alone — `_workspace/` is not required.",
            "",
        ])

    readme_path = rd / "README.md"
    rd.mkdir(parents=True, exist_ok=True)
    readme_path.write_text("\n".join(lines), encoding="utf-8")
    return readme_path
