"""Send to Agent modal — sends the current page to a Hermes agent.

A modal dialog with:
- Profile selector (text input with autocomplete from hermes profile list)
- Instruction text input
- Summarize button (one-click preset)
- Send / Cancel
- Streaming response display
- Inject button to save results to Memory OS
- Persistent profile selection
"""

from __future__ import annotations

import asyncio
import json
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
    Static,
    Select,
)

from caddyshack.hermes_client import HermesClient
from caddyshack.widgets.status_bar import StatusBar

# Where we stash the last-used profile.
_PROFILE_STATE = Path.home() / ".config" / "caddyshack" / "agent_profile.json"

# Memory OS wiki vault path for injection.
_WIKI_VAULT = Path.home() / "vault" / "wiki"


def _load_saved_profile() -> str | None:
    """Return the last-used profile name, or None."""
    try:
        data = json.loads(_PROFILE_STATE.read_text())
        return data.get("profile")
    except (FileNotFoundError, json.JSONDecodeError, KeyError):
        return None


def _save_profile(profile: str) -> None:
    """Persist the chosen profile name."""
    _PROFILE_STATE.parent.mkdir(parents=True, exist_ok=True)
    _PROFILE_STATE.write_text(json.dumps({"profile": profile}))


def _inject_to_memory(url: str, summary: str) -> Path | None:
    """Write summary to wiki vault and trigger immediate ARQ injection.

    Calls ``wiki_continuous_ingest.py`` directly so the summary is
    enqueued to the ARQ worker instantly — no waiting for cron.
    The file is written to ``~/vault/wiki/`` so the ingest script
    picks it up and enqueues a ``process_wiki_file`` job.
    """
    import subprocess

    try:
        _WIKI_VAULT.mkdir(parents=True, exist_ok=True)

        # Derive a safe filename from the URL.
        safe = (
            url.replace("https://", "")
            .replace("http://", "")
            .replace("/", "_")
            .rstrip("_")
        )
        safe = "".join(c for c in safe if c.isalnum() or c in "._-")[:60]
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"page__{safe}__{ts}.md"
        filepath = _WIKI_VAULT / filename

        content = (
            f"# Page Summary\n\n"
            f"**Source:** {url}\n\n"
            f"**Ingested:** {datetime.now().isoformat()}\n\n"
            f"---\n\n"
            f"{summary}\n"
        )
        filepath.write_text(content, encoding="utf-8")

        # Trigger immediate injection via the ingest script.
        ingest_script = Path.home() / "memory-os" / "scripts" / "wiki_continuous_ingest.py"
        if ingest_script.exists():
            subprocess.run(
                ["python3", str(ingest_script)],
                capture_output=True,
                timeout=30,
            )
            # Clean up the file after injection — the ARQ worker has it.
            filepath.unlink(missing_ok=True)
        else:
            # Script not found — file stays in vault for cron to pick up.
            pass

        return filepath
    except Exception:
        return None


