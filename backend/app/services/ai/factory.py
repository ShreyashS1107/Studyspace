from app.config import settings
from app.services.ai.base import AIProvider, AIProviderError
from app.services.ai.gemini_provider import GeminiProvider


def get_ai_provider() -> AIProvider:
    """FastAPI dependency returning the configured AI provider implementation."""
    provider_key = settings.ai_provider.strip().lower()
    if provider_key == "gemini":
        return GeminiProvider(
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model,
            timeout_seconds=settings.ai_timeout_seconds,
        )
    raise AIProviderError(
        code="AI_UNSUPPORTED_PROVIDER",
        message=f"Unsupported AI provider '{provider_key}'.",
        status_code=500,
    )
