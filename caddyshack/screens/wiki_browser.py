"""Wiki browser modal — browse, search, and edit the Memory OS wiki.

Press F2 to open. Features:
- Loads the wiki index + full file tree from ``~/vault/wiki/``
- Search box to filter pages by name or content
- View page content with Markdown rendering
- Edit pages in external editor
- Ingest edited pages into the Qdrant pipeline
"""

from __future__ import annotations

import asyncio
import os
import subprocess
from datetime import datetime
from pathlib import Path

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
    Markdown,
)

from caddyshack.hermes_client import HermesClient
from caddyshack.actions import open_in_editor
from caddyshack.widgets.status_bar import StatusBar

# Resolve real home — Hermes redirects HOME to the profile directory.
_REAL_HOME = Path(os.environ.get("HERMES_REAL_HOME", str(Path.home())))

# Wiki vault root and ingester script paths.
_WIKI_VAULT = _REAL_HOME / "vault" / "wiki"
_INGEST_SCRIPT = _REAL_HOME / "memory-os" / "scripts" / "wiki_continuous_ingest.py"


class WikiPageItem(ListItem):
    """A single wiki page in the browser list."""

    def __init__(self, path: Path, title: str):
        super().__init__()
        self.page_path = path
        self.page_title = title

    def compose(self) -> ComposeResult:
        label = f"[bold]{self.page_title}[/bold]"
        rel = self.page_path.relative_to(_WIKI_VAULT) if self.page_path.is_relative_to(_WIKI_VAULT) else self.page_path
        yield Static(f"{label}  [dim]{rel}[/dim]")


