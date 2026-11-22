from app.copilot.citation_verifier import VerificationResult, verify_citations
from app.copilot.llm_client import CopilotLLMError, ExtractiveGroundedSynthesizer, GeminiInteractionsClient, LLMProtocol
from app.copilot.pii_redactor import PIILeakPreventedError, RedactionResult, assert_no_raw_pii, redact_pii
from app.copilot.retriever import RetrievedChunk, retrieve_chunks
from app.copilot.scope_guard import ScopeCheckResult, check_query_scope
from app.copilot.service import CopilotAskRequest, CopilotAskResponse, ask_copilot

__all__ = [
    "CopilotAskRequest",
    "CopilotAskResponse",
    "CopilotLLMError",
    "ExtractiveGroundedSynthesizer",
    "GeminiInteractionsClient",
    "LLMProtocol",
    "PIILeakPreventedError",
    "RedactionResult",
    "RetrievedChunk",
    "ScopeCheckResult",
    "VerificationResult",
    "assert_no_raw_pii",
    "ask_copilot",
    "check_query_scope",
    "redact_pii",
    "retrieve_chunks",
    "verify_citations",
]
