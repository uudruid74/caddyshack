"""Search bar widget with input field and search button.

Emits a :class:`Submitted` message when the user presses Enter
or clicks the search button.
"""

from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.message import Message
from textual.widgets import Button, Input


class SearchBar(Horizontal):
    """A horizontal bar with an input field and a search button.

    Messages
    --------
    Submitted(query: str)
        Posted when the user presses Enter in the input or clicks Search.
    """

    class Submitted(Message):
        """Fired when the user submits a search query or URL."""

        def __init__(self, query: str):
            super().__init__()
            self.query = query

    def compose(self) -> ComposeResult:
        yield Input(
            placeholder="Search the web or enter a URL...",
            id="search-input",
        )
        yield Button("Search", variant="primary", id="search-button")

    def on_mount(self) -> None:
        """Focus the input on mount."""
        self.query_one("#search-input", Input).focus()

    # ------------------------------------------------------------------
    # Handlers
    # ------------------------------------------------------------------

    @on(Input.Submitted, "#search-input")
    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Post Submitted when Enter is pressed."""
        if event.value.strip():
            self._show_searching(event.value.strip())
            self.post_message(self.Submitted(event.value.strip()))

    @on(Button.Pressed, "#search-button")
    def on_search_clicked(self) -> None:
        """Post Submitted when the Search button is clicked."""
        value = self.query_one("#search-input", Input).value.strip()
        if value:
            self._show_searching(value)
            self.post_message(self.Submitted(value))

    def _show_searching(self, query: str) -> None:
        """Update status bar synchronously for instant feedback."""
        from caddyshack.widgets.status_bar import StatusBar
        bar = self.screen.query_one("#status-bar", StatusBar)
        bar.start_spinner(f"Searching: {query}")

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def focus(self, scroll_visible: bool = True) -> None:
        """Focus the search input."""
        self.query_one("#search-input", Input).focus(scroll_visible)
