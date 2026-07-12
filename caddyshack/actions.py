"""External actions: open URLs/files and copy to clipboard.

Non-blocking for open actions so the TUI stays responsive.
Uses ``xdg-open`` for URL/file opening and ``xclip`` / ``wl-copy``
for clipboard access.
"""

import logging
import shlex
import shutil
import subprocess

logger = logging.getLogger(__name__)


def open_url(url: str) -> bool:
    """Open *url* in the default browser via ``xdg-open``.

    Non-blocking — uses :class:`subprocess.Popen` so the TUI stays
    responsive.  Returns ``True`` if the process was spawned
    successfully, ``False`` otherwise.
    """
    if not shutil.which("xdg-open"):
        logger.warning("xdg-open not found on PATH — cannot open URL.")
        return False

    try:
        subprocess.Popen(["xdg-open", url])
        return True
    except Exception:
        logger.debug("xdg-open failed for %r", url, exc_info=True)
        return False


def open_file(path: str) -> None:
    """Open *path* with the default application via ``xdg-open``.

    Non-blocking — uses :class:`subprocess.Popen` so the TUI stays
    responsive.  Silently ignores failures.
    """
    if not shutil.which("xdg-open"):
        logger.warning("xdg-open not found on PATH — cannot open file.")
        return

    try:
        subprocess.Popen(["xdg-open", path])
    except Exception:
        logger.debug("xdg-open failed for %r", path, exc_info=True)


def copy_to_clipboard(text: str) -> None:
    """Copy *text* to the system clipboard.

    Tries ``xclip`` first (X11), then ``wl-copy`` (Wayland).  Logs a
    warning if neither tool is available.

    Args:
        text: The text to copy.
    """
    if shutil.which("xclip"):
        try:
            subprocess.run(
                ["xclip", "-selection", "clipboard"],
                input=text,
                text=True,
                timeout=5,
            )
            return
        except (subprocess.TimeoutExpired, Exception):
            logger.debug("xclip failed", exc_info=True)

    if shutil.which("wl-copy"):
        try:
            subprocess.run(
                ["wl-copy"],
                input=text,
                text=True,
                timeout=5,
            )
            return
        except (subprocess.TimeoutExpired, Exception):
            logger.debug("wl-copy failed", exc_info=True)

    logger.warning(
        "Neither xclip nor wl-copy found on PATH — cannot copy to clipboard."
    )


def open_in_editor(path: str) -> None:
    """Open *path* in the user's preferred terminal editor.

    Uses ``$EDITOR`` if set, falling back to ``nvim``.
    Launches in a new terminal via ``$TERMINAL -e`` (or ``x-terminal-emulator``)
    so the TUI stays responsive.

    Args:
        path: Absolute path to the file to edit.
    """
    import os

    editor = os.environ.get("EDITOR", "nvim")
    terminal = os.environ.get("TERMINAL", "")

    if not shutil.which(editor.split()[0]):
        # Fall back to common editors
        for fallback in ("nvim", "vim", "nano", "vi"):
            if shutil.which(fallback):
                editor = fallback
                break
        else:
            logger.warning("No editor found on PATH.")
            return

    if not terminal:
        for candidate in ("x-terminal-emulator", "gnome-terminal",
                          "konsole", "xfce4-terminal", "alacritty",
                          "kitty", "foot", "st"):
            if shutil.which(candidate):
                terminal = candidate
                break

    try:
        if terminal and shutil.which(terminal):
            subprocess.Popen([terminal, "-e", f"{editor} {shlex.quote(path)}"])
        else:
            # Fallback: launch editor directly (blocks TUI but works)
            subprocess.Popen([editor, path])
    except Exception:
        logger.debug(
            "Failed to open editor for %r", path, exc_info=True
        )
