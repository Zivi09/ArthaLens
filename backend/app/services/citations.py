"""Programmatic passage indexing and verbatim citation verification."""

from __future__ import annotations

import hashlib
import re
from typing import Optional

from app.models import Citation, CitationAudit, CitedClaim, DocumentRecord, Passage

# Sentence boundary: punctuation (. ! ?) followed by whitespace and sentence start,
# avoiding common financial/numeric abbreviations like "Rs.", "Mr.", "Dr.", "vs.",
# "Inc.", "Ltd.", "No.", or decimals like "12.5%".
_ABBREV_PATTERN = re.compile(
    r"(?<!\bRs)(?<!\bMr)(?<!\bMs)(?<!\bDr)(?<!\bvs)(?<!\bNo)"
    r"(?<!\bLtd)(?<!\bPvt)(?<!\bInc)(?<!\bCorp)(?<!\bCo)(?<!\bSt)"
    r"(?<!\d)"
    r"(?<=[.!?])\s+(?=[\"'\(\[]?[A-Z0-9₹])"
)
_NEWLINE_SPLIT = re.compile(r"\n+")
_WHITESPACE_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"[A-Za-z0-9]+")
_NUMERIC_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9.])\d+(?:,\d+)*(?:\.\d+)?(?![A-Za-wyzA-WYZ0-9_])")


def extract_numeric_tokens(text: str) -> set[str]:
    """Extract normalized numeric magnitudes (e.g. '1,285.40' -> '1285.4') from text."""
    nums: set[str] = set()
    for match in _NUMERIC_TOKEN_RE.finditer(text or ""):
        raw = match.group().replace(",", "")
        try:
            nums.add(f"{float(raw):g}")
        except ValueError:
            continue
    return nums


def _normalize_ws(text: str) -> str:
    """Collapse all whitespace runs into single spaces and trim."""
    return _WHITESPACE_RE.sub(" ", text).strip()


def _split_block_with_offsets(block: str, base_offset: int) -> list[tuple[str, int, int]]:
    """Split a single non-newline block into sentence spans with exact char offsets."""
    spans: list[tuple[str, int, int]] = []
    cursor = 0
    for match in _ABBREV_PATTERN.finditer(block):
        end = match.start()
        segment = block[cursor:end]
        stripped = segment.strip()
        if stripped:
            lead = len(segment) - len(segment.lstrip())
            trail = len(segment) - len(segment.rstrip())
            spans.append((stripped, base_offset + cursor + lead, base_offset + end - trail))
        cursor = match.end()

    tail = block[cursor:]
    stripped_tail = tail.strip()
    if stripped_tail:
        lead = len(tail) - len(tail.lstrip())
        trail = len(tail) - len(tail.rstrip())
        spans.append(
            (stripped_tail, base_offset + cursor + lead, base_offset + len(block) - trail)
        )
    return spans


def index_passages(doc: DocumentRecord) -> DocumentRecord:
    """Split `doc.content` into sentence/clause Passage objects with exact offsets."""
    content = doc.content or ""
    if not content.strip():
        return doc.model_copy(update={"passages": []})

    raw_spans: list[tuple[str, int, int]] = []
    cursor = 0
    for nl_match in _NEWLINE_SPLIT.finditer(content):
        block = content[cursor : nl_match.start()]
        if block.strip():
            raw_spans.extend(_split_block_with_offsets(block, cursor))
        cursor = nl_match.end()

    tail_block = content[cursor:]
    if tail_block.strip():
        raw_spans.extend(_split_block_with_offsets(tail_block, cursor))

    if not raw_spans:
        stripped = content.strip()
        lead = len(content) - len(content.lstrip())
        trail = len(content) - len(content.rstrip())
        raw_spans = [(stripped, lead, len(content) - trail)]

    passages = [
        Passage(
            passage_id=f"{doc.doc_id}-p{idx}",
            doc_id=doc.doc_id,
            text=text,
            start_char=start,
            end_char=end,
            passage_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        )
        for idx, (text, start, end) in enumerate(raw_spans, start=1)
    ]
    return doc.model_copy(update={"passages": passages})


def find_best_passage(doc: DocumentRecord, query_terms: list[str]) -> Optional[Passage]:
    """Locate the highest-scoring matching Passage in `doc` for `query_terms`."""
    passages = doc.passages
    if not passages and doc.content.strip():
        passages = index_passages(doc).passages
    if not passages:
        return None

    cleaned_terms = [t.strip().lower() for t in query_terms if t and t.strip()]
    if not cleaned_terms:
        return passages[0]

    best_passage: Optional[Passage] = None
    best_score = 0.0

    for passage in passages:
        lower_text = passage.text.lower()
        words = set(_WORD_RE.findall(lower_text))
        unique_hits = 0
        total_score = 0.0

        for term in cleaned_terms:
            if " " in term:
                if term in lower_text:
                    unique_hits += 1
                    total_score += 2.5
            else:
                if term in words:
                    unique_hits += 1
                    total_score += 2.0 + 0.25 * min(lower_text.count(term), 4)
                elif len(term) >= 4 and term in lower_text:
                    unique_hits += 1
                    total_score += 1.0

        if unique_hits > 0:
            combined = total_score + unique_hits * 0.5
            if combined > best_score:
                best_score = combined
                best_passage = passage

    return best_passage


