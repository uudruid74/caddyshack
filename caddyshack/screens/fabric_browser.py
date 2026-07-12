"""Fabric Browser modal — search and view Hermes fabric entries.

A modal dialog with:
- Filter input for searching fabric entries by keyword
- A scrollable list of matching entries with summary + agent
- Detail view that shows the full fabric entry markdown when selected
"""

from __future__ import annotations

import asyncio

from textual import on
from textual.app import ComposeResult
from textual.containers import Vertical, Horizontal
from textual.screen import ModalScreen
from textual.widgets import (
    Button,
    Input,
    Label,
    ListItem,
    ListView,
    Static,
)

from caddyshack.hermes_client import HermesClient
from caddyshack.widgets.status_bar import StatusBar


class FabricEntryItem(ListItem):
    """A single fabric entry in the browser list."""

    def __init__(self, entry: dict[str, str]):
        super().__init__()
        self.filename = entry.get("filename", "")
        self.entry_summary = entry.get("summary", "")
        self.entry_agent = entry.get("agent", "")
        self.entry_type = entry.get("type", "")

    def compose(self) -> ComposeResult:
        label = f"[bold]{self.entry_summary[:100]}[/bold]"
        meta = []
        if self.entry_agent:
            meta.append(self.entry_agent)
        if self.entry_type:
            meta.append(self.entry_type)
        if meta:
            label += f"  [dim]({' · '.join(meta)})[/dim]"
        yield Static(label)


class FabricBrowserModal(ModalScreen[None]):
    """Modal dialog for browsing Hermes fabric entries."""

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
    ]

    def __init__(self, hermes_client: HermesClient):
        super().__init__()
        self._hermes = hermes_client
        self._all_entries: list[dict[str, str]] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="fabric-modal"):
            yield Label(
                "[bold]Fabric Memory[/bold]",
                id="fabric-modal-title",
            )

            yield Input(
                placeholder="Search fabric entries...",
                id="fabric-filter-input",
            )

            yield Label(
                "Type to search...",
                id="fabric-count-label",
            )

            yield ListView(id="fabric-list")

            with Vertical(id="fabric-detail"):
                yield Static("", id="fabric-detail-content")

            with Horizontal(id="fabric-modal-buttons"):
                yield Button("Close", variant="default", id="btn-fabric-close")

        yield StatusBar(id="status-bar")

    # ------------------------------------------------------------------
    # Filter + search
    # ------------------------------------------------------------------

    def _do_search(self, query: str) -> None:
        """Run fabric search (in thread) and update the list."""
        list_view = self.query_one("#fabric-list", ListView)
        count_label = self.query_one("#fabric-count-label", Label)

        q = query.strip()
        if not q:
            list_view.clear()
            count_label.update("Type to search fabric entries...")
            return

        count_label.update("[bold yellow]Searching...[/bold yellow]")

        self._all_entries = self._hermes.search_fabric(q)
        self._apply_filter(q)

    def _apply_filter(self, query: str) -> None:
        """Update the ListView from ``_all_entries``."""
        list_view = self.query_one("#fabric-list", ListView)
        list_view.clear()

        for entry in self._all_entries:
            list_view.append(FabricEntryItem(entry))

        count_label = self.query_one("#fabric-count-label", Label)
        count_label.update(
            f"{len(self._all_entries)} entries matching '{query}'"
        )

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    @on(Input.Changed, "#fabric-filter-input")
    def on_filter_changed(self, event: Input.Changed) -> None:
        """Re-run search as the user types."""
        self._do_search(event.value)

    @on(ListView.Selected, "#fabric-list")
    async def on_entry_selected(
        self, event: ListView.Selected
    ) -> None:
        """Show the full fabric entry for the selected item."""
        if event.item is None:
            return
        item = event.item
        if not isinstance(item, FabricEntryItem):
            return

        detail = self.query_one("#fabric-detail-content", Static)
        detail.update("[bold yellow]Loading...[/bold yellow]")

        content = await asyncio.to_thread(
            self._hermes.get_fabric_entry, item.filename
        )

        detail.update(
            f"[bold green]{item.entry_summary}[/bold green]\n\n{content}"
        )

    @on(Button.Pressed, "#btn-fabric-close")
    def on_close(self) -> None:
        """Dismiss the modal."""
        self.dismiss(None)

    def action_cancel(self) -> None:
        """Escape key handler."""
        self.dismiss(None)
