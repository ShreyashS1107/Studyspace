from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.services.ai.base import AIProviderError, AIResponse


class GeminiProvider:
    """Google Gemini provider backed by the official `google-genai` SDK."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str,
        timeout_seconds: int = 30,
    ) -> None:
        self._api_key = api_key.strip()
        self.model_name = model_name.strip() or "gemini-3.5-flash-lite"
        self._timeout_ms = max(1000, int(timeout_seconds * 1000))

    def is_configured(self) -> bool:
        return bool(self._api_key)

    def generate(self, *, system_prompt: str, prompt: str) -> AIResponse:
        if not self.is_configured():
            raise AIProviderError(
                code="AI_NOT_CONFIGURED",
                message="AI provider is not configured. Set GEMINI_API_KEY in the backend environment.",
                status_code=503,
            )

        try:
            client = genai.Client(
                api_key=self._api_key,
                http_options=types.HttpOptions(timeout=self._timeout_ms),
            )
            response = client.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.3,
                ),
            )
        except genai_errors.APIError as exc:
            status = getattr(exc, "code", None)
            err_text = str(exc).lower()
            if status in {401, 403} or (status == 400 and "api key" in err_text):
                raise AIProviderError(
                    code="AI_AUTH_ERROR",
                    message="AI provider rejected the configured credentials.",
                    status_code=502,
                ) from exc
            if status == 429:
                raise AIProviderError(
                    code="AI_RATE_LIMIT",
                    message="AI provider rate limit exceeded. Please retry shortly.",
                    status_code=429,
                ) from exc
            if status in {408, 504}:
                raise AIProviderError(
                    code="AI_TIMEOUT",
                    message="AI provider request timed out.",
                    status_code=504,
                ) from exc
            raise AIProviderError(
                code="AI_PROVIDER_ERROR",
                message="AI provider returned an error while generating the answer.",
                status_code=502,
            ) from exc
        except TimeoutError as exc:
            raise AIProviderError(
                code="AI_TIMEOUT",
                message="AI provider request timed out.",
                status_code=504,
            ) from exc
        except Exception as exc:
            raise AIProviderError(
                code="AI_PROVIDER_ERROR",
                message="Unable to reach the configured AI provider.",
                status_code=502,
            ) from exc

        text = (getattr(response, "text", None) or "").strip()
        if not text:
            raise AIProviderError(
                code="AI_INVALID_RESPONSE",
                message="AI provider returned an empty response.",
                status_code=502,
            )

        return AIResponse(
            text=text,
            provider=self.provider_name,
            model=self.model_name,
        )
