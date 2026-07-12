"""Help modal — displays all keyboard shortcuts.

Press F1 to open, Escape to close.
"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical, Horizontal
from textual.screen import ModalScreen
from textual.widgets import Button, Static

from caddyshack.widgets.status_bar import StatusBar


_HELP_TEXT = """\
|[bold]Keyboard Shortcuts[/bold]

|[bold]Search & Navigation[/bold]
  Enter          — Submit search / open result
  Ctrl+L         — Focus search bar
  Ctrl+B         — Go back
  Backspace      — Go back (when not typing)
  Ctrl+F         — Go forward
  Ctrl+R         — Reload current page

|[bold]Browse Results[/bold]
  j / ↓          — Move down
  k / ↑          — Move up
  Enter          — Open selected result
  o              — Open in external browser

|[bold]Page Viewing[/bold]
  j / ↓          — Scroll down
  k / ↑          — Scroll up
  g              — Jump to top
  G              — Jump to bottom
  Page Up/Down   — Page scroll
  h / l          — Scroll left/right

|[bold]Actions[/bold]
  s              — Send page to Hermes agent
  e              — Edit page in editor
  x              — Export page as markdown
  Ctrl+O         — Open URL in browser
  Ctrl+S         — Send to Agent modal

|[bold]Function Keys[/bold]
  F1             — Help
  |  F2             — Wiki browser
  F3             — Browse skills
  F4             — Search memory (fabric + facts + qdrant)

|[bold]Application[/bold]
  Ctrl+Q         — Quit
  Esc            — Close modal / cancel
"""


class HelpModal(ModalScreen[None]):
    """Modal displaying all keyboard shortcuts."""

    BINDINGS = [
        ("escape", "cancel", "Close"),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="help-modal"):
            yield Static(_HELP_TEXT, id="help-content")
            with Horizontal(id="help-buttons"):
                yield Button("Close", variant="primary", id="btn-help-close")

        yield StatusBar(id="status-bar")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-help-close":
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)