def make_citation(doc: DocumentRecord, passage: Passage) -> Citation:
    """Create a verified Citation anchored to a specific document passage with SHA-256 digest."""
    digest = passage.passage_sha256 or hashlib.sha256(passage.text.encode("utf-8")).hexdigest()
    return Citation(
        doc_id=doc.doc_id,
        passage_id=passage.passage_id,
        source_title=doc.title,
        source_url=doc.url,
        passage_quote=passage.text,
        passage_sha256=digest,
        verified_in_corpus=True,
    )


def verify_claim(
    claim: CitedClaim,
    trusted_docs: list[DocumentRecord],
    quarantined_ids: set[str] | None = None,
) -> CitedClaim:
    """Verify every citation of `claim` against `trusted_docs` and `quarantined_ids`."""
    quarantined = quarantined_ids or set()
    doc_map: dict[str, DocumentRecord] = {}
    passage_map: dict[tuple[str, str], Passage] = {}

    for raw_doc in trusted_docs:
        doc = raw_doc if raw_doc.passages or not raw_doc.content.strip() else index_passages(raw_doc)
        doc_map[doc.doc_id] = doc
        for passage in doc.passages:
            passage_map[(doc.doc_id, passage.passage_id)] = passage

    updated_citations: list[Citation] = []
    verified_count = 0
    saw_quarantined = False
    verified_passage_texts: list[str] = []

    for citation in claim.citations:
        if citation.doc_id in quarantined:
            saw_quarantined = True
            updated_citations.append(citation.model_copy(update={"verified_in_corpus": False}))
            continue

        doc = doc_map.get(citation.doc_id)
        if doc is None:
            updated_citations.append(citation.model_copy(update={"verified_in_corpus": False}))
            continue

        if not doc.verified:
            saw_quarantined = True
            updated_citations.append(citation.model_copy(update={"verified_in_corpus": False}))
            continue

        passage = passage_map.get((citation.doc_id, citation.passage_id))
        if passage is None:
            updated_citations.append(citation.model_copy(update={"verified_in_corpus": False}))
            continue

        norm_quote = _normalize_ws(citation.passage_quote)
        norm_passage = _normalize_ws(passage.text)
        is_match = bool(norm_quote) and norm_quote in norm_passage
        expected_sha = passage.passage_sha256 or hashlib.sha256(passage.text.encode("utf-8")).hexdigest()
        if citation.passage_sha256 and citation.passage_sha256 != expected_sha:
            is_match = False
        if is_match:
            verified_count += 1
            verified_passage_texts.append(passage.text)
        updated_citations.append(
            citation.model_copy(
                update={
                    "verified_in_corpus": is_match,
                    "passage_sha256": expected_sha if is_match else citation.passage_sha256,
                }
            )
        )

    claim_numbers = extract_numeric_tokens(claim.text)
    source_numbers = extract_numeric_tokens(" ".join(verified_passage_texts))
    missing_numbers = claim_numbers - source_numbers

    if saw_quarantined:
        status = "REJECTED_QUARANTINED"
    elif verified_count == 0 or missing_numbers:
        status = "REJECTED_UNSOURCED"
    else:
        status = "VERIFIED"

    return claim.model_copy(
        update={
            "citations": updated_citations,
            "verification_status": status,
        }
    )


def audit_claims(
    claims: list[CitedClaim],
    trusted_docs: list[DocumentRecord],
    quarantined_ids: set[str] | None = None,
) -> tuple[list[CitedClaim], CitationAudit]:
    """Programmatically audit a list of claims and compute CitationAudit metrics."""
    audited = [
        verify_claim(claim, trusted_docs, quarantined_ids=quarantined_ids)
        for claim in claims
    ]
    total_claims = len(audited)
    verified_claims = sum(1 for c in audited if c.verification_status == "VERIFIED")
    rejected_claims = total_claims - verified_claims
    accuracy_pct = round((verified_claims / total_claims) * 100.0, 2) if total_claims > 0 else 100.0

    audit = CitationAudit(
        total_claims=total_claims,
        verified_claims=verified_claims,
        rejected_claims=rejected_claims,
        citation_accuracy_pct=accuracy_pct,
    )
    return audited, audit
