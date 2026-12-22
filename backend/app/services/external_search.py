from dataclasses import dataclass
from typing import Any, Protocol

import httpx


@dataclass(frozen=True)
class ExternalSearchResult:
    title: str
    url: str
    publisher: str
    publication_date: str | None
    excerpt: str
    verification_status: str = "discovered_not_reviewed"


class ExternalSearchError(RuntimeError):
    """Raised when an external search provider fails or times out."""


class ExternalSearchProvider(Protocol):
    provider_name: str

    def is_configured(self) -> bool: ...

    def status_message(self) -> str: ...

    def search(self, query: str, *, limit: int = 5) -> list[ExternalSearchResult]: ...


def _reconstruct_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    """Rebuild a plain-text excerpt from OpenAlex's abstract_inverted_index."""
    if not inverted_index or not isinstance(inverted_index, dict):
        return ""
    pos_map: dict[int, str] = {}
    for word, positions in inverted_index.items():
        if not isinstance(positions, list):
            continue
        for pos in positions:
            if isinstance(pos, int):
                pos_map[pos] = word
    if not pos_map:
        return ""
    ordered = [pos_map[i] for i in sorted(pos_map.keys())][:80]
    text = " ".join(ordered)
    return text + ("…" if len(pos_map) > 80 else "")


def _is_safe_http_url(url: str | None) -> bool:
    if not url:
        return False
    lowered = url.strip().lower()
    return lowered.startswith("https://") or lowered.startswith("http://")


class OpenAlexExternalSearchProvider:
    """Free, no-API-key scholarly source discovery backed by OpenAlex.

    Discovered sources are always marked `discovered_not_reviewed` — never
    automatically verified — and never fabricate metadata.
    """

    provider_name = "openalex"
    _endpoint = "https://api.openalex.org/works"

    def __init__(self, *, timeout_seconds: float = 8.0) -> None:
        self._timeout = timeout_seconds

    def is_configured(self) -> bool:
        return True

    def status_message(self) -> str:
        return (
            "OpenAlex scholarly search is active (free, no API key). "
            "Discovered papers are labeled 'discovered_not_reviewed' until reviewed."
        )

    def search(self, query: str, *, limit: int = 5) -> list[ExternalSearchResult]:
        cleaned = query.strip()
        if not cleaned:
            return []
        per_page = max(1, min(limit, 10))
        try:
            response = httpx.get(
                self._endpoint,
                params={"search": cleaned, "per-page": per_page},
                headers={"User-Agent": "StudySpaceAcademicPlatform/1.0 (mailto:local@studyspace.invalid)"},
                timeout=self._timeout,
            )
            if response.status_code == 429:
                raise ExternalSearchError(
                    "OpenAlex rate limit reached. Please retry shortly."
                )
            response.raise_for_status()
            payload: dict[str, Any] = response.json()
        except ExternalSearchError:
            raise
        except httpx.TimeoutException as exc:
            raise ExternalSearchError("External scholarly search timed out.") from exc
        except httpx.HTTPError as exc:
            raise ExternalSearchError(
                "Unable to reach OpenAlex scholarly search right now."
            ) from exc
        except Exception as exc:
            raise ExternalSearchError(
                "External search returned an unexpected response."
            ) from exc

        works = payload.get("results") or []
        results: list[ExternalSearchResult] = []
        for w in works:
            if not isinstance(w, dict):
                continue
            title = str(w.get("title") or "").strip()
            if not title:
                continue
            primary_loc = w.get("primary_location") or {}
            landing = primary_loc.get("landing_page_url") if isinstance(primary_loc, dict) else None
            doi = w.get("doi")
            url = landing or doi or ""
            if not _is_safe_http_url(url):
                continue
            source_obj = primary_loc.get("source") if isinstance(primary_loc, dict) else None
            publisher = (
                str(source_obj.get("display_name") or "").strip()
                if isinstance(source_obj, dict)
                else ""
            ) or "OpenAlex Scholarly Index"
            pub_date = (
                str(w.get("publication_date"))
                if w.get("publication_date")
                else (str(w.get("publication_year")) if w.get("publication_year") else None)
            )
            excerpt = _reconstruct_abstract(w.get("abstract_inverted_index"))
            results.append(
                ExternalSearchResult(
                    title=title[:300],
                    url=str(url).strip()[:1000],
                    publisher=publisher[:200],
                    publication_date=pub_date[:50] if pub_date else None,
                    excerpt=excerpt or "Abstract not provided by source; review full publication before citing.",
                    verification_status="discovered_not_reviewed",
                )
            )
        return results


class UnconfiguredExternalSearchProvider:
    """Honest fallback when external search is disabled."""

    provider_name = "none"

    def is_configured(self) -> bool:
        return False

    def status_message(self) -> str:
        return (
            "External web search is not configured in this environment. "
            "You can run internal subject research via FTS5 or add external URLs manually."
        )

    def search(self, query: str, *, limit: int = 5) -> list[ExternalSearchResult]:
        return []


def get_external_search_provider() -> ExternalSearchProvider:
    return OpenAlexExternalSearchProvider()
