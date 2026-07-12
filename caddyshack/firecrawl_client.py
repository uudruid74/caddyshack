"""Firecrawl SDK wrapper for search and scrape operations.

Uses the firecrawl-py SDK pointed at a local Firecrawl instance
(default http://localhost:3002) instead of subprocess CLI calls.
"""

from __future__ import annotations

from dataclasses import dataclass

from firecrawl import FirecrawlApp

DEFAULT_API_URL = "http://localhost:3002"


@dataclass
class SearchResult:
    """A single search result from Firecrawl."""

    title: str
    url: str
    description: str = ""


@dataclass
class ScrapeResult:
    """The result of scraping a URL with Firecrawl."""

    url: str
    markdown: str = ""
    error: str | None = None


class FirecrawlClient:
    """Wraps the Firecrawl Python SDK for search and scrape operations."""

    def __init__(self, api_url: str = DEFAULT_API_URL) -> None:
        self._app = FirecrawlApp(api_url=api_url, timeout=10000)

    def search(self, query: str, limit: int = 10) -> list[SearchResult]:
        """Run a web search and return parsed results.

        Args:
            query: The search query string.
            limit: Maximum number of results to return (default 10).

        Returns:
            A list of SearchResult objects, or an empty list on failure.
        """
        try:
            data = self._app.search(query, limit=limit)
            return [
                SearchResult(
                    title=item.title,
                    url=item.url,
                    description=getattr(item, "description", "") or "",
                )
                for item in data.web or []
            ]
        except Exception:
            return []

    def scrape(self, url: str) -> ScrapeResult:
        """Scrape a URL and return its content as markdown.

        Args:
            url: The URL to scrape.

        Returns:
            A ScrapeResult with markdown content on success,
            or with error set on failure.
        """
        try:
            doc = self._app.scrape(
                url,
                formats=["markdown"],
                only_main_content=True,
            )
            error = doc.metadata.error if doc.metadata else None
            if error:
                return ScrapeResult(url=url, error=str(error))
            return ScrapeResult(url=url, markdown=doc.markdown or "")
        except Exception as e:
            return ScrapeResult(url=url, error=str(e))

    def get_credits(self) -> dict | None:
        """Check remaining Firecrawl credits.

        Local instances have no credit limit; returns ``None``
        to signal unlimited usage.
        """
        return None
