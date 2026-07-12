"""Page screen — renders fetched web pages as markdown.

Displays a PageViewer for the page content, a header with the
source URL, and supports link navigation within the rendered markdown.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from textual import on
from textual.app import ComposeResult
from textual.containers import Vertical, Horizontal
from textual.screen import Screen
from textual.widgets import Static

from caddyshack.widgets.page_viewer import PageViewer
from caddyshack.widgets.status_bar import StatusBar


class PageScreen(Screen):
    """Screen that displays a fetched web page as markdown."""

    BINDINGS = [
        ("s", "send_to_agent", "Send to Agent"),
        ("e", "edit_in_editor", "Edit in nvim"),
        ("x", "export_page", "Export Markdown"),
    ]

    def __init__(self, markdown: str, source_url: str):
        super().__init__()
        self._markdown = markdown
        self._source_url = source_url

    @property
    def markdown(self) -> str:
        """The page's markdown content."""
        return self._markdown

    @property
    def source_url(self) -> str:
        """The URL this page was scraped from."""
        return self._source_url

    def compose(self) -> ComposeResult:
        with Horizontal(id="page-header"):
            yield Static(
                self._truncate_url(self._source_url),
                id="page-url",
            )
        yield PageViewer(self._markdown, id="page-viewer")
        yield StatusBar(id="status-bar")

    def on_mount(self) -> None:
        """Focus the page viewer on mount so arrow keys scroll."""
        self.query_one("#page-viewer", PageViewer).focus()

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------

    def on_loading_started(self, url: str = "") -> None:
        """Loading — update status bar."""
        bar = self.query_one("#status-bar", StatusBar)
        if url:
            short = url[:60] + "..." if len(url) > 60 else url
            bar.start_spinner(f"Fetching: {short}")
        else:
            bar.start_spinner("Fetching page...")

    def on_loading_error(self, error: str) -> None:
        """Show error in status bar."""
        bar = self.query_one("#status-bar", StatusBar)
        bar.stop_spinner(f"Error: {error}", "error")

    # ------------------------------------------------------------------
    # Link navigation
    # ------------------------------------------------------------------

    @on(PageViewer.LinkSelected)
    def on_link_selected(self, event: PageViewer.LinkSelected) -> None:
        """Navigate to a link clicked in the page viewer."""
        self.app.navigate_to(event.url)

    # ------------------------------------------------------------------
    # Screen-level actions
    # ------------------------------------------------------------------

    def action_send_to_agent(self) -> None:
        """Send the current page to a Hermes agent (same as Ctrl+S)."""
        self.app.action_send_to_agent()

    def action_export_page(self) -> None:
        """Export the current page markdown to a file."""
        filepath = self._export_to_file()
        if filepath:
            bar = self.query_one("#status-bar", StatusBar)
            bar.set_status(f"Exported to {filepath}", "success")

    def action_edit_in_editor(self) -> None:
        """Export the current page and open it in nvim."""
        from caddyshack.actions import open_in_editor

        filepath = self._export_to_file()
        if filepath:
            open_in_editor(str(filepath))
            bar = self.query_one("#status-bar", StatusBar)
            bar.set_status(f"Opening in editor: {filepath}", "info")

    def _export_to_file(self) -> Path | None:
        """Export the current page markdown to ~/Documents/.

        Returns the file path on success, or None on failure.
        """

        # Derive filename from URL or timestamp
        url = self._source_url
        if url:
            safe_name = (
                url.replace("https://", "")
                .replace("http://", "")
                .replace("/", "_")
                .rstrip("_")
            )
            safe_name = "".join(
                c for c in safe_name if c.isalnum() or c in "._-"
            )[:80]
        else:
            safe_name = "export"

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{safe_name}_{timestamp}.md"
        filepath = Path.home() / "Documents" / filename

        filepath.write_text(self._markdown, encoding="utf-8")

        return filepath

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _truncate_url(url: str, max_len: int = 80) -> str:
        """Truncate a URL for display, keeping the domain visible."""
        if len(url) <= max_len:
            return url
        # Try to keep the domain and truncate the path
        scheme_end = url.find("://")
        if scheme_end == -1:
            return url[: max_len - 3] + "..."
        domain_start = scheme_end + 3
        path_start = url.find("/", domain_start)
        if path_start == -1:
            return url[: max_len - 3] + "..."
        domain = url[:path_start]
        if len(domain) > max_len - 10:
            return domain[: max_len - 3] + "..."
        remaining = max_len - len(domain) - 3
        return domain + url[path_start : path_start + remaining] + "..."
