"""Pick an LLM from environment variables. Model names are config, never hard-coded.

LLM_PROVIDER = fake | anthropic | openai_compat   (default: fake, which costs nothing)
LLM_MODEL_RCA / LLM_MODEL_FAST   model names for strong / cheap work
ANTHROPIC_API_KEY                for provider=anthropic
LLM_BASE_URL / LLM_API_KEY       for provider=openai_compat (e.g. http://localhost:11434/v1)
"""

import os

from .base import LLMClient, LLMError


def get_llm(role: str = "rca") -> LLMClient:
    provider = os.getenv("LLM_PROVIDER", "fake").lower()
    model = os.getenv("LLM_MODEL_RCA" if role == "rca" else "LLM_MODEL_FAST", "")

    if provider == "fake":
        from .fake import FakeLLM

        return FakeLLM()

    if not model:
        raise LLMError(
            f"Set LLM_MODEL_{'RCA' if role == 'rca' else 'FAST'} for provider={provider}"
        )

    if provider == "anthropic":
        key = os.getenv("ANTHROPIC_API_KEY")
        if not key:
            raise LLMError("ANTHROPIC_API_KEY is not set")
        from .anthropic_client import AnthropicLLM

        return AnthropicLLM(model=model, api_key=key)

    if provider == "openai_compat":
        base_url = os.getenv("LLM_BASE_URL")
        if not base_url:
            raise LLMError("LLM_BASE_URL is not set")
        from .openai_compat import OpenAICompatLLM

        return OpenAICompatLLM(model=model, base_url=base_url, api_key=os.getenv("LLM_API_KEY", ""))

    raise LLMError(f"Unknown LLM_PROVIDER: {provider}")
