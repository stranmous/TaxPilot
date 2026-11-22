from __future__ import annotations

from typing import Protocol

from app.copilot.retriever import RetrievedChunk


class CopilotLLMError(RuntimeError):
    """Raised when the configured Gemini Interactions API call fails."""


class LLMProtocol(Protocol):
    model_name: str
    generation_mode: str

    def generate(self, *, system_instruction: str, user_prompt: str, chunks: list[RetrievedChunk]) -> str:
        ...


class GeminiInteractionsClient:
    """Calls Gemini via the official google-genai Interactions API with store=False."""

    def __init__(self, api_key: str, model_name: str = "gemini-3.5-flash-lite", timeout_sec: float = 30.0) -> None:
        self.api_key = api_key
        self.model_name = model_name
        self.timeout_sec = timeout_sec
        self.generation_mode = model_name.strip().upper().replace("-", "_").replace(".", "_")

    def generate(self, *, system_instruction: str, user_prompt: str, chunks: list[RetrievedChunk]) -> str:
        try:
            from google import genai

            client = genai.Client(api_key=self.api_key)
            interaction = client.interactions.create(
                model=self.model_name,
                input=user_prompt,
                system_instruction=system_instruction,
                store=False,
                generation_config={
                    "thinking_level": "low",
                    "max_output_tokens": 900,
                },
                timeout=self.timeout_sec,
            )
            text = (interaction.output_text or "").strip()
            if not text:
                raise CopilotLLMError("Gemini Interactions API returned an empty response.")
            return text
        except CopilotLLMError:
            raise
        except Exception as exc:
            raise CopilotLLMError(f"Gemini API request failed: {exc}") from exc


class ExtractiveGroundedSynthesizer:
    """Offline extractive grounded responder used strictly when GEMINI_API_KEY is unset."""

    def __init__(self) -> None:
        self.model_name = "extractive-grounded-local"
        self.generation_mode = "EXTRACTIVE_LOCAL"

    def generate(self, *, system_instruction: str, user_prompt: str, chunks: list[RetrievedChunk]) -> str:
        if not chunks:
            return "No matching provision was found in the loaded FBR Income Tax Ordinance 2001 / Finance Act 2026 corpus."

        lines = ["Based on the retrieved FBR statutory provisions:"]
        for ch in chunks[:3]:
            snippet = ch.excerpt.replace("\n", " ").strip()
            if len(snippet) > 360:
                snippet = snippet[:357].rsplit(" ", 1)[0] + "..."
            lines.append(f"- **{ch.title}** {ch.citation_tag}: {snippet}")

        if "ZERO_LLM_TAX_MATH" in system_instruction:
            lines.append(
                "\nNote: Exact rupee tax calculations are computed exclusively by TaxPilot's deterministic FBR engine (`/api/v1/tax/calculate`), never by the LLM."
            )
        return "\n".join(lines)
