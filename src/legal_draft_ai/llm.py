from __future__ import annotations

import logging
from dataclasses import dataclass

from .config import settings

logger = logging.getLogger(__name__)


@dataclass
class LLMResponse:
    text: str
    provider: str
    error: str | None = None


class LLMClient:
    def __init__(self):
        self.api_key = settings.groq_api_key
        self.model = settings.groq_model

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> LLMResponse:
        if not self.available:
            return LLMResponse("", provider="local_fallback", error="GROQ_API_KEY not set")

        try:
            from groq import Groq

            client = Groq(api_key=self.api_key)
            completion = client.chat.completions.create(
                model=self.model,
                temperature=temperature,
                max_tokens=2500,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            content = completion.choices[0].message.content or ""
            return LLMResponse(content.strip(), provider="groq")
        except Exception as exc:
            logger.warning("Groq generation failed; falling back locally: %s", exc)
            return LLMResponse("", provider="local_fallback", error=str(exc))
