"""Main Textual application for the Caddyshack TUI Browser.

Orchestrates screens (search, page viewer, agent modal), manages
history navigation, and wires up the Firecrawl/Hermes backends.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import ClassVar

from textual import on
from textual.app import App
from textual.binding import Binding
from textual.screen import Screen


from caddyshack.config import load_config, Config
from caddyshack.firecrawl_client import FirecrawlClient, SearchResult, ScrapeResult
from caddyshack.hermes_client import HermesClient
from caddyshack.actions import open_url
from caddyshack.screens.search_screen import SearchScreen
from caddyshack.screens.page_screen import PageScreen
from caddyshack.screens.send_to_agent import SendToAgentModal
from caddyshack.screens.skill_browser import SkillBrowserModal
from caddyshack.screens.fabric_browser import FabricBrowserModal
from caddyshack.screens.memory_search import MemorySearchModal
from caddyshack.screens.wiki_browser import WikiBrowserModal
from caddyshack.screens.help_screen import HelpModal


class Caddyshack(App):
    """The Caddyshack TUI Browser application."""

    TITLE = "Caddyshack"
    SUB_TITLE = "Gopher your way through the web"

    CSS_PATH = str(
        Path(__file__).parent / "styles" / "app.tcss"
    )

    BINDINGS: ClassVar = [
        Binding("ctrl+q", "quit", "Quit", priority=True),
        Binding("ctrl+s", "send_to_agent", "Send to Agent"),
        Binding("ctrl+o", "open_external", "Open in Browser"),
        Binding("ctrl+b,backspace", "go_back", "Back"),
        Binding("ctrl+f", "go_forward", "Forward"),
        Binding("ctrl+l", "focus_search", "Search Bar"),
        Binding("ctrl+r", "reload_page", "Reload"),
        Binding("f1", "show_help", "Help"),
        Binding("f2", "browse_wiki", "Wiki"),
        Binding("f3", "browse_skills", "Skills"),
        Binding("f4", "search_memory", "Memory"),
    ]

    def __init__(
        self,
        initial_url: str | None = None,
        config: Config | None = None,
        firecrawl: FirecrawlClient | None = None,
        hermes: HermesClient | None = None,
    ):
        super().__init__()
        self._initial_url = initial_url
        self._config = config
        self._navigate_task: asyncio.Task | None = None
        self._firecrawl = firecrawl
        self._hermes = hermes

        # Search result cache — keyed by normalized query string.
        self._search_cache: dict[str, list[SearchResult]] = {}

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def on_mount(self) -> None:
        """Called when the app is mounted. Load config and push
        the search screen."""
        if self._config is None:
            self._config = load_config()
        if self._firecrawl is None:
            self._firecrawl = FirecrawlClient()
        if self._hermes is None:
            self._hermes = HermesClient()

        self.push_screen(SearchScreen())

        # If an initial URL was given, navigate to it after the search
        # screen is mounted.
        if self._initial_url:
            asyncio.create_task(self._navigate_to(self._initial_url))

    # ------------------------------------------------------------------
    # Public API (called by screens)
    # ------------------------------------------------------------------

    @property
    def firecrawl(self) -> FirecrawlClient:
        return self._firecrawl

    @property
    def hermes(self) -> HermesClient:
        return self._hermes

    @property
    def config(self) -> Config:
        return self._config

    @property
    def current_page_markdown(self) -> str:
        """Markdown content of the currently displayed page, or empty."""
        screen = self.screen
        if isinstance(screen, PageScreen):
            return screen.markdown
        return ""

    @property
    def current_page_url(self) -> str:
        """URL of the currently displayed page, or empty."""
        screen = self.screen
        if isinstance(screen, PageScreen):
            return screen.source_url
        return ""

    def navigate_to(self, url: str) -> None:
        """Public entry point for navigation.

        Called by *SearchScreen* when the user selects a result or types
        a URL.  Schedules the async navigation.
        """
        asyncio.create_task(self._navigate_to(url))

    def get_cached_search(self, query: str) -> list[SearchResult] | None:
        """Return cached search results for *query*, or None."""
        return self._search_cache.get(query.strip().lower())

    def cache_search(self, query: str, results: list[SearchResult]) -> None:
        """Store search results in the local cache."""
        self._search_cache[query.strip().lower()] = results

    # ------------------------------------------------------------------
    # Navigation internals
    # ------------------------------------------------------------------

    async def _navigate_to(self, url: str) -> None:
        """Scrape *url* and push a :class:`PageScreen` onto the stack.

        Notifies the current screen synchronously so the spinner
        paints, then spawns the scrape in a background task so the
        spinner keeps animating.
        """
        # Notify whatever screen is active that loading has started
        # (sync — so the spinner paints before we return).
        current = self.screen
        if hasattr(current, "on_loading_started"):
            current.on_loading_started(url)

        # Spawn the scrape in the background so the event loop stays
        # free and the spinner animates.  Cancel any in-flight
        # navigation first.
        if self._navigate_task and not self._navigate_task.done():
            self._navigate_task.cancel()

        self._navigate_task = asyncio.create_task(self._do_navigate(url))

    async def _do_navigate(self, url: str) -> None:
        """Run scrape in thread pool, push PageScreen on completion."""
        try:
            result = await asyncio.to_thread(self._firecrawl.scrape, url)
        except asyncio.CancelledError:
            return

        if result.error:
            current = self.screen
            if hasattr(current, "on_loading_error"):
                current.on_loading_error(result.error)
            return

        self.push_screen(
            PageScreen(markdown=result.markdown, source_url=result.url)
        )

    # ------------------------------------------------------------------
    # Actions (key bindings)
    # ------------------------------------------------------------------

    def action_go_back(self) -> None:
        """Go back — pop the current screen off the stack.

        Uses the screen stack itself as navigation history.  When on
        a PageScreen, pops back to the previous screen (another page
        or the search results).  When on the SearchScreen, does nothing.
        """
        if isinstance(self.screen, SearchScreen):
            return
        self.pop_screen()

    def action_go_forward(self) -> None:
        """Forward navigation — not available with stack-based nav."""
        pass

    def action_send_to_agent(self) -> None:
        """Open the 'Send to Agent' modal.

        Available when a page is being viewed (markdown content exists).
        """
        markdown = self.current_page_markdown
        url = self.current_page_url
        if not markdown:
            return

        self.push_screen(
            SendToAgentModal(
                page_markdown=markdown,
                page_url=url,
                hermes_client=self._hermes,
                default_profile=self._config.default_agent_profile,
            )
        )

    def action_open_external(self) -> None:
        """Open the current page's URL in the system browser."""
        url = self.current_page_url
        if not url:
            return
        if open_url(url):
            self._notify_status(f"Opening: {url[:50]}...", "info")
        else:
            self._notify_status("Failed to open browser", "error")

    def _notify_status(self, text: str, severity: str = "info") -> None:
        """Show a status message on the current screen's status bar."""
        from caddyshack.widgets.status_bar import StatusBar
        try:
            bar = self.screen.query_one("#status-bar", StatusBar)
            bar.set_status(text, severity)
        except Exception:
            pass

    def action_focus_search(self) -> None:
        """Focus the search bar on the search screen."""
        screen = self.screen
        if hasattr(screen, "focus_search_bar"):
            screen.focus_search_bar()

    def action_reload_page(self) -> None:
        """Reload the current page."""
        url = self.current_page_url
        if url:
            asyncio.create_task(self._navigate_to(url))

    def action_browse_wiki(self) -> None:
        """Open the Wiki Browser modal (F2)."""
        self.push_screen(WikiBrowserModal(self._hermes))

    def action_browse_skills(self) -> None:
        """Open the Skill Browser modal (F3)."""
        self.push_screen(SkillBrowserModal(self._hermes))

    def action_browse_fabric(self) -> None:
        """Open the Fabric Browser modal."""
        self.push_screen(FabricBrowserModal(self._hermes))

    def action_search_memory(self) -> None:
        """Open the unified Memory Search modal (F4)."""
        self.push_screen(MemorySearchModal(self._hermes))

    def action_show_help(self) -> None:
        """Show the keyboard shortcuts help modal."""
        self.push_screen(HelpModal())

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        """Gate actions — Backspace only works as Back when not in a text input."""
        if action == "go_back":
            from textual.widgets import Input
            if isinstance(self.focused, Input):
                return False  # Block — let Input handle backspace
        return True
