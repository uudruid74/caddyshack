"""Page viewer widget — renders markdown content with link navigation.

Wraps Textual's Markdown widget to render fetched web page content
and emits messages when the user clicks/navigates links.
"""

from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.message import Message
from textual.widgets import Markdown


class PageViewer(VerticalScroll, can_focus=True):
    """A scrollable markdown viewer for web page content.

    Messages
    --------
    LinkSelected(url: str)
        Posted when the user clicks a link in the rendered markdown.
    """

    class LinkSelected(Message):
        """A link was clicked/selected in the page viewer."""

        def __init__(self, url: str):
            super().__init__()
            self.url = url

    BINDINGS = [
        ("j,down", "scroll_down", "Scroll Down"),
        ("k,up", "scroll_up", "Scroll Up"),
        ("g", "scroll_home", "Top"),
        ("G", "scroll_end", "Bottom"),
        ("pageup", "page_up", "Page Up"),
        ("pagedown", "page_down", "Page Down"),
        ("h", "scroll_left", "Scroll Left"),
        ("l", "scroll_right", "Scroll Right"),
    ]

    def __init__(self, markdown: str, id: str | None = None):
        super().__init__(id=id)
        self._markdown = markdown

    def compose(self) -> ComposeResult:
        yield Markdown(self._markdown, id="md-viewer")

    # ------------------------------------------------------------------
    # Link handling
    # ------------------------------------------------------------------

    @on(Markdown.LinkClicked, "#md-viewer")
    def on_markdown_link_clicked(
        self, event: Markdown.LinkClicked
    ) -> None:
        """Handle a link click in the markdown viewer."""
        href = event.href
        if href:
            self.post_message(self.LinkSelected(href))

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def update_markdown(self, markdown: str) -> None:
        """Replace the displayed markdown content."""
        self._markdown = markdown
        md = self.query_one("#md-viewer", Markdown)
        md.update(markdown)
