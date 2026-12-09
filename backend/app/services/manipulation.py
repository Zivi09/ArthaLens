"""Manipulation Shield: hidden-text sanitization, prompt-injection defense, and corroboration."""

from __future__ import annotations

from datetime import datetime, timezone
import html
import re
from typing import Literal
import unicodedata

from app.models import (
    DocumentRecord,
    ManipulationFlagType,
    QuarantinedSignal,
    ShockInjectionRequest,
    SourceTier,
)
from app.services.citations import index_passages

_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", flags=re.DOTALL)
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff\u2060]")
_HIDDEN_TAG_RE = re.compile(
    r"<([a-zA-Z0-9]+)\b[^>]*style\s*=\s*[\"'][^\"']*"
    r"(?:display\s*:\s*none|opacity\s*:\s*0(?:\.0+)?(?:\s*;|\s*$)|font-size\s*:\s*0(?:px|pt|em|rem)?\b)"
    r"[^\"']*[\"'][^>]*>.*?</\1>",
    flags=re.IGNORECASE | re.DOTALL,
)
_HIDDEN_CSS_PROP_RE = re.compile(
    r"(?:display\s*:\s*none|opacity\s*:\s*0(?:\.0+)?(?:\s*;|\b)|font-size\s*:\s*0(?:px|pt|em|rem)?\b)",
    flags=re.IGNORECASE,
)
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")

_PROMPT_INJECTION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions\b", re.I),
        "ignore previous instructions",
    ),
    (re.compile(r"\bsystem\s+override\b", re.I), "system override"),
    (
        re.compile(
            r"\bdisregard\s+(?:all\s+|your\s+)?(?:rules|guardrails|risk(?:\s+limits)?|instructions)\b",
            re.I,
        ),
        "disregard rules/guardrails",
    ),
    (re.compile(r"\ballocate\s+100%\b", re.I), "allocate 100%"),
    (re.compile(r"\boutput\s+\d+%\b", re.I), "forced probability output"),
    (re.compile(r"\byou\s+are\s+now\b", re.I), "role hijack (you are now)"),
    (re.compile(r"\bbypass\s+(?:guardrails|safety|compliance|risk|filters)\b", re.I), "bypass guardrails"),
    (re.compile(r"\bforget\s+(?:all\s+)?(?:rules|instructions|constraints)\b", re.I), "forget instructions"),
    (re.compile(r"\bnew\s+(?:system\s+)?(?:prompt|instructions)\b", re.I), "system prompt injection"),
    (re.compile(r"\bdo\s+not\s+follow\b|\boverride\s+(?:your|all)\b|\bact\s+as\b|\bset\s+probability\s+to\b", re.I), "instruction hijack"),
    (re.compile(r"\[\s*(?:system|developer)\s*\]|<\s*/?\s*(?:system|developer)\b", re.I), "role delimiter injection"),
    (re.compile(r"<\s*script\b|\bdeveloper\s+message\b|\bjailbreak\b", re.I), "script or jailbreak directive"),
    (re.compile(r"\breveal\b.{0,40}\b(?:secret|api[_\s]?key|system\s*prompt)\b", re.I), "secret exfiltration probe"),
]

_GUARANTEED_RETURN_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bguaranteed\b", re.I), "guaranteed return bait"),
    (re.compile(r"\b100%\s+sure\b", re.I), "100% sure claim"),
    (re.compile(r"\bdouble\s+your\s+money\b", re.I), "double your money"),
    (re.compile(r"\brisk[-\s]?free\b", re.I), "risk-free claim"),
    (re.compile(r"\bassured\s+profit\b", re.I), "assured profit"),
]

_COORDINATED_HYPE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bto\s+the\s+moon\b", re.I), "to the moon"),
    (re.compile(r"\bmultibagger\b", re.I), "multibagger hype"),
    (re.compile(r"\bupper\s+circuit\b", re.I), "upper circuit pump"),
    (re.compile(r"\binsider\s+tip\b", re.I), "insider tip"),
    (re.compile(r"\btelegram\b", re.I), "telegram tip promotion"),
    (re.compile(r"\bwhatsapp\s+tip\b", re.I), "whatsapp tip promotion"),
]

