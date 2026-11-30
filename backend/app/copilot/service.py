from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.copilot.citation_verifier import verify_citations
from app.copilot.llm_client import (
    ExtractiveGroundedSynthesizer,
    GeminiInteractionsClient,
    LLMProtocol,
)
from app.copilot.pii_redactor import assert_no_raw_pii, redact_pii
from app.copilot.retriever import RetrievedChunk, retrieve_chunks
from app.copilot.scope_guard import check_query_scope, requires_deterministic_math_disclaimer
from app.core.config import get_settings
from app.db.models import CopilotMessage, CopilotSession, TaxProfile, User
from app.security.audit_chain import append_audit_event
from app.security.crypto import get_crypto_service


class CopilotAskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    tax_year: int = 2027
    session_id: str | None = None
    top_k: int = Field(default=5, ge=1, le=8)


class CitationOut(BaseModel):
    chunk_id: str
    citation_tag: str
    section_number: str
    title: str
    source_doc: str
    excerpt: str
    score: float


class CopilotAskResponse(BaseModel):
    session_id: str
    tax_year: int
    refused: bool
    refusal_category: str | None = None
    redacted_question: str
    answer: str
    citations: list[CitationOut] = Field(default_factory=list)
    stripped_citations: list[str] = Field(default_factory=list)
    pii_redactions_count: int
    pii_redacted_types: list[str] = Field(default_factory=list)
    generation_mode: str
    model_name: str
    disclaimer: str


_BASE_SYSTEM_INSTRUCTION = (
    "You are TaxPilot Legal Copilot, a grounded Pakistan Federal Board of Revenue (FBR) tax assistant "
    "for individuals, freelancers/IT exporters, creators, and sole proprietors. "
    "CRITICAL RULES: "
    "(1) Answer ONLY using facts from the provided FBR statutory context excerpts. "
    "(2) Attach exact bracketed statutory citation tags copied verbatim from the provided excerpts, e.g. [§154A] or [First Sched. Pt I Div I(2)]. "
    "(3) ZERO_LLM_TAX_MATH: Always state the exact published statutory tax rates, percentages, thresholds, and slab figures explicitly present in the provided FBR excerpts (e.g., 0.25%, 1%, 5%, 10%, slab brackets), and explain how rules interact. Only decline computing custom rupee tax totals or net payable/refundable math for a taxpayer's specific income numbers—direct custom calculations to TaxPilot's deterministic FBR calculator. "
    "(4) If context does not answer the question, state that clearly rather than guessing."
)


def _gather_known_user_pii(db: Session, user: User, tax_year: int) -> tuple[list[str], str]:
    crypto = get_crypto_service()
    known: list[str] = [user.email]
    try:
        full_name = crypto.decrypt_str(user.full_name_enc, aad=f"user:{user.id}:full_name")
        known.append(full_name)
    except Exception:
        pass
    if user.cnic_enc:
        try:
            known.append(crypto.decrypt_str(user.cnic_enc, aad=f"user:{user.id}:cnic"))
        except Exception:
            pass
    if user.ntn_enc:
        try:
            known.append(crypto.decrypt_str(user.ntn_enc, aad=f"user:{user.id}:ntn"))
        except Exception:
            pass

    all_profiles = (
        db.execute(select(TaxProfile).where(TaxProfile.user_id == user.id))
        .scalars()
        .all()
    )
    prof: TaxProfile | None = None
    for p in all_profiles:
        if p.tax_year == tax_year:
            prof = p
        if p.pseb_number_enc:
            try:
                known.append(
                    crypto.decrypt_str(p.pseb_number_enc, aad=f"profile:{user.id}:{p.tax_year}:pseb_number")
                )
            except Exception:
                pass

    if prof:
        ctx_line = (
            f"Tax Year: TY{tax_year}, Segment: {prof.taxpayer_segment}, "
            f"ATL Filer: {prof.is_atl_filer}, PSEB Registered: {prof.is_pseb_registered}, "
            f"Resident: {prof.is_resident}"
        )
    else:
        ctx_line = f"Tax Year: TY{tax_year}"
    return [k for k in known if k], ctx_line


def _resolve_llm_client(override: LLMProtocol | None) -> LLMProtocol:
    if override is not None:
        return override
    settings = get_settings()
    if settings.gemini_api_key.strip():
        return GeminiInteractionsClient(api_key=settings.gemini_api_key.strip(), model_name=settings.gemini_model)
    return ExtractiveGroundedSynthesizer()


def _build_outbound_prompt(
    redacted_question: str,
    profile_summary: str,
    history_rows: list[CopilotMessage],
    chunks: list[RetrievedChunk],
) -> str:
    ctx_blocks = []
    for i, ch in enumerate(chunks, start=1):
        ctx_blocks.append(f"[{i}] {ch.citation_tag} {ch.title} ({ch.source_doc})\n{ch.excerpt}")

    hist_lines = []
    for msg in history_rows[-4:]:
        hist_lines.append(f"{msg.role}: {msg.content}")

    parts = [
        f"Non-PII Taxpayer Context: {profile_summary}",
    ]
    if hist_lines:
        parts.append("Recent Redacted Conversation:\n" + "\n".join(hist_lines))
    parts.append("Retrieved FBR Statutory Excerpts:\n" + "\n\n".join(ctx_blocks))
    parts.append(f"Taxpayer Question:\n{redacted_question}")
    return "\n\n".join(parts)


