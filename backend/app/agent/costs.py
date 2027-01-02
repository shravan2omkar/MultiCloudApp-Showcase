"""Cost Intelligence: dated pricing research, classification and INR estimates.

The data is a bundled research snapshot (``data/cost_research.json``) with the
official source URL and check date for every entry. The agent only *reports*
classification and recommendations; it never purchases, signs up, upgrades or
authorizes charges. Unknown services are reported as ``PRICING UNVERIFIED``
instead of guessed.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA_PATH = Path(__file__).resolve().parent / "data" / "cost_research.json"

CLASSIFICATIONS: tuple[str, ...] = (
    "GENUINELY FREE",
    "FREE WITH LIMITATIONS",
    "PAID",
    "TRIAL",
    "PRICING UNVERIFIED",
)

_CLASSIFICATION_RANK = {
    "GENUINELY FREE": 0,
    "FREE WITH LIMITATIONS": 1,
    "TRIAL": 2,
    "PRICING UNVERIFIED": 3,
    "PAID": 4,
}

_ENTRY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "render_free_web_service": ("render", "render free", "web service", "free web service", "hosting", "render.com"),
    "supabase_free_postgres": ("supabase free", "supabase", "free postgres", "free postgresql", "postgres free", "free database"),
    "supabase_pro": ("supabase pro", "pro database", "paid postgres", "paid database", "supabase paid"),
    "opentelemetry_stack": ("opentelemetry", "otel", "collector", "tracing sdk", "spans", "instrumentation"),
    "sentry_developer_free": ("sentry developer", "sentry free", "sentry free tier"),
    "sentry_team_trial": ("sentry team", "sentry trial", "sentry paid"),
    "grafana_cloud_free": ("grafana", "grafana cloud", "grafana free"),
    "better_stack_free": ("better stack", "betterstack", "better stack free"),
    "datadog_paid": ("datadog", "data dog"),
    "ollama_local_models": ("ollama", "local llm", "local model", "local ai", "open model", "open models", "self-hosted llm"),
    "openai_compatible_api": ("openai", "openai api", "openai-compatible", "openai compatible", "hosted llm", "hosted ai", "gpt", "chatgpt", "api key"),
    "github_oauth_app": ("github oauth", "github login", "github sign in", "github sign-in", "oauth app"),
    "aws_free_tier": ("aws", "amazon", "ec2", "aws free tier"),
    "gcp_free_tier": ("gcp", "google cloud", "google compute", "gce", "gcp free tier"),
    "oracle_cloud_always_free": ("oracle", "oci", "oracle cloud", "always free"),
}

_PROFILE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "distributed_tracing": (
        "distributed tracing", "tracing", "trace", "traces", "spans", "opentelemetry", "otel", "observability tracing",
    ),
    "monitoring": (
        "monitoring", "observability", "alerting", "alerts", "error tracking", "error monitoring",
        "uptime", "logging", "log drain", "telemetry", "sentry", "grafana", "datadog", "better stack",
    ),
    "ai_provider": (
        "ai", "llm", "model", "copilot", "chatbot", "agent", "openai", "ollama", "gpt",
    ),
    "hosting": ("hosting", "host", "render", "web service", "deploy", "deployment", "server"),
    "database": ("database", "postgres", "postgresql", "supabase", "storage"),
    "auth": ("auth", "login", "oauth", "sign-in", "sign in", "github"),
    "cloud_providers": ("cloud provider", "aws", "gcp", "oci", "oracle", "ec2", "compute", "vm", "virtual machine"),
    "default": ("stack", "project", "application", "app", "current", "overall", "everything"),
}

_GENERIC_WORDS = {
    "will", "this", "it", "that", "cost", "costs", "anything", "costing", "how", "much", "does", "do",
    "is", "are", "free", "price", "pricing", "charge", "charges", "charged", "expensive", "the", "a",
    "an", "to", "use", "run", "for", "of", "on", "in", "my", "our", "project", "app", "application",
    "stack", "if", "i", "we", "can", "could", "would", "be", "with", "about", "what", "any", "money",
    "pay", "paid", "need", "budget", "total", "monthly", "month", "inr", "rupees", "rs", "0", "there",
    "something", "upgrade", "extra",
}


@lru_cache(maxsize=1)
def load_cost_research() -> dict[str, Any]:
    with DATA_PATH.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("cost research snapshot is not an object")
    return data


def _norm(value: str) -> str:
    lowered = (value or "").lower().replace("_", " ").replace("-", " ")
    return " ".join(re.sub(r"[^a-z0-9\s]+", " ", lowered).split())


def _has_phrase(normalized: str, phrase: str) -> bool:
    """Word-boundary phrase check so short keywords ('ai', 'oci') do not match inside words."""

    if not phrase:
        return False
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", normalized) is not None


def _enrich(entry: dict[str, Any], rate: float) -> dict[str, Any]:
    """Attach a computed INR estimate (indicative) and normalise required fields."""

    row = dict(entry)
    usd = row.get("usd_monthly")
    if isinstance(usd, (int, float)):
        row["inr_monthly_estimate"] = round(float(usd) * rate, 2)
    else:
        row["inr_monthly_estimate"] = None
    row["classification"] = row.get("classification") if row.get("classification") in CLASSIFICATIONS else "PRICING UNVERIFIED"
    return row


def _public_entry(row: dict[str, Any]) -> dict[str, Any]:
    """Ensure every requested detail field exists for API consumers."""

    free = row.get("free_tier") if isinstance(row.get("free_tier"), dict) else {}
    return {
        "id": row.get("id"),
        "service": row.get("service"),
        "category": row.get("category"),
        "classification": row.get("classification"),
        "summary": row.get("summary"),
        "pricing_checked_on": row.get("pricing_checked_on"),
        "sources": list(row.get("sources") or []),
        "usd_monthly": row.get("usd_monthly"),
        "inr_monthly_estimate": row.get("inr_monthly_estimate"),
        "price_note": row.get("price_note"),
        "free_tier": {
            "eligible": bool(free.get("eligible")),
            "quotas": free.get("quotas"),
            "limits": free.get("limits"),
            "regions": free.get("regions"),
            "trial": free.get("trial"),
            "renewal": free.get("renewal"),
            "billing": free.get("billing"),
            "overages": free.get("overages"),
            "retention": free.get("retention"),
            "cancellation": free.get("cancellation"),
            "lock_in": free.get("lock_in"),
        },
        "alternatives": list(row.get("alternatives") or []),
        "notes": row.get("notes"),
    }


def _sort_key(row: dict[str, Any]) -> tuple[int, float, str]:
    rank = _CLASSIFICATION_RANK.get(str(row.get("classification")), 9)
    usd = row.get("usd_monthly")
    numeric = float(usd) if isinstance(usd, (int, float)) else 1_000_000.0
    return (rank, numeric, str(row.get("service") or ""))


def profiles() -> list[dict[str, Any]]:
    data = load_cost_research()
    return [
        {"id": key, "title": value.get("title"), "entries": list(value.get("entries") or [])}
        for key, value in (data.get("capability_profiles") or {}).items()
    ]


def analyze_cost(query: str) -> dict[str, Any]:
    """Classify the requested service/capability and return cheapest-viable-first analysis."""

    data = load_cost_research()
    rate = float((data.get("exchange_rate") or {}).get("rate") or 0.0)
    entries_by_id = {
        str(row.get("id")): _enrich(row, rate) for row in (data.get("entries") or []) if isinstance(row, dict)
    }
    profile_map = data.get("capability_profiles") or {}
    profile_headline = ""
    normalized = _norm(query)
    requested_phrase = " ".join((query or "").split())[:300]

    # 1. Specific service names mentioned by the user.
    matched_entries: list[str] = []
    for entry_id, keywords in _ENTRY_KEYWORDS.items():
        if entry_id not in entries_by_id:
            continue
        for keyword in keywords:
            keyword_norm = _norm(keyword)
            if not keyword_norm:
                continue
            if _has_phrase(normalized, keyword_norm):
                # Prefer the most specific match: do not treat "supabase free" as "supabase pro".
                if entry_id == "supabase_free_postgres" and _has_phrase(normalized, "pro"):
                    continue
                if entry_id == "sentry_developer_free" and (
                    _has_phrase(normalized, "team") or _has_phrase(normalized, "trial")
                ):
                    continue
                if entry_id == "supabase_pro" and _has_phrase(normalized, "free"):
                    continue
                if entry_id == "sentry_team_trial" and _has_phrase(normalized, "free"):
                    continue
                if entry_id not in matched_entries:
                    matched_entries.append(entry_id)
                break

    # 2. Capability profiles (broader intent).
    matched_profile: str | None = None
    best_profile_score = 0
    for profile_id, keywords in _PROFILE_KEYWORDS.items():
        if profile_id not in profile_map:
            continue
        for keyword in keywords:
            keyword_norm = _norm(keyword)
            if not keyword_norm:
                continue
            if _has_phrase(normalized, keyword_norm):
                # Longer keyword phrases are more specific.
                score = len(keyword_norm) + (5 if " " in keyword_norm else 0)
                if score > best_profile_score:
                    best_profile_score = score
                    matched_profile = profile_id

    is_generic = (
        not matched_entries
        and bool(normalized)
        and all(token in _GENERIC_WORDS for token in normalized.split())
    )
    unknown = False

    if matched_entries:
        # A named service wins over generic profile keywords, but keep its profile context when present.
        requested_rows = [entries_by_id[entry_id] for entry_id in matched_entries]
        primary = requested_rows[0]
        alternative_ids = [alt for alt in (primary.get("alternatives") or []) if alt in entries_by_id]
        related_ids: list[str] = []
        for entry_id in matched_entries + alternative_ids:
            if entry_id not in related_ids:
                related_ids.append(entry_id)
        pool = [entries_by_id[entry_id] for entry_id in related_ids]
        recommendations = sorted(pool, key=_sort_key)
        title = str(primary.get("service") or requested_phrase)
        paid_only_when = [
            str(primary.get("price_note") or "Verify the current official pricing before relying on a figure."),
        ]
        profile_id = matched_profile
    elif matched_profile:
        profile = profile_map.get(matched_profile) or {}
        ids = [entry_id for entry_id in (profile.get("entries") or []) if entry_id in entries_by_id]
        requested_rows = []
        recommendations = sorted([entries_by_id[entry_id] for entry_id in ids], key=_sort_key)
        title = str(profile.get("title") or requested_phrase or "Cost analysis")
        paid_only_when = [str(item) for item in (profile.get("paid_only_when") or [])]
        profile_id = matched_profile
        profile_headline = str(profile.get("headline_classification") or "")
    elif is_generic or not normalized:
        profile = profile_map.get("default") or {}
        ids = [entry_id for entry_id in (profile.get("entries") or []) if entry_id in entries_by_id]
        requested_rows = []
        recommendations = sorted([entries_by_id[entry_id] for entry_id in ids], key=_sort_key)
        title = str(profile.get("title") or "Platform running this app (web service + database + AI)")
        paid_only_when = [str(item) for item in (profile.get("paid_only_when") or [])]
        matched_profile = "default"
        profile_id = "default"
        profile_headline = str(profile.get("headline_classification") or "")
    else:
        unknown = True
        requested_rows = []
        recommendations = []
        title = requested_phrase or "Requested service"
        paid_only_when = [
            "Pricing for this request was not found in the dated research snapshot. Check the official "
            "provider pricing page before relying on any figure; do not assume it is free."
        ]
        profile_id = None

    summary_classifications: list[str] = []
    headline = str(profile_headline or "").strip().upper()
    if headline and headline in CLASSIFICATIONS:
        summary_classifications.append(headline)
    for row in requested_rows or recommendations:
        value = str(row.get("classification"))
        if value not in summary_classifications:
            summary_classifications.append(value)
    if unknown:
        summary_classifications = ["PRICING UNVERIFIED"]

    sources: list[str] = []
    for row in requested_rows + recommendations:
        for url in row.get("sources") or []:
            if url not in sources:
                sources.append(url)

    cheapest = recommendations[0] if recommendations else None

    return {
        "query": requested_phrase,
        "title": title,
        "matched_profile": profile_id,
        "checked_on": data.get("pricing_checked_on"),
        "classification": summary_classifications[0] if summary_classifications else "PRICING UNVERIFIED",
        "classifications": summary_classifications,
        "allowed_classifications": list(CLASSIFICATIONS),
        "requested": [_public_entry(row) for row in requested_rows],
        "recommendations": [_public_entry(row) for row in recommendations],
        "cheapest_viable": (
            {
                "id": cheapest.get("id"),
                "service": cheapest.get("service"),
                "classification": cheapest.get("classification"),
                "usd_monthly": cheapest.get("usd_monthly"),
                "inr_monthly_estimate": cheapest.get("inr_monthly_estimate"),
            }
            if cheapest is not None
            else None
        ),
        "paid_only_when": paid_only_when,
        "exchange_rate": dict(data.get("exchange_rate") or {}),
        "disclaimer": str(data.get("disclaimer") or ""),
        "sources": sources,
        "unverified": unknown,
        "target_budget": "INR 0",
    }


def classify_pricing_fragment(classification: str) -> str:
    """Normalise free-form labels to the allowed classification vocabulary."""

    value = (classification or "").strip().upper()
    return value if value in CLASSIFICATIONS else "PRICING UNVERIFIED"
