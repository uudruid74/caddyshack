"""Status bar widget — bottom-of-screen bar showing status."""

from __future__ import annotations

from textual.widgets import Static

# Spinner frames — braille dots cycling for smooth animation.
_SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


class StatusBar(Static):
    """A bottom status bar displaying current status.

    Call ``start_spinner(message)`` to begin an animated spinner,
    ``stop_spinner(message, severity)`` to end it.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._status: str = "⚡ READY"
        self._severity: str = "info"
        self._spinning: bool = False
        self._spinner_idx: int = 0
        self.styles.dock = "bottom"
        self.styles.height = "1"
        self.styles.layer = "overlay"

    def on_mount(self) -> None:
        self.set_interval(1 / 12, self._tick_spinner)
        self._update_display()

    def _update_display(self) -> str:
        """Update the displayed text."""
        color = _SEVERITY_COLORS.get(self._severity, "grey")
        spinner = ""
        if self._spinning:
            spinner = f"{_SPINNER_FRAMES[self._spinner_idx]} "
        text = f"[{color}]{spinner}{self._status}[/{color}]"
        self.update(text)
        return text

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def set_status(self, text: str, severity: str = "info") -> None:
        self._spinning = False
        self._status = text
        self._severity = severity
        self._update_display()

    def start_spinner(self, message: str, severity: str = "info") -> None:
        self._spinning = True
        self._status = message
        self._severity = severity
        self._update_display()

    def stop_spinner(self, message: str | None = None, severity: str | None = None) -> None:
        self._spinning = False
        if message is not None:
            self._status = message
        if severity is not None:
            self._severity = severity
        self._update_display()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _tick_spinner(self) -> None:
        if not self._spinning:
            return
        self._spinner_idx = (self._spinner_idx + 1) % len(_SPINNER_FRAMES)
        self._update_display()


_SEVERITY_COLORS: dict[str, str] = {
    "info": "bold white",
    "warning": "bold yellow",
    "error": "bold red",
    "success": "bold green",
}
