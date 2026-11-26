"""Multi-provider LLM integration (Google Gemini, OpenAI, Anthropic) with safe fallback.

Uses `httpx` directly so the project has zero fragile vendor SDK dependency conflicts,
supports clean timeouts/error handling, and automatically falls back to deterministic
grounded summarization if no API key is configured or an external API call fails.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from app.core.config import settings
from app.core.exceptions import LLMProviderError


class LLMClient:
    """Thin async/sync multi-provider LLM client for business summarization."""

    def __init__(self) -> None:
        self.timeout = settings.llm_timeout_seconds

    def get_provider_info(self) -> dict[str, str]:
        return settings.active_llm_info

    def summarize_grounded_results(
        self,
        question: str,
        intent: str,
        tool_results: dict[str, Any],
        fallback_answer: str,
        fallback_insights: list[str],
    ) -> tuple[str, list[str], dict[str, Any]]:
        """Optionally refine business narrative with configured LLM; fall back gracefully on error."""
        info = self.get_provider_info()
        if info["mode"] != "live_llm":
            return fallback_answer, fallback_insights, {
                **info,
                "llm_called": False,
                "fallback_used": True,
            }

        system_prompt = (
            "You are PulseBI, an internal AI Business Intelligence Analyst for an e-commerce company. "
            "Write a concise, executive-ready answer and 3 crisp bullet insights strictly grounded in the JSON data provided. "
            "CRITICAL RULE: Never invent, estimate, or round away any number not explicitly present in the JSON data. "
            "Respond strictly as JSON with keys: {\"answer\": string, \"insights\": [string, ...]}."
        )
        user_payload = json.dumps(
            {
                "question": question,
                "intent": intent,
                "verified_tool_data": tool_results,
            },
            default=str,
        )

        try:
            raw_text = self._call_provider(system_prompt, user_payload, info["provider"])
            parsed = self._extract_json(raw_text)
            answer = str(parsed.get("answer") or "").strip()
            insights = [str(i).strip() for i in parsed.get("insights", []) if str(i).strip()]
            if not answer:
                raise LLMProviderError("LLM returned empty answer field.")
            return answer, (insights or fallback_insights), {
                **info,
                "llm_called": True,
                "fallback_used": False,
            }
        except Exception as exc:
            # Section 7 reliability requirement: handle LLM/API failures gracefully without breaking the user
            return fallback_answer, fallback_insights, {
                **info,
                "llm_called": True,
                "fallback_used": True,
                "fallback_reason": str(exc),
            }

    def _call_provider(self, system_prompt: str, user_payload: str, provider_label: str) -> str:
        if "Gemini" in provider_label and settings.gemini_api_key:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{settings.gemini_model}:generateContent?key={settings.gemini_api_key}"
            )
            body = {
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_payload}]}],
                "generationConfig": {
                    "temperature": 0.1,
                    "responseMimeType": "application/json",
                },
            }
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(url, json=body)
                resp.raise_for_status()
                data = resp.json()
                return data["candidates"][0]["content"]["parts"][0]["text"]

        if "OpenAI" in provider_label and settings.openai_api_key:
            url = "https://api.openai.com/v1/chat/completions"
            headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
            body = {
                "model": settings.openai_model,
                "temperature": 0.1,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_payload},
                ],
            }
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                return resp.json()["choices"][0]["message"]["content"]

        if "Anthropic" in provider_label and settings.anthropic_api_key:
            url = "https://api.anthropic.com/v1/messages"
            headers = {
                "x-api-key": settings.anthropic_api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            }
            body = {
                "model": settings.anthropic_model,
                "max_tokens": 800,
                "temperature": 0.1,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_payload}],
            }
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                return resp.json()["content"][0]["text"]

        raise LLMProviderError("No active LLM API key configured.")

    @staticmethod
    def _extract_json(raw_text: str) -> dict[str, Any]:
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            cleaned = "\n".join(line for line in lines if not line.strip().startswith("```"))
        return json.loads(cleaned)


llm_client = LLMClient()