class SendToAgentModal(ModalScreen[str | None]):
    """Modal dialog for sending a page to a Hermes agent.

    Returns the agent's response text on submit, or ``None`` on cancel.
    """

    BINDINGS = [
        ("escape", "cancel", "Cancel"),
    ]

    def __init__(
        self,
        page_markdown: str,
        page_url: str,
        hermes_client: HermesClient,
        default_profile: str | None = None,
    ):
        super().__init__()
        self._page_markdown = page_markdown
        self._page_url = page_url
        self._hermes = hermes_client
        self._default_profile = default_profile

        # Track in-flight agent task for cancellation.
        self._agent_task: asyncio.Task | None = None

        # Guard against re-sending after response arrives.
        self._sent: bool = False

        # Cached response for inject.
        self._response_text: str = ""

        # Will be populated on mount
        self._profiles: list[str] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="send-modal"):
            yield Label("[bold]Send Page to Hermes Agent[/bold]", id="modal-title")
            yield Static(
                f"Sending: {self._truncate(self._page_url, 50)}",
                id="modal-url",
            )

            yield Label("Agent Profile:")
            yield Select(
                [],  # Populated on mount
                id="profile-select",
                prompt="Select a profile...",
            )

            yield Label("Instruction:")
            yield Input(
                placeholder="e.g., Summarize this page, Find the key points...",
                id="instruction-input",
            )

            yield Static("", id="modal-result")

            with Horizontal(id="modal-buttons"):
                yield Button("Summarize", variant="success", id="btn-summarize")
                yield Button("Send", variant="primary", id="btn-send")
                yield Button("Cancel", variant="default", id="btn-cancel")

        yield StatusBar(id="status-bar")

    def on_mount(self) -> None:
        """Load available profiles and restore saved selection."""
        asyncio.create_task(asyncio.to_thread(self._load_profiles))

    def _load_profiles(self) -> None:
        """Load available Hermes profiles (runs in thread)."""
        self._profiles = self._hermes.list_profiles()
        select = self.query_one("#profile-select", Select)
        options = [(p, p) for p in self._profiles]
        if not options:
            options = [("default", "default")]
        select.set_options(options)

        # Restore saved profile, or fall back to defaults.
        saved = _load_saved_profile()
        if saved and saved in self._profiles:
            select.value = saved
        elif self._default_profile and self._default_profile in self._profiles:
            select.value = self._default_profile
        elif self._profiles:
            select.value = self._profiles[0]

        self.query_one("#instruction-input", Input).focus()

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    @on(Button.Pressed, "#btn-summarize")
    def on_summarize(self) -> None:
        """One-click summarization — sets instruction and sends."""
        if self._sent:
            return
        instruction_input = self.query_one("#instruction-input", Input)
        instruction_input.value = "Summarize the following content"
        self._send("Summarize the following content")

    @on(Button.Pressed, "#btn-send")
    def on_send_pressed(self) -> None:
        """Send or Inject, depending on state."""
        if self._sent:
            self._do_inject()
            return

        instruction = self.query_one("#instruction-input", Input).value.strip()
        if not instruction:
            self.query_one("#modal-result", Static).update(
                "[bold red]Please enter an instruction.[/bold red]"
            )
            return
        self._send(instruction)

    def _send(self, instruction: str) -> None:
        """Spawn a background streaming task, return immediately."""
        profile = self.query_one("#profile-select", Select).value
        profile_id: str | None = (
            profile if profile and profile != "default" else None
        )

        # Persist the chosen profile.
        if profile and profile != "default":
            _save_profile(profile)

        # Cancel any previous agent task.
        if self._agent_task and not self._agent_task.done():
            self._agent_task.cancel()

        # Show processing state.
        self.query_one("#modal-buttons", Horizontal).display = False
        self.query_one("#modal-result", Static).update(
            "[bold yellow]Agent is processing...[/bold yellow]\n"
        )

        # Build prompt: instruction + content + source URL at the end.
        prompt = (
            f"{instruction}\n\n"
            f"---\n\n"
            f"{self._page_markdown}\n\n"
            f"---\n\n"
            f"Source: {self._page_url}"
        )

        self._agent_task = asyncio.create_task(
            self._run_agent(profile_id, prompt)
        )

    async def _run_agent(
        self, profile_id: str | None, prompt: str
    ) -> None:
        """Stream agent output into the result widget line-by-line."""
        result_widget = self.query_one("#modal-result", Static)
        buffer = ""

        try:
            async for chunk in self._hermes.send_prompt_streaming(
                profile_id,
                prompt,
            ):
                buffer += chunk
                result_widget.update(
                    f"[bold green]Agent Response:[/bold green]\n\n{buffer}"
                )
        except asyncio.CancelledError:
            return

        self._sent = True
        self._response_text = buffer

        # Restore buttons.
        self.query_one("#modal-buttons", Horizontal).display = True

        # Repurpose Send → Inject.
        send_btn = self.query_one("#btn-send", Button)
        send_btn.label = "Inject"
        send_btn.variant = "success"

        # Hide Summarize.
        self.query_one("#btn-summarize", Button).display = False

    def _do_inject(self) -> None:
        """Save the agent response + URL to Memory OS wiki vault."""
        filepath = _inject_to_memory(self._page_url, self._response_text)
        result_widget = self.query_one("#modal-result", Static)

        if filepath:
            result_widget.update(
                f"[bold green]Agent Response:[/bold green]\n\n"
                f"{self._response_text}\n\n"
                f"[bold green]✓ Injected to Memory OS[/bold green]\n"
                f"  ARQ job enqueued → Qdrant indexing in progress"
            )
            # Disable Inject after use.
            self.query_one("#btn-send", Button).disabled = True
            self.query_one("#btn-send", Button).label = "✓ Injected"

            # Show status bar feedback.
            try:
                bar = self.query_one("#status-bar", StatusBar)
                bar.set_status("Injected to Memory OS — Qdrant indexing", "success")
            except Exception:
                pass
        else:
            result_widget.update(
                f"[bold green]Agent Response:[/bold green]\n\n"
                f"{self._response_text}\n\n"
                f"[bold red]✗ Failed to inject.[/bold red]"
            )

    @on(Button.Pressed, "#btn-cancel")
    def on_cancel(self) -> None:
        """Dismiss the modal without sending."""
        if self._agent_task and not self._agent_task.done():
            self._agent_task.cancel()
        self.dismiss(None)

    def action_cancel(self) -> None:
        """Escape key handler — cancels in-flight agent if running."""
        if self._agent_task and not self._agent_task.done():
            self._agent_task.cancel()
        self.dismiss(None)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _truncate(text: str, max_len: int) -> str:
        if len(text) <= max_len:
            return text
        return text[: max_len - 3] + "..."
