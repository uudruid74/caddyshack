"""Search screen — the main/home screen of the Caddyshack TUI Browser.

Layout:
    ┌──────────────────────────────────┐
    │  Search Bar (Input + Button)     │
    ├──────────────────────────────────┤
    │                                  │
    │  Results / Content Area          │
    │  (search results list or         │
    │   empty-state message)           │
    │                                  │
    ├──────────────────────────────────┤
    │  Status Bar (credits, hints)     │
    └──────────────────────────────────┘
"""

from __future__ import annotations

import asyncio

from textual import on
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Markdown

from caddyshack.firecrawl_client import SearchResult
from caddyshack.widgets.search_bar import SearchBar
from caddyshack.widgets.results_list import ResultsList
from caddyshack.widgets.status_bar import StatusBar

_DOCS_MARKDOWN = """\
# Caddyshack — User Guide

A terminal web browser powered by [Firecrawl](https://firecrawl.dev).

## Searching

- **Type a query** and press **Enter** to search the web
- **Paste a URL** and press **Enter** to open it directly
- The search bar detects URLs automatically

## Navigation

| Key | Action |
|-----|--------|
| `Tab` | Cycle focus between widgets |
| `j` / `↓` | Move down (results, page scroll) |
| `k` / `↑` | Move up (results, page scroll) |
| `Enter` | Select result / open link |
| `Ctrl+L` | Focus search bar |
| `Ctrl+B` / `Backspace` | Go back |
| `Ctrl+R` | Reload page |

## Actions

| Key | Action |
|-----|--------|
| `e` | Edit current page in nvim |
| `x` | Export current page to file |
| `s` | Send current page to Hermes agent |
| `v` | Browse Hermes skills |
| `o` | Open result in browser |
| `Ctrl+O` | Open current URL in browser |
| `F1` | Keyboard shortcuts help |
| `Ctrl+Q` | Quit |

## Tips

- Search results show title, URL, and description
- Click a result to scrape and view the full page
- Use `j`/`k` to scroll through rendered pages
- Links inside pages are clickable — press `Enter` to follow
"""

# Delay between rendering each result (seconds) for streaming effect.
_STREAM_DELAY = 0.04