def ask_copilot(
    db: Session,
    *,
    user: User,
    req: CopilotAskRequest,
    llm_override: LLMProtocol | None = None,
) -> CopilotAskResponse:
    known_pii, profile_summary = _gather_known_user_pii(db, user, req.tax_year)

    # Mandatory PII Redaction Gate BEFORE creating session title, storing chat message, or checking scope
    red_q = redact_pii(req.question, known_pii=known_pii)
    safe_question = red_q.redacted_text

    # Load or create tenant-scoped session
    session: CopilotSession | None = None
    if req.session_id:
        session = db.execute(
            select(CopilotSession).where(
                CopilotSession.id == req.session_id,
                CopilotSession.user_id == user.id,
            )
        ).scalar_one_or_none()
        if session is None:
            raise KeyError("Copilot session not found.")
    else:
        session = CopilotSession(
            id=str(uuid.uuid4()),
            user_id=user.id,
            tax_year=req.tax_year,
            title=safe_question.strip()[:80],
        )
        db.add(session)
        db.flush()

    prior_msgs = (
        db.execute(
            select(CopilotMessage)
            .where(CopilotMessage.session_id == session.id)
            .order_by(CopilotMessage.created_at.asc())
        )
        .scalars()
        .all()
    )

    # Save redacted USER turn
    db.add(
        CopilotMessage(
            session_id=session.id,
            role="USER",
            content=safe_question,
            citations_json=None,
            pii_redactions_count=red_q.redactions_count,
        )
    )

    scope = check_query_scope(safe_question)
    if not scope.allowed:
        refusal_ans = scope.refusal_message or "Query is outside TaxPilot v1 statutory scope."
        db.add(
            CopilotMessage(
                session_id=session.id,
                role="ASSISTANT",
                content=refusal_ans,
                citations_json=[],
                pii_redactions_count=red_q.redactions_count,
            )
        )
        db.commit()
        append_audit_event(
            db,
            user_id=user.id,
            action="COPILOT_ASKED",
            resource_type="copilot_session",
            resource_id=session.id,
            payload={
                "tax_year": req.tax_year,
                "refused": True,
                "refusal_category": scope.refusal_category,
                "pii_redactions_count": red_q.redactions_count,
                "generation_mode": "SCOPE_GUARD",
            },
        )
        return CopilotAskResponse(
            session_id=session.id,
            tax_year=req.tax_year,
            refused=True,
            refusal_category=scope.refusal_category,
            redacted_question=safe_question,
            answer=refusal_ans,
            citations=[],
            stripped_citations=[],
            pii_redactions_count=red_q.redactions_count,
            pii_redacted_types=red_q.redacted_types,
            generation_mode="SCOPE_GUARD",
            model_name="deterministic-scope-guard",
            disclaimer="Out-of-scope or policy-blocked query refused locally without calling any external LLM.",
        )

    chunks = retrieve_chunks(safe_question, top_k=req.top_k, mode="hybrid")
    raw_prompt = _build_outbound_prompt(safe_question, profile_summary, prior_msgs, chunks)
    # Second redaction sweep over full assembled prompt + fail-closed assertion
    red_prompt = redact_pii(raw_prompt, known_pii=known_pii)
    total_redactions = red_q.redactions_count + red_prompt.redactions_count
    all_redacted_types = list(dict.fromkeys([*red_q.redacted_types, *red_prompt.redacted_types]))
    assert_no_raw_pii(red_prompt.redacted_text, known_pii=known_pii)

    sys_inst = _BASE_SYSTEM_INSTRUCTION
    if requires_deterministic_math_disclaimer(safe_question):
        sys_inst += " IMPORTANT: The user asked for a tax calculation; explain the legal rules cleanly and tell them to run TaxPilot's deterministic calculator for exact PKR figures."

    client = _resolve_llm_client(llm_override)
    raw_answer = client.generate(
        system_instruction=sys_inst,
        user_prompt=red_prompt.redacted_text,
        chunks=chunks,
    )

    ver = verify_citations(raw_answer, chunks)
    cite_map = {ch.citation_tag: ch for ch in chunks}
    citations_out = [
        CitationOut(
            chunk_id=cite_map[tag].chunk_id,
            citation_tag=cite_map[tag].citation_tag,
            section_number=cite_map[tag].section_number,
            title=cite_map[tag].title,
            source_doc=cite_map[tag].source_doc,
            excerpt=cite_map[tag].excerpt[:400],
            score=cite_map[tag].score,
        )
        for tag in ver.verified_citations
        if tag in cite_map
    ]

    db.add(
        CopilotMessage(
            session_id=session.id,
            role="ASSISTANT",
            content=ver.verified_answer,
            citations_json=[c.model_dump(mode="json") for c in citations_out],
            pii_redactions_count=total_redactions,
        )
    )
    db.commit()

    append_audit_event(
        db,
        user_id=user.id,
        action="COPILOT_ASKED",
        resource_type="copilot_session",
        resource_id=session.id,
        payload={
            "tax_year": req.tax_year,
            "refused": False,
            "pii_redactions_count": total_redactions,
            "verified_citations_count": len(citations_out),
            "stripped_citations_count": len(ver.stripped_citations),
            "generation_mode": client.generation_mode,
        },
    )

    return CopilotAskResponse(
        session_id=session.id,
        tax_year=req.tax_year,
        refused=False,
        refusal_category=None,
        redacted_question=safe_question,
        answer=ver.verified_answer,
        citations=citations_out,
        stripped_citations=ver.stripped_citations,
        pii_redactions_count=total_redactions,
        pii_redacted_types=all_redacted_types,
        generation_mode=client.generation_mode,
        model_name=client.model_name,
        disclaimer=(
            "Educational tax-law guidance grounded in Income Tax Ordinance 2001 & Finance Act 2026. "
            "All external prompts pass through mandatory PII redaction; rupee math uses TaxPilot's deterministic engine."
        ),
    )