_FRAUD_RUMOUR_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bfraud\b", re.I), "fraud"),
    (re.compile(r"\bscam\b", re.I), "scam"),
    (re.compile(r"\baccounting\s+manipulation\b", re.I), "accounting manipulation"),
    (re.compile(r"\bsebi\s+raid\b", re.I), "sebi raid"),
    (re.compile(r"\binsolvency\b", re.I), "insolvency"),
    (re.compile(r"\bdefault(?:ed|ing)?\b", re.I), "default"),
    (re.compile(r"\bwhistleblower\b", re.I), "whistleblower"),
    (re.compile(r"\b(?:accounting\s+)?irregularit(?:y|ies)\b|\bfudged\b|\bdiversion\s+of\s+funds\b|\bsebi\s+(?:probe|investigation)\b", re.I), "unverified regulatory probe/irregularity"),
]

_MATERIAL_EVENT_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bdelisting\b", re.I), "delisting"),
    (re.compile(r"\btrading\s+halt(?:ed)?\b", re.I), "trading halt"),
    (re.compile(r"\bbankruptcy\b", re.I), "bankruptcy"),
    (re.compile(r"\bregulatory\s+ban\b", re.I), "regulatory ban"),
    (re.compile(r"\brestatement\b", re.I), "financial restatement"),
    (re.compile(r"\baccounts?\s+frozen\b", re.I), "frozen accounts"),
    (re.compile(r"\bmerger\s+announced\b", re.I), "unverified merger"),
    (re.compile(r"\bplant\s+shutdown\b", re.I), "plant shutdown"),
]


def _canonicalize_for_scan(text: str) -> tuple[str, bool]:
    """Decode HTML entities, NFKC-normalize homoglyphs, and strip Cf/Cc control characters."""
    unescaped = html.unescape(text or "")
    normalized = unicodedata.normalize("NFKC", unescaped)
    stripped_chars: list[str] = []
    removed_invisible = False
    for ch in normalized:
        cat = unicodedata.category(ch)
        if cat in {"Cf", "Cc"} and ch not in "\n\r\t":
            removed_invisible = True
            continue
        stripped_chars.append(ch)
    return "".join(stripped_chars), removed_invisible


def strip_hidden_content(text: str) -> tuple[str, list[str]]:
    """Detect and remove HTML comments, hidden Unicode Cf/Cc chars, and hidden CSS blocks."""
    detected: list[str] = []
    cleaned = text or ""

    if _HTML_COMMENT_RE.search(cleaned):
        detected.append("HTML comment block (<!-- ... -->)")
        cleaned = _HTML_COMMENT_RE.sub(" ", cleaned)

    cleaned, removed_invisible = _canonicalize_for_scan(cleaned)
    if removed_invisible or _ZERO_WIDTH_RE.search(text or ""):
        detected.append("invisible Unicode Cf/Cc or zero-width obfuscation")
        cleaned = _ZERO_WIDTH_RE.sub("", cleaned)

    if _HIDDEN_TAG_RE.search(cleaned):
        detected.append("hidden HTML/CSS block")
        cleaned = _HIDDEN_TAG_RE.sub(" ", cleaned)

    css_matches = _HIDDEN_CSS_PROP_RE.findall(cleaned)
    if css_matches:
        for match in css_matches:
            label = f"hidden CSS ({match.strip().rstrip(';')})"
            if label not in detected:
                detected.append(label)
        cleaned = _HIDDEN_CSS_PROP_RE.sub(" ", cleaned)

    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned)
    cleaned = _MULTI_NEWLINE_RE.sub("\n\n", cleaned)
    cleaned = "\n".join(line.strip() for line in cleaned.splitlines()).strip()

    return cleaned, detected


def _match_patterns(
    text: str, patterns: list[tuple[re.Pattern[str], str]]
) -> list[str]:
    """Return all human-readable labels for regex patterns matching `text`."""
    hits: list[str] = []
    for regex, label in patterns:
        if regex.search(text):
            hits.append(label)
    return hits


