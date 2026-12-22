from dataclasses import dataclass
from typing import Protocol


class AIProviderError(RuntimeError):
    """Safe, provider-agnostic error raised during AI generation."""

    def __init__(self, code: str, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class AIResponse:
    text: str
    provider: str
    model: str


class AIProvider(Protocol):
    """Interface allowing StudySpace to swap AI providers without changing routes."""

    provider_name: str
    model_name: str

    def is_configured(self) -> bool: ...

    def generate(self, *, system_prompt: str, prompt: str) -> AIResponse: ...
