"""Memory Search modal — unified search across Fabric, Facts, and Qdrant.

A modal dialog with:
- Query input
- Three parallel searches (fabric, facts, qdrant)
- Results streamed into sections separated by Rule widgets
- Detail view when an entry is selected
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
    Rule,
    Static,
)

from caddyshack.hermes_client import HermesClient
from caddyshack.widgets.status_bar import StatusBar


class MemoryResultItem(ListItem):
    """A single search result from any backend."""

    def __init__(
        self,
        backend: str,
        entry: dict[str, str],
    ):
        super().__init__()
        self.backend = backend
        self.entry = entry

    def compose(self) -> ComposeResult:
        if self.backend == "facts":
            label = (
                f"[bold]{self.entry.get('snippet', self.entry.get('content', '')[:100])}[/bold]"
            )
            meta = f"[dim]trust: {self.entry.get('trust', '?')} · {self.entry.get('category', '')}[/dim]"
        elif self.backend == "fabric":
            label = f"[bold]{self.entry.get('summary', '')[:100]}[/bold]"
            agent = self.entry.get("agent", "")
            etype = self.entry.get("type", "")
            meta_parts = []
            if agent:
                meta_parts.append(agent)
            if etype:
                meta_parts.append(etype)
            meta = f"[dim]{' · '.join(meta_parts)}[/dim]" if meta_parts else ""
        elif self.backend == "qdrant":
            title = self.entry.get("title", "") or self.entry.get("payload", "")[:80]
            label = f"[bold]{title}[/bold]"
            source = self.entry.get("source", "")
            meta = f"[dim]{source}[/dim]" if source else ""
        else:
            label = str(self.entry)[:100]
            meta = ""

        yield Static(f"{label}  {meta}")


class MemorySearchModal(ModalScreen[None]):
    """Modal dialog for searching Fabric, Facts, and Qdrant."""

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
    ]

    def __init__(self, hermes_client: HermesClient):
        super().__init__()
        self._hermes = hermes_client
        self._results: dict[str, list[dict[str, str]]] = {
            "fabric": [],
            "facts": [],
            "qdrant": [],
        }
        self._search_done: set[str] = set()

    def compose(self) -> ComposeResult:
        with Vertical(id="memory-modal"):
            yield Label(
                "[bold]Memory Search[/bold]",
                id="memory-modal-title",
            )

            with Horizontal(id="memory-search-row"):
                yield Input(
                    placeholder="Search fabric, facts, and memory...",
                    id="memory-filter-input",
                )
                yield Button("Search", variant="primary", id="btn-memory-search")

            yield Label(
                "Type a query and press Enter to search all stores",
                id="memory-count-label",
            )

            # Results area — sections added dynamically.
            with Vertical(id="memory-results-area"):
                yield Static("", id="memory-results-content")

            with Vertical(id="memory-detail"):
                yield Static("", id="memory-detail-content")

            with Horizontal(id="memory-modal-buttons"):
                yield Button("Close", variant="default", id="btn-memory-close")

        yield StatusBar(id="status-bar")

    # ------------------------------------------------------------------
    # Search dispatch
    # ------------------------------------------------------------------

    def _do_search(self, query: str) -> None:
        """Run all three searches via thread pool, update UI as each completes."""
        q = query.strip()
        if not q:
            return

        self._search_done.clear()
        self._results = {"fabric": [], "facts": [], "qdrant": []}

        count_label = self.query_one("#memory-count-label", Label)
        count_label.update("[bold yellow]Searching fabric, facts, and memory...[/bold yellow]")

        status = self.query_one("#status-bar", StatusBar)
        status.start_spinner(f"Searching: {q}")

        # Submit all three to thread pool — they run in parallel.
        pool = self._hermes._SEARCH_POOL  # type: ignore[attr-defined]
        self._futures = {
            "fabric": pool.submit(self._hermes.search_fabric, q),
            "facts": pool.submit(self._hermes.search_facts, q),
            "qdrant": pool.submit(self._hermes.search_qdrant, q),
        }

        # Poll in background and update UI as results arrive.
        asyncio.create_task(self._poll_results(q))

    async def _poll_results(self, query: str) -> None:
        """Wait for all futures, render each section as it completes."""
        from concurrent.futures import Future

        remaining = dict(self._futures)
        results_area = self.query_one("#memory-results-content", Static)
        count_label = self.query_one("#memory-count-label", Label)
        status = self.query_one("#status-bar", StatusBar)

        backend_labels = {
            "fabric": "Fabric Memory",
            "facts": "Facts",
            "qdrant": "Qdrant / Wiki",
        }

        while remaining:
            # Check which futures have completed.
            done = [k for k, f in remaining.items() if f.done()]
            if not done:
                await asyncio.sleep(0.2)
                continue

            for key in done:
                del remaining[key]
                try:
                    self._results[key] = remaining.get(key, Future()).result() or []
                except Exception:
                    self._results[key] = []

            self._rerender_sections(results_area, backend_labels)

        # All done.
        total = sum(len(v) for v in self._results.values())
        status.stop_spinner(
            f"Found {total} results across fabric, facts, and memory", "success"
        )
        count_label.update(
            f"[bold]{total} results[/bold] — fabric: {len(self._results['fabric'])}, "
            f"facts: {len(self._results['facts'])}, "
            f"qdrant: {len(self._results['qdrant'])}"
        )

    def _rerender_sections(
        self,
        widget: Static,
        labels: dict[str, str],
    ) -> None:
        """Build the full results text with section headers and Rule lines."""
        import io

        buf = io.StringIO()

        for key in ("fabric", "facts", "qdrant"):
            entries = self._results.get(key, [])
            if not entries:
                continue

            buf.write(f"\n## {labels[key]} ({len(entries)})\n\n")

            for i, entry in enumerate(entries):
                if key == "facts":
                    text = entry.get("snippet", entry.get("content", ""))
                    text = text.replace("<b>", "**").replace("</b>", "**")
                    cat = entry.get("category", "")
                    trust = entry.get("trust", "")
                    buf.write(f"  • {text}\n")
                    buf.write(f"    [dim]category: {cat} · trust: {trust}[/dim]\n")
                elif key == "fabric":
                    summary = entry.get("summary", "")[:150]
                    agent = entry.get("agent", "")
                    etype = entry.get("type", "")
                    buf.write(f"  • [{agent}] {summary}\n")
                    if etype:
                        buf.write(f"    [dim]type: {etype}[/dim]\n")
                elif key == "qdrant":
                    title = entry.get("title", "") or entry.get("source", "")
                    buf.write(f"  • {title}\n")
                buf.write("\n")

            buf.write("─" * 60 + "\n")

        widget.update(buf.getvalue() or "[dim]No results found.[/dim]")

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    @on(Input.Submitted, "#memory-filter-input")
    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Search on Enter."""
        self._do_search(event.value)

    @on(Button.Pressed, "#btn-memory-search")
    def on_search_clicked(self) -> None:
        """Search on button click."""
        query = self.query_one("#memory-filter-input", Input).value
        self._do_search(query)

    @on(Button.Pressed, "#btn-memory-close")
    def on_close(self) -> None:
        """Dismiss the modal."""
        self.dismiss(None)

    def action_cancel(self) -> None:
        """Escape key handler."""
        self.dismiss(None)