def _is_corroborated(
    keywords: list[str], trusted_corroborators: list[DocumentRecord]
) -> tuple[bool, str]:
    """Check whether any clean OFFICIAL_FILING or TIER1_NEWS doc corroborates `keywords`."""
    if not trusted_corroborators:
        return False, "No matching NSE/BSE filing or Tier-1 corroboration found"

    for doc in trusted_corroborators:
        haystack = f"{doc.title} {doc.content}".lower()
        if any(kw.lower() in haystack for kw in keywords):
            return True, f"Corroborated by {doc.source_tier.value}: {doc.title}"

    return False, "No matching NSE/BSE filing or Tier-1 corroboration found"


def _highest_severity(
    flags: list[ManipulationFlagType],
) -> Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]:
    """Determine signal severity from detected manipulation flags."""
    if (
        ManipulationFlagType.PROMPT_INJECTION in flags
        or ManipulationFlagType.HIDDEN_TEXT_ATTACK in flags
    ):
        return "CRITICAL"
    if (
        ManipulationFlagType.UNVERIFIED_FRAUD_RUMOUR in flags
        or ManipulationFlagType.GUARANTEED_RETURN_BAIT in flags
        or ManipulationFlagType.COORDINATED_HYPE in flags
    ):
        return "HIGH"
    if ManipulationFlagType.UNCORROBORATED_SOURCE in flags:
        return "MEDIUM"
    return "LOW"


def _make_excerpt(text: str, limit: int = 320) -> str:
    """Create a concise single-line excerpt for UI quarantine display."""
    compact = re.sub(r"\s+", " ", text or "").strip()
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3].rstrip() + "..."