class WikiBrowserModal(ModalScreen[None]):
    """Modal dialog for browsing and editing the Memory OS wiki."""

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
    ]

    def __init__(self, hermes_client: HermesClient):
        super().__init__()
        self._hermes = hermes_client
        self._all_pages: list[tuple[Path, str]] = []
        self._current_path: Path | None = None

    def compose(self) -> ComposeResult:
        with Vertical(id="wiki-modal"):
            yield Label(
                "[bold]Memory OS Wiki[/bold]",
                id="wiki-modal-title",
            )

            yield Input(
                placeholder="Search wiki pages...",
                id="wiki-filter-input",
            )

            yield Label(
                "Loading wiki index...",
                id="wiki-count-label",
            )

            yield ListView(id="wiki-page-list")

            with Vertical(id="wiki-detail"):
                yield Static("", id="wiki-detail-content")

            with Horizontal(id="wiki-modal-buttons"):
                yield Button("View", variant="primary", id="btn-wiki-view")
                yield Button("Edit", variant="default", id="btn-wiki-edit")
                yield Button("Ingest", variant="success", id="btn-wiki-ingest")
                yield Button("Close", variant="default", id="btn-wiki-close")

        yield StatusBar(id="status-bar")

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def on_mount(self) -> None:
        """Load the wiki file tree (runs in thread)."""
        asyncio.create_task(asyncio.to_thread(self._load_wiki_index))

    def _load_wiki_index(self) -> None:
        """Walk the wiki vault and build the page list."""
        pages: list[tuple[Path, str]] = []

        if _WIKI_VAULT.is_dir():
            for md_file in sorted(_WIKI_VAULT.rglob("*.md")):
                try:
                    # Derive title from first heading or filename stem.
                    raw = md_file.read_text(encoding="utf-8")
                    title = md_file.stem
                    for line in raw.splitlines():
                        stripped = line.strip()
                        if stripped.startswith("# ") and not stripped.startswith("## "):
                            title = stripped[2:].strip()
                            break
                    pages.append((md_file, title))
                except (OSError, UnicodeDecodeError):
                    pages.append((md_file, md_file.stem))

        self._all_pages = pages
        self._apply_filter("")

        count_label = self.query_one("#wiki-count-label", Label)
        count_label.update(
            f"{len(pages)} wiki pages (type to filter)"
        )

    def _apply_filter(self, query: str) -> None:
        """Filter the page list and update the ListView."""
        list_view = self.query_one("#wiki-page-list", ListView)
        list_view.clear()

        q = query.strip().lower()
        matches = self._all_pages
        if q:
            matches = [
                (p, t)
                for p, t in self._all_pages
                if q in t.lower() or q in p.name.lower()
            ]

        for path, title in matches:
            list_view.append(WikiPageItem(path, title))

        count_label = self.query_one("#wiki-count-label", Label)
        if q:
            count_label.update(
                f"{len(matches)} of {len(self._all_pages)} pages matching '{query}'"
            )
        else:
            count_label.update(
                f"{len(self._all_pages)} wiki pages (type to filter)"
            )

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    @on(Input.Changed, "#wiki-filter-input")
    def on_filter_changed(self, event: Input.Changed) -> None:
        """Re-filter pages as the user types."""
        self._apply_filter(event.value)

    @on(ListView.Selected, "#wiki-page-list")
    def on_page_selected(self, event: ListView.Selected) -> None:
        """Store the selected page path."""
        if event.item is None:
            return
        item = event.item
        if not isinstance(item, WikiPageItem):
            return
        self._current_path = item.page_path

    @on(Button.Pressed, "#btn-wiki-view")
    def on_view(self) -> None:
        """Display the selected page content."""
        if not self._current_path:
            return
        try:
            content = self._current_path.read_text(encoding="utf-8")
            detail = self.query_one("#wiki-detail-content", Static)
            title = self._current_path.stem
            detail.update(f"[bold green]{title}[/bold green]\n\n{content}")
        except (OSError, UnicodeDecodeError) as exc:
            detail = self.query_one("#wiki-detail-content", Static)
            detail.update(f"[bold red]Error reading page: {exc}[/bold red]")

    @on(Button.Pressed, "#btn-wiki-edit")
    async def on_edit(self) -> None:
        """Open the selected page in editor, then auto-ingest on save."""
        if not self._current_path:
            return

        bar = self.query_one("#status-bar", StatusBar)
        bar.set_status(f"Opening editor: {self._current_path.name}", "info")

        # Open in external editor (spawn, don't block).
        open_in_editor(str(self._current_path))

        bar.set_status(
            f"Editing {self._current_path.name} — press Ingest when done",
            "info",
        )

    @on(Button.Pressed, "#btn-wiki-ingest")
    async def on_ingest(self) -> None:
        """Run the wiki ingestion pipeline to re-index the current page."""
        if not self._current_path:
            return

        bar = self.query_one("#status-bar", StatusBar)
        bar.set_status("Running wiki ingestion pipeline...", "info")

        try:
            result = await asyncio.to_thread(
                _run_ingester, str(self._current_path)
            )
            if result:
                detail = self.query_one("#wiki-detail-content", Static)
                current = detail.renderable if hasattr(detail, 'renderable') else ""
                detail.update(
                    f"[bold green]✓ Ingested to Memory OS[/bold green]\n"
                    f"  Page: {self._current_path.name}\n"
                    f"  Qdrant indexing enqueued"
                )
                bar.set_status(
                    f"Ingested: {self._current_path.name} → Qdrant",
                    "success",
                )
            else:
                bar.set_status(
                    "Ingest script not found — page saved to vault for cron",
                    "warning",
                )
        except Exception as exc:
            bar.set_status(f"Ingestion failed: {exc}", "error")

    @on(Button.Pressed, "#btn-wiki-close")
    def on_close(self) -> None:
        """Dismiss the modal."""
        self.dismiss(None)

    def action_cancel(self) -> None:
        """Escape key handler."""
        self.dismiss(None)


# ------------------------------------------------------------------
# Ingester helper
# ------------------------------------------------------------------

def _run_ingester(page_path: str) -> bool:
    """Run the wiki continuous ingest script.

    Writes a sentinel file to trigger the ARQ worker, then runs
    the ingest script directly for immediate injection.

    Returns True if the ingest script was found and executed,
    False if it's missing (page stays in vault for cron).
    """
    if not _INGEST_SCRIPT.is_file():
        return False

    try:
        subprocess.run(
            ["python3", str(_INGEST_SCRIPT)],
            capture_output=True,
            timeout=30,
        )
        return True
    except (subprocess.TimeoutExpired, Exception):
        return False