class SearchScreen(Screen):
    """The primary search + results screen."""

    def compose(self) -> ComposeResult:
        yield SearchBar(id="search-bar")
        with Vertical(id="content-area"):
            yield Markdown(_DOCS_MARKDOWN, id="empty-state")
            yield ResultsList(id="results-list")
        yield StatusBar(id="status-bar")

    def on_mount(self) -> None:
        """Focus the search bar when the screen opens."""
        self._search_task: asyncio.Task | None = None
        self.query_one("#search-bar", SearchBar).focus()

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------

    def focus_search_bar(self) -> None:
        """Focus the search bar (called from app keybinding)."""
        self.query_one("#search-bar", SearchBar).focus()

    def on_loading_started(self, url: str = "") -> None:
        """Show a loading indicator while a page is being fetched."""
        bar = self.query_one("#status-bar", StatusBar)
        if url:
            # Truncate URL for status bar
            short = url[:60] + "..." if len(url) > 60 else url
            bar.start_spinner(f"Fetching: {short}")
        else:
            bar.start_spinner("Fetching page...")

    def on_loading_error(self, error: str) -> None:
        """Show an error in the status bar."""
        bar = self.query_one("#status-bar", StatusBar)
        bar.stop_spinner(f"Error: {error}", "error")

    # ------------------------------------------------------------------
    # Search handling
    # ------------------------------------------------------------------

    @on(SearchBar.Submitted)
    def on_search_submitted(
        self, event: SearchBar.Submitted
    ) -> None:
        """Handle a search query or URL submission.

        UI updates happen synchronously so the status bar repaints
        immediately.  The actual search is deferred via
        ``call_after_refresh`` so Textual paints the spinner first.
        """
        query = event.query.strip()

        if not query:
            return

        # Determine if this is a URL or a search query
        if _looks_like_url(query):
            self.app.navigate_to(query)
            return

        # Check cache first
        cache_key = query.lower()
        cached = self.app.get_cached_search(cache_key)
        if cached is not None:
            self._display_cached(query, cached)
            return

        # Prepare UI for search — all synchronous so Textual
        # repaints the spinner before we block on the network.
        self.query_one("#empty-state", Markdown).display = False
        results_list = self.query_one("#results-list", ResultsList)
        results_list.display = True
        results_list.show_loading()

        status_bar = self.query_one("#status-bar", StatusBar)
        status_bar.start_spinner(f"Searching: {query}")

        # Defer the actual search until AFTER the next display
        # refresh so the user sees the spinner.
        self.call_after_refresh(self._execute_search, query, cache_key)

    def _execute_search(
        self, query: str, cache_key: str
    ) -> None:
        """Spawn a background search task, return immediately.

        The spinner keeps animating because the event loop is free
        while the search runs in a thread pool.  Results are posted
        back to the UI when the task completes.

        Cancels any in-flight search so only the latest request is
        processed.
        """
        # Cancel any previous search still in flight.
        if self._search_task and not self._search_task.done():
            self._search_task.cancel()

        self._search_task = asyncio.create_task(
            self._run_search(query, cache_key)
        )

    async def _run_search(
        self, query: str, cache_key: str
    ) -> None:
        """Run Firecrawl search in a thread pool, update UI on completion.

        Runs entirely on the event loop — ``to_thread`` offloads
        the blocking HTTP call while the spinner animates.
        """
        results_list = self.query_one("#results-list", ResultsList)
        status_bar = self.query_one("#status-bar", StatusBar)

        client = self.app.firecrawl
        try:
            results = await asyncio.wait_for(
                asyncio.to_thread(
                    client.search, query, self.app.config.search_limit
                ),
                timeout=30.0,
            )
        except asyncio.CancelledError:
            # Superseded by a newer search — don't touch the UI.
            return
        except asyncio.TimeoutError:
            status_bar.set_status(
                f"Search timed out for '{query}'", "error"
            )
            results_list.set_empty()
            return

        # Ensure the spinner was visible for at least 300ms so the
        # user sees feedback even on instant failures.
        await asyncio.sleep(0.3)

        if results:
            self.app.cache_search(cache_key, results)
            await self._stream_results(query, results)
        else:
            results_list.set_empty()
            status_bar.set_status(
                f"No results for '{query}'", "warning"
            )

    async def _stream_results(
        self, query: str, results: list[SearchResult]
    ) -> None:
        """Render results one at a time for visual feedback."""
        results_list = self.query_one("#results-list", ResultsList)
        status_bar = self.query_one("#status-bar", StatusBar)

        results_list.begin_streaming()
        status_bar.stop_spinner(
            f"Found {len(results)} results for '{query}' — rendering...", "success"
        )

        for i, result in enumerate(results):
            results_list.add_result(result)
            if i < len(results) - 1:
                await asyncio.sleep(_STREAM_DELAY)

        status_bar.set_status(
            f"{len(results)} results for '{query}'", "success"
        )
        results_list.focus()

    def _display_cached(self, query: str, results: list[SearchResult]) -> None:
        """Display cached results instantly (no streaming)."""
        self.query_one("#empty-state", Markdown).display = False
        results_list = self.query_one("#results-list", ResultsList)
        results_list.display = True
        results_list.set_results(results)

        status_bar = self.query_one("#status-bar", StatusBar)
        status_bar.set_status(
            f"{len(results)} results for '{query}' (cached)", "info"
        )
        results_list.focus()

    # ------------------------------------------------------------------
    # Result selection
    # ------------------------------------------------------------------

    @on(ResultsList.Selected)
    def on_result_selected(self, event: ResultsList.Selected) -> None:
        """Open the selected search result."""
        self.app.navigate_to(event.result.url)

    @on(ResultsList.OpenExternal)
    def on_result_open_external(
        self, event: ResultsList.OpenExternal
    ) -> None:
        """Open result in external browser."""
        from caddyshack.actions import open_url

        if open_url(event.result.url):
            self.query_one("#status-bar", StatusBar).set_status(
                f"Opening: {event.result.url[:50]}...", "info"
            )
        else:
            self.query_one("#status-bar", StatusBar).set_status(
                "Failed to open browser", "error"
            )


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

_URL_PATTERNS = (
    "http://",
    "https://",
    "www.",
    ".com",
    ".org",
    ".net",
    ".io",
    ".dev",
    ".app",
    ".gov",
    ".edu",
)


def _looks_like_url(text: str) -> bool:
    """Guess whether *text* is a URL rather than a search query."""
    lower = text.lower()
    return any(pattern in lower for pattern in _URL_PATTERNS)