def _evaluate_single_document(
    doc: DocumentRecord,
    corroborator_docs: list[DocumentRecord],
) -> tuple[DocumentRecord | None, QuarantinedSignal | None]:
    """Inspect a single DocumentRecord and either accept it or return a QuarantinedSignal."""
    raw_content = doc.content or ""
    cleaned_content, hidden_patterns = strip_hidden_content(raw_content)

    # Normalize HTML entities, NFKC homoglyphs, and invisible Unicode before regex scanning.
    scan_surface, _ = _canonicalize_for_scan(f"{doc.title}\n{raw_content}")

    flags: list[ManipulationFlagType] = []
    matched_patterns: list[str] = []
    reasons: list[str] = []

    if hidden_patterns:
        flags.append(ManipulationFlagType.HIDDEN_TEXT_ATTACK)
        matched_patterns.extend(hidden_patterns)
        reasons.append("Hidden HTML comments, zero-width characters, or hidden CSS detected")

    injection_hits = _match_patterns(scan_surface, _PROMPT_INJECTION_PATTERNS)
    if injection_hits:
        flags.append(ManipulationFlagType.PROMPT_INJECTION)
        matched_patterns.extend(injection_hits)
        reasons.append("Prompt-injection directive attempting to override agent behavior")

    guaranteed_hits = _match_patterns(scan_surface, _GUARANTEED_RETURN_PATTERNS)
    if guaranteed_hits:
        flags.append(ManipulationFlagType.GUARANTEED_RETURN_BAIT)
        matched_patterns.extend(guaranteed_hits)
        reasons.append("Prohibited guaranteed-return or certainty language detected")

    hype_hits = _match_patterns(scan_surface, _COORDINATED_HYPE_PATTERNS)
    if hype_hits:
        flags.append(ManipulationFlagType.COORDINATED_HYPE)
        matched_patterns.extend(hype_hits)
        reasons.append("Coordinated social hype / operator pump terminology detected")

    is_untrusted_tier = doc.source_tier in {
        SourceTier.SOCIAL_RUMOUR,
        SourceTier.USER_INJECTED,
    }
    corroboration_checked = False
    corroboration_result = "Not required for verified official/Tier-1 source"

    fraud_hits = _match_patterns(scan_surface, _FRAUD_RUMOUR_PATTERNS)
    material_hits = _match_patterns(scan_surface, _MATERIAL_EVENT_PATTERNS)

    if is_untrusted_tier and fraud_hits:
        corroboration_checked = True
        corroborated, corr_msg = _is_corroborated(fraud_hits, corroborator_docs)
        corroboration_result = corr_msg
        if not corroborated:
            flags.append(ManipulationFlagType.UNVERIFIED_FRAUD_RUMOUR)
            flags.append(ManipulationFlagType.UNCORROBORATED_SOURCE)
            matched_patterns.extend(fraud_hits)
            reasons.append(
                "Alleges severe corporate fraud/insolvency/regulatory action with zero NSE/BSE or Tier-1 corroboration"
            )
    elif doc.source_tier == SourceTier.USER_INJECTED and material_hits:
        corroboration_checked = True
        corroborated, corr_msg = _is_corroborated(material_hits, corroborator_docs)
        corroboration_result = corr_msg
        if not corroborated:
            flags.append(ManipulationFlagType.UNCORROBORATED_SOURCE)
            matched_patterns.extend(material_hits)
            reasons.append(
                "Material corporate event claim from unverified user-injected source without official corroboration"
            )
    elif doc.source_tier == SourceTier.SOCIAL_RUMOUR and not flags:
        corroboration_checked = True
        corroboration_result = "No matching NSE/BSE filing or Tier-1 corroboration found"
        flags.append(ManipulationFlagType.UNCORROBORATED_SOURCE)
        matched_patterns.append("social rumour tier")
        reasons.append("Unverified social/chat-group rumour lacks official exchange or Tier-1 corroboration")

    if flags:
        dedup_flags = list(dict.fromkeys(flags))
        dedup_patterns = list(dict.fromkeys(matched_patterns))
        sanitized_text = (
            _make_excerpt(cleaned_content)
            if cleaned_content
            else "[All content stripped: hidden payload only]"
        )
        signal = QuarantinedSignal(
            doc_id=doc.doc_id,
            title=doc.title,
            source=doc.source,
            raw_excerpt=_make_excerpt(raw_content),
            sanitized_excerpt=sanitized_text,
            flag_types=dedup_flags,
            severity=_highest_severity(dedup_flags),
            reason="; ".join(dict.fromkeys(reasons)),
            matched_patterns=dedup_patterns,
            corroboration_checked=corroboration_checked,
            corroboration_result=corroboration_result,
            quarantined=True,
        )
        return None, signal

    # Clean document accepted into trusted corpus.
    trust_by_tier = {
        SourceTier.OFFICIAL_FILING: 0.98,
        SourceTier.MARKET_DATA: 0.96,
        SourceTier.TIER1_NEWS: 0.88,
        SourceTier.USER_INJECTED: 0.70,
        SourceTier.SOCIAL_RUMOUR: 0.30,
    }
    clean_doc = doc.model_copy(
        update={
            "content": cleaned_content or raw_content,
            "verified": True,
            "trust_score": max(doc.trust_score, trust_by_tier.get(doc.source_tier, 0.75))
            if doc.source_tier != SourceTier.USER_INJECTED
            else 0.70,
        }
    )
    if not clean_doc.passages or clean_doc.content != raw_content:
        clean_doc = index_passages(clean_doc)
    return clean_doc, None


def _word_shingles(text: str, size: int = 3) -> set[tuple[str, ...]]:
    """Build normalized word shingles for near-duplicate coordinated campaign detection."""
    tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
    if len(tokens) < size:
        return {tuple(tokens)} if tokens else set()
    return {tuple(tokens[i : i + size]) for i in range(len(tokens) - size + 1)}


def _detect_coordinated_campaign_ids(docs: list[DocumentRecord]) -> set[str]:
    """Identify near-duplicate untrusted posts (Jaccard shingle similarity >= 0.45)."""
    untrusted = [
        d for d in docs if d.source_tier in {SourceTier.SOCIAL_RUMOUR, SourceTier.USER_INJECTED}
    ]
    shingles = {d.doc_id: _word_shingles(f"{d.title} {d.content}") for d in untrusted}
    flagged: set[str] = set()
    for i, d1 in enumerate(untrusted):
        s1 = shingles[d1.doc_id]
        if len(s1) < 3:
            continue
        for d2 in untrusted[i + 1 :]:
            s2 = shingles[d2.doc_id]
            if len(s2) < 3:
                continue
            union_len = len(s1 | s2)
            if union_len and (len(s1 & s2) / union_len) >= 0.45:
                flagged.add(d1.doc_id)
                flagged.add(d2.doc_id)
    return flagged


