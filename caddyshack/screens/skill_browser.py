"""Skill Browser modal — search and view Hermes skills.

A modal dialog with:
- Filter input for searching skills by name/keyword
- A scrollable list of matching skills with name + category
- Detail view that shows the full SKILL.md content when a skill is selected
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


class SkillItem(ListItem):
    """A single skill in the browser list."""

    def __init__(self, name: str, category: str):
        super().__init__()
        self.skill_name = name
        self.skill_category = category

    def compose(self) -> ComposeResult:
        label = f"[bold]{self.skill_name}[/bold]"
        if self.skill_category:
            label += f"  [dim]{self.skill_category}[/dim]"
        yield Static(label)


class SkillBrowserModal(ModalScreen[None]):
    """Modal dialog for browsing Hermes skills."""

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
    ]

    def __init__(self, hermes_client: HermesClient):
        super().__init__()
        self._hermes = hermes_client
        self._all_skills: list[dict[str, str]] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="skill-modal"):
            yield Label(
                "[bold]Hermes Skills[/bold]",
                id="skill-modal-title",
            )

            yield Input(
                placeholder="Filter skills by name...",
                id="skill-filter-input",
            )

            yield Label(
                "Loading skills...",
                id="skill-count-label",
            )

            yield ListView(id="skill-list")

            with Vertical(id="skill-detail"):
                yield Static("", id="skill-detail-content")

            with Horizontal(id="skill-modal-buttons"):
                yield Button("Close", variant="default", id="btn-skill-close")

        yield StatusBar(id="status-bar")

    async def on_mount(self) -> None:
        """Load skills — CLI call in thread, UI update on main loop."""
        self._all_skills = await asyncio.to_thread(self._hermes.list_skills)
        self._apply_filter("")

        count_label = self.query_one("#skill-count-label", Label)
        count_label.update(
            f"{len(self._all_skills)} skills (type to filter)"
        )

    def _apply_filter(self, query: str) -> None:
        """Filter the skill list by *query* and update the ListView."""
        list_view = self.query_one("#skill-list", ListView)
        list_view.clear()

        q = query.strip().lower()
        matches = self._all_skills
        if q:
            matches = [
                s
                for s in self._all_skills
                if q in s["name"].lower()
                or q in s.get("category", "").lower()
            ]

        for skill in matches:
            list_view.append(
                SkillItem(skill["name"], skill.get("category", ""))
            )

        count_label = self.query_one("#skill-count-label", Label)
        if q:
            count_label.update(
                f"{len(matches)} of {len(self._all_skills)} skills matching '{query}'"
            )
        else:
            count_label.update(
                f"{len(self._all_skills)} skills (type to filter)"
            )

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    @on(Input.Changed, "#skill-filter-input")
    def on_filter_changed(self, event: Input.Changed) -> None:
        """Re-filter skills as the user types."""
        self._apply_filter(event.value)

    @on(ListView.Selected, "#skill-list")
    async def on_skill_selected(
        self, event: ListView.Selected
    ) -> None:
        """Show the full SKILL.md for the selected skill."""
        if event.item is None:
            return
        item = event.item
        if not isinstance(item, SkillItem):
            return

        detail = self.query_one("#skill-detail-content", Static)
        detail.update("[bold yellow]Loading...[/bold yellow]")

        content = await asyncio.to_thread(
            self._hermes.view_skill, item.skill_name
        )

        detail.update(f"[bold green]{item.skill_name}[/bold green]\n\n{content}")

    @on(Button.Pressed, "#btn-skill-close")
    def on_close(self) -> None:
        """Dismiss the modal."""
        self.dismiss(None)

    def action_cancel(self) -> None:
        """Escape key handler."""
        self.dismiss(None)
