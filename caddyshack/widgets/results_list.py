"""Results list widget — displays Firecrawl search results.

Renders a scrollable list of search results with titles, URLs, and
descriptions. Supports keyboard navigation (j/k, arrows, Enter, o)
and incremental rendering.
"""

from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.message import Message
from textual.widgets import Static

from caddyshack.firecrawl_client import SearchResult


class ResultItem(Static, can_focus=True):
    """A single search result item."""

    BINDINGS = [
        ("enter", "select", "Open"),
        ("o", "open_browser", "Open in Browser"),
    ]

    DEFAULT_CSS = """
    ResultItem {
        height: auto;
        padding: 1 2;
        border-bottom: solid $surface;
    }
    ResultItem:focus {
        background: $accent 20%;
    }
    """

    def __init__(self, result: SearchResult, index: int):
        super().__init__()
        self.result = result
        self.index = index

    def on_mount(self) -> None:
        title = self.result.title or "(no title)"
        url = self.result.url
        desc = (
            self.result.description[:200] + "..."
            if len(self.result.description) > 200
            else self.result.description
        )
        self.update(
            f"[bold]{self.index + 1}. {title}[/bold]\n"
            f"[dim]{url}[/dim]\n"
            f"{desc}"
        )

    def on_click(self) -> None:
        """Open the result when clicked with the mouse."""
        self._post_to_parent(ResultsList.Selected(self.result))

    def action_select(self) -> None:
        """Enter key — open the result."""
        self._post_to_parent(ResultsList.Selected(self.result))

    def action_open_browser(self) -> None:
        """'o' key — open in external browser."""
        self._post_to_parent(ResultsList.OpenExternal(self.result))

    def _post_to_parent(self, message: Message) -> None:
        """Post a message through the parent ResultsList."""
        parent = self.parent
        while parent is not None:
            if isinstance(parent, ResultsList):
                parent.post_message(message)
                return
            parent = parent.parent


class ResultsList(VerticalScroll, can_focus=True):
    """A scrollable list of :class:`ResultItem` widgets.

    Messages
    --------
    Selected(result: SearchResult)
        Posted when the user presses Enter on a result.
    OpenExternal(result: SearchResult)
        Posted when the user presses 'o' on a result.
    """

    class Selected(Message):
        """A result was selected (Enter)."""

        def __init__(self, result: SearchResult):
            super().__init__()
            self.result = result

    class OpenExternal(Message):
        """User requested to open a result in external browser ('o')."""

        def __init__(self, result: SearchResult):
            super().__init__()
            self.result = result

    BINDINGS = [
        ("j,down", "cursor_down", "Down"),
        ("k,up", "cursor_up", "Up"),
        ("enter", "select_result", "Open"),
        ("o", "open_external", "Open in Browser"),
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.display = False  # Hidden until search returns
        self._results: list[SearchResult] = []
        self._focused_index: int = 0

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def set_results(self, results: list[SearchResult]) -> None:
        """Populate the list with all search results at once."""
        self._results = results
        self._focused_index = 0
        self._rebuild()

    def add_result(self, result: SearchResult) -> None:
        """Append a single result to the list incrementally."""
        self._results.append(result)
        idx = len(self._results) - 1
        item = ResultItem(result, idx)
        self.mount(item)
        if len(self._results) == 1:
            self._focus_index(0)

    def begin_streaming(self) -> None:
        """Clear the list and prepare for incremental results."""
        self._results = []
        self._focused_index = 0
        self.remove_children()

    def set_empty(self) -> None:
        """Show an empty state message."""
        self._results = []
        self._rebuild()
        self.mount(Static("No results found.", id="no-results"))

    def show_loading(self) -> None:
        """Show a loading indicator."""
        self.remove_children()
        self.mount(Static("Searching...", id="loading-indicator"))

    @property
    def result_count(self) -> int:
        """Number of results currently in the list."""
        return len(self._results)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _rebuild(self) -> None:
        """Remove all children and rebuild from self._results."""
        self.remove_children()
        for i, result in enumerate(self._results):
            item = ResultItem(result, i)
            self.mount(item)
        if self._results:
            self._focus_index(0)

    def _focus_index(self, index: int) -> None:
        """Focus the result at the given index."""
        if not self._results:
            return
        index = max(0, min(index, len(self._results) - 1))
        items = list(self.query(ResultItem))
        if 0 <= index < len(items):
            items[index].focus()
            self._focused_index = index

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def action_cursor_down(self) -> None:
        if self._results:
            self._focus_index(self._focused_index + 1)

    def action_cursor_up(self) -> None:
        if self._results:
            self._focus_index(self._focused_index - 1)

    def action_select_result(self) -> None:
        if 0 <= self._focused_index < len(self._results):
            self.post_message(self.Selected(self._results[self._focused_index]))

    def action_open_external(self) -> None:
        if 0 <= self._focused_index < len(self._results):
            self.post_message(
                self.OpenExternal(self._results[self._focused_index])
            )