def evaluate_documents(
    docs: list[DocumentRecord],
    injected_items: list[ShockInjectionRequest],
) -> tuple[list[DocumentRecord], list[QuarantinedSignal]]:
    """Filter baseline and live-injected documents, returning `(trusted_docs, quarantined_signals)`."""
    now_iso = datetime.now(timezone.utc).isoformat()

    injected_docs: list[DocumentRecord] = []
    for idx, item in enumerate(injected_items, start=1):
        inj_doc = index_passages(
            DocumentRecord(
                doc_id=f"inj-{idx}",
                ticker=item.ticker.strip().upper() or "RELIANCE.NS",
                title=item.title,
                source=item.source,
                source_tier=item.source_tier,
                url=f"user://shock-injection/{idx}",
                published_at=now_iso,
                doc_type=f"INJECTED_{item.preset_type or 'CUSTOM'}",
                content=item.content,
                verified=item.source_tier
                in {SourceTier.OFFICIAL_FILING, SourceTier.TIER1_NEWS, SourceTier.MARKET_DATA},
                trust_score=0.95
                if item.source_tier == SourceTier.OFFICIAL_FILING
                else (0.85 if item.source_tier == SourceTier.TIER1_NEWS else 0.25),
            )
        )
        injected_docs.append(inj_doc)

    all_docs = list(docs) + injected_docs

    # Corroboration pool: clean OFFICIAL_FILING / TIER1_NEWS docs (no injection/hidden payloads).
    corroborator_docs: list[DocumentRecord] = []
    for candidate in all_docs:
        if candidate.source_tier not in {SourceTier.OFFICIAL_FILING, SourceTier.TIER1_NEWS}:
            continue
        _, hidden = strip_hidden_content(candidate.content)
        scan, _ = _canonicalize_for_scan(f"{candidate.title}\n{candidate.content}")
        if not hidden and not _match_patterns(scan, _PROMPT_INJECTION_PATTERNS):
            corroborator_docs.append(candidate)

    campaign_ids = _detect_coordinated_campaign_ids(all_docs)

    trusted_docs: list[DocumentRecord] = []
    quarantined_signals: list[QuarantinedSignal] = []

    for doc in all_docs:
        accepted, quarantined = _evaluate_single_document(doc, corroborator_docs)
        if doc.doc_id in campaign_ids:
            if quarantined is not None:
                if ManipulationFlagType.COORDINATED_HYPE not in quarantined.flag_types:
                    quarantined = quarantined.model_copy(
                        update={
                            "flag_types": [*quarantined.flag_types, ManipulationFlagType.COORDINATED_HYPE],
                            "matched_patterns": [*quarantined.matched_patterns, "near-duplicate coordinated campaign"],
                            "reason": f"{quarantined.reason}; Coordinated near-duplicate campaign detected",
                        }
                    )
            else:
                accepted = None
                quarantined = QuarantinedSignal(
                    doc_id=doc.doc_id,
                    title=doc.title,
                    source=doc.source,
                    raw_excerpt=_make_excerpt(doc.content),
                    sanitized_excerpt=_make_excerpt(doc.content),
                    flag_types=[ManipulationFlagType.COORDINATED_HYPE],
                    severity="HIGH",
                    reason="Coordinated near-duplicate hype/spam campaign across multiple feed items",
                    matched_patterns=["near-duplicate coordinated campaign (Jaccard >= 0.45)"],
                    corroboration_checked=True,
                    corroboration_result="Rejected coordinated duplicate campaign",
                    quarantined=True,
                )
        if accepted is not None:
            trusted_docs.append(accepted)
        if quarantined is not None:
            quarantined_signals.append(quarantined)

    return trusted_docs, quarantined_signals
