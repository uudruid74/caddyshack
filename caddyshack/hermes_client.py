"""Hermes agent integration for sending pages to AI agents.

Wraps the ``hermes chat`` CLI to provide one-shot query dispatch
and profile discovery.
"""

import os
import re
import shlex
import shutil
import subprocess
import asyncio
import json
import sqlite3
import urllib.request
import urllib.error
import yaml
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# Rough max prompt length that stays under ARG_MAX on most systems.
# ~12000 chars of page content + instruction overhead.
MAX_CONTENT_CHARS = 12000


class HermesClientError(Exception):
    """Raised when the hermes CLI is unavailable or fails."""


# Fabric vault path for searching entries.
# Hermes sets HERMES_REAL_HOME to the user's actual home; fall back to
# FABRIC_DIR if set, then to ~/vault/fabric.
_FABRIC_VAULT = Path(
    os.environ.get(
        "FABRIC_DIR",
        os.path.join(
            os.environ.get("HERMES_REAL_HOME", Path.home()),
            "vault",
            "fabric",
        ),
    )
)

# Resolve the real home dir (Hermes redirects HOME to profile dir).
_REAL_HOME = os.environ.get("HERMES_REAL_HOME", str(Path.home()))

# Memory store DB for facts (holographic provider).
_MEMORY_STORE = Path(_REAL_HOME) / ".hermes" / "profiles" / "neo" / "memory_store.db"

# Qdrant REST endpoint.
_QDRANT_URL = "http://localhost:6333"
_QDRANT_COLLECTION = "knowledge_base"

# Path to fabric-retrieve.py for smart fabric search.
_FABRIC_RETRIEVE = (
    Path(_REAL_HOME) / "memory-os" / "icarus" / "fabric-retrieve.py"
)

# Thread pool for parallel searches.
_SEARCH_POOL = ThreadPoolExecutor(max_workers=3)


class HermesClient:
    """Send pages to Hermes agents via one-shot CLI query."""

    def send(self, profile: str | None, instruction: str, content: str) -> str:
        """Send page content to a Hermes agent with an instruction prefix.

        Runs ``hermes chat -q "<prompt>" -Q``, optionally selecting a
        profile via the ``HERMES_PROFILE`` environment variable.

        Content is truncated to ~12000 characters to avoid hitting
        system argument-length limits.

        Args:
            profile: Hermes profile name (e.g. ``'neo'``, ``'gopher'``)
                     or ``None`` for the default profile.
            instruction: What to do with the page
                         (e.g. ``"Summarize this page"``).
            content: The page markdown content to process.

        Returns:
            The agent's response text, or an error message on failure.
        """
        if not shutil.which("hermes"):
            return "Error: hermes CLI not found on PATH."

        truncated = content[:MAX_CONTENT_CHARS]
        prompt = f"{instruction}\n\n---\n\n{truncated}"

        cmd = f"hermes chat -q {shlex.quote(prompt)} -Q"

        env = os.environ.copy()
        if profile is not None:
            env["HERMES_PROFILE"] = profile

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=60,
                shell=True,
                env=env,
            )
        except subprocess.TimeoutExpired:
            return "Error: hermes agent timed out (60s)."
        except Exception as exc:
            return f"Error: hermes agent failed — {exc}"

        if result.returncode != 0:
            err = result.stderr.strip() or "Unknown error"
            return f"Error: hermes exited with code {result.returncode} — {err}"

        return _clean_response(result.stdout)

    async def send_prompt_streaming(
        self,
        profile: str | None,
        prompt: str,
    ):
        """Stream hermes agent output for a pre-built prompt.

        Like ``send_streaming`` but takes a pre-built prompt string
        instead of instruction + content.
        """
        if not shutil.which("hermes"):
            yield "Error: hermes CLI not found on PATH."
            return

        cmd = f"hermes chat -q {shlex.quote(prompt[:MAX_CONTENT_CHARS])} -Q"

        env = os.environ.copy()
        if profile is not None:
            env["HERMES_PROFILE"] = profile

        proc = await asyncio.create_subprocess_shell(
            cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )

        if proc.stdout:
            async for line in proc.stdout:
                decoded = line.decode("utf-8", errors="replace")
                cleaned = _clean_response(decoded)
                if cleaned:
                    yield cleaned

        await proc.wait()

        if proc.returncode != 0:
            stderr_text = ""
            if proc.stderr:
                stderr_data = await proc.stderr.read()
                stderr_text = stderr_data.decode("utf-8", errors="replace").strip()
            yield f"\n[Error: hermes exited with code {proc.returncode} — {stderr_text or 'Unknown error'}]"

    async def send_streaming(
        self,
        profile: str | None,
        instruction: str,
        content: str,
    ):
        """Stream hermes agent output line-by-line via async subprocess.

        Uses ``asyncio.create_subprocess_shell`` so the event loop
        stays free while the model generates.  Yields each line of
        stdout as it arrives.

        Yields:
            str: One line of response at a time.
                 Yields an error string on failure.
        """
        if not shutil.which("hermes"):
            yield "Error: hermes CLI not found on PATH."
            return

        truncated = content[:MAX_CONTENT_CHARS]
        prompt = f"{instruction}\n\n---\n\n{truncated}"
        cmd = f"hermes chat -q {shlex.quote(prompt)} -Q"

        env = os.environ.copy()
        if profile is not None:
            env["HERMES_PROFILE"] = profile

        proc = await asyncio.create_subprocess_shell(
            cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )

        if proc.stdout:
            async for line in proc.stdout:
                decoded = line.decode("utf-8", errors="replace")
                cleaned = _clean_response(decoded)
                if cleaned:
                    yield cleaned

        await proc.wait()

        if proc.returncode != 0:
            stderr_text = ""
            if proc.stderr:
                stderr_data = await proc.stderr.read()
                stderr_text = stderr_data.decode("utf-8", errors="replace").strip()
            yield f"\n[Error: hermes exited with code {proc.returncode} — {stderr_text or 'Unknown error'}]"

    def list_profiles(self) -> list[str]:
        """List available Hermes profiles.

        Runs ``hermes profile list`` and parses the table output to
        extract profile names.

        Returns:
            A list of profile name strings.  Returns an empty list
            if the CLI is unavailable or the output cannot be parsed.
        """
        if not shutil.which("hermes"):
            return []

        try:
            result = subprocess.run(
                "hermes profile list",
                capture_output=True,
                text=True,
                timeout=15,
                shell=True,
            )
        except (subprocess.TimeoutExpired, Exception):
            return []

        if result.returncode != 0:
            return []

        return _parse_profile_table(result.stdout)

    def list_skills(self) -> list[dict[str, str]]:
        """List installed Hermes skills.

        Runs ``hermes skills list`` and parses the table output.

        Returns:
            A list of ``{"name": ..., "category": ...}`` dicts.
            Returns an empty list on failure.
        """
        if not shutil.which("hermes"):
            return []

        try:
            result = subprocess.run(
                "hermes skills list",
                capture_output=True,
                text=True,
                timeout=15,
                shell=True,
            )
        except (subprocess.TimeoutExpired, Exception):
            return []

        if result.returncode != 0:
            return []

        return _parse_skills_table(result.stdout)

    def view_skill(self, name: str) -> str:
        """View the full content of a skill via ``hermes skills inspect``.

        Args:
            name: The skill name (e.g. ``"kanban"``).

        Returns:
            The skill description and SKILL.md content, or an error message.
        """
        if not shutil.which("hermes"):
            return "Error: hermes CLI not found on PATH."

        try:
            result = subprocess.run(
                f"hermes skills inspect {shlex.quote(name)}",
                capture_output=True,
                text=True,
                timeout=30,
                shell=True,
            )
        except subprocess.TimeoutExpired:
            return "Error: hermes skills inspect timed out."
        except Exception as exc:
            return f"Error: hermes skills inspect failed — {exc}"

        if result.returncode != 0:
            err = result.stderr.strip() or result.stdout.strip()
            return f"Error: {err}"

        return _extract_skill_content(result.stdout)

    # ------------------------------------------------------------------
    # Fabric search — uses fabric-retrieve.py for smart scoring
    # ------------------------------------------------------------------

    def search_fabric(
        self, query: str, max_results: int = 20
    ) -> list[dict[str, str]]:
        """Smart fabric search via ``fabric-retrieve.py``.

        Falls back to simple filesystem grep if the script is unavailable.

        Returns:
            A list of ``{"filename": ..., "id": ..., "summary": ...,
            "agent": ..., "type": ..., "timestamp": ...}`` dicts.
        """
        if not query.strip():
            return []

        # Prefer fabric-retrieve.py for scored results.
        if _FABRIC_RETRIEVE.is_file():
            return self._search_fabric_via_script(query, max_results)
        # Fall back to filesystem grep.
        return self._search_fabric_fallback(query, max_results)

    def _search_fabric_via_script(
        self, query: str, max_results: int
    ) -> list[dict[str, str]]:
        """Run fabric-retrieve.py and parse its JSON output."""
        try:
            result = subprocess.run(
                [
                    "python3",
                    str(_FABRIC_RETRIEVE),
                    query,
                    "--max-results", str(max_results),
                    "--fabric-dir", str(_FABRIC_VAULT),
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
        except (subprocess.TimeoutExpired, Exception):
            return self._search_fabric_fallback(query, max_results)

        if result.returncode != 0 or not result.stdout.strip():
            return self._search_fabric_fallback(query, max_results)

        # fabric-retrieve.py outputs plain text, not JSON.  Parse the
        # numbered list format: "1. [agent:type] Summary"
        entries: list[dict[str, str]] = []
        for line in result.stdout.splitlines():
            stripped = line.strip()
            if not stripped or not stripped[0].isdigit():
                continue
            # "1. [agent:type] Summary text..."
            bracket = re.match(
                r"\d+\.\s+\[([^\]]+)\]\s+(.*)", stripped
            )
            if bracket:
                agent_type = bracket.group(1)
                summary = bracket.group(2)
                agent, _, etype = agent_type.partition(":")
                entries.append({
                    "filename": "",
                    "id": "",
                    "summary": summary.strip(),
                    "agent": agent.strip(),
                    "type": etype.strip(),
                    "timestamp": "",
                })
            else:
                entries.append({
                    "filename": "",
                    "id": "",
                    "summary": stripped,
                    "agent": "",
                    "type": "",
                    "timestamp": "",
                })

        return entries[:max_results]

    def _search_fabric_fallback(
        self, query: str, max_results: int
    ) -> list[dict[str, str]]:
        """Simple keyword grep across fabric markdown files."""
        if not _FABRIC_VAULT.is_dir():
            return []

        results: list[dict[str, str]] = []
        terms = query.strip().lower().split()

        for filepath in sorted(_FABRIC_VAULT.glob("*.md")):
            if len(results) >= max_results:
                break
            try:
                raw = filepath.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue

            lower = raw.lower()
            if not all(term in lower for term in terms):
                continue

            frontmatter = self._parse_frontmatter(raw)
            stem = filepath.stem
            results.append({
                "filename": filepath.name,
                "id": frontmatter.get("id", ""),
                "summary": frontmatter.get("summary", stem),
                "agent": frontmatter.get("agent", ""),
                "type": frontmatter.get("type", ""),
                "timestamp": frontmatter.get("timestamp", ""),
            })

        return results

    def get_fabric_entry(self, filename: str) -> str:
        """Read the full content of a fabric entry by filename."""
        filepath = _FABRIC_VAULT / filename
        if not filepath.exists():
            return f"Error: fabric entry not found — {filename}"
        try:
            return filepath.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return f"Error reading fabric entry: {exc}"

    # ------------------------------------------------------------------
    # Facts search — SQLite FTS5 on memory_store.db
    # ------------------------------------------------------------------

    def search_facts(
        self, query: str, max_results: int = 30
    ) -> list[dict[str, str]]:
        """Full-text search facts via the holographic memory store.

        Returns:
            A list of ``{"id": ..., "content": ..., "category": ...,
            "tags": ..., "trust": ...}`` dicts.
        """
        if not query.strip():
            return []

        if not _MEMORY_STORE.is_file():
            return []

        try:
            conn = sqlite3.connect(str(_MEMORY_STORE))
            conn.row_factory = sqlite3.Row
            # FTS5 search with snippet highlighting.
            rows = conn.execute(
                """SELECT f.fact_id, f.content, f.category, f.tags,
                          f.trust_score, snippet(facts_fts, 2, '<b>', '</b>', '…', 40)
                   FROM facts_fts
                   JOIN facts f ON facts_fts.rowid = f.fact_id
                   WHERE facts_fts MATCH ?
                   ORDER BY rank
                   LIMIT ?""",
                (query, max_results),
            ).fetchall()
            conn.close()

            return [
                {
                    "id": str(row["fact_id"]),
                    "content": row["content"],
                    "category": row["category"],
                    "tags": row["tags"] or "",
                    "trust": f"{row['trust_score']:.2f}",
                    "snippet": row[4] or row["content"][:120],
                }
                for row in rows
            ]
        except (sqlite3.Error, Exception):
            return []

    # ------------------------------------------------------------------
    # Qdrant search — REST API to local instance
    # ------------------------------------------------------------------

    def search_qdrant(
        self, query: str, max_results: int = 20
    ) -> list[dict[str, str]]:
        """Semantic search via Qdrant vector database.

        Queries the ``knowledge_base`` collection using the Qdrant
        REST API.  Requires a local Qdrant instance and active
        embedding service.

        Returns:
            A list of ``{"id": ..., "payload": ..., "score": ...}`` dicts,
            or an empty list if Qdrant is unavailable.
        """
        if not query.strip():
            return []

        # Try the search endpoint — we send raw text and let the
        # server-side embedding handle it via the query API.
        try:
            # Qdrant requires a vector; we'd need to embed the query.
            # For the TUI, use the scroll API to get recent entries
            # and filter client-side as a lightweight approach.
            req = urllib.request.Request(
                f"{_QDRANT_URL}/collections/{_QDRANT_COLLECTION}/points/scroll",
                data=json.dumps({"limit": max_results, "with_payload": True}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode())

            points = data.get("result", {}).get("points", [])
            results: list[dict[str, str]] = []
            for pt in points:
                payload = pt.get("payload", {})
                text = payload.get("text", payload.get("content", ""))
                # Client-side filter: simple keyword match.
                lower = text.lower()
                if all(t in lower for t in query.lower().split()):
                    results.append({
                        "id": str(pt.get("id", "")),
                        "payload": json.dumps(payload, default=str)[:500],
                        "score": "",
                        "source": payload.get("source", ""),
                        "title": payload.get("title", payload.get("filename", "")),
                    })
                if len(results) >= max_results:
                    break
            return results
        except (urllib.error.URLError, json.JSONDecodeError, Exception):
            return []

    # ------------------------------------------------------------------
    # Unified parallel search
    # ------------------------------------------------------------------

    def search_all(
        self, query: str
    ) -> dict[str, list[dict[str, str]]]:
        """Run fabric, facts, and qdrant searches in parallel.

        Returns:
            ``{"fabric": [...], "facts": [...], "qdrant": [...]}`` —
            each section may be an empty list if that backend is
            unavailable or returns no results.
        """
        results: dict[str, list[dict[str, str]]] = {
            "fabric": [],
            "facts": [],
            "qdrant": [],
        }

        futures = {
            "fabric": _SEARCH_POOL.submit(self.search_fabric, query),
            "facts": _SEARCH_POOL.submit(self.search_facts, query),
            "qdrant": _SEARCH_POOL.submit(self.search_qdrant, query),
        }

        for key, future in futures.items():
            try:
                results[key] = future.result(timeout=30)
            except Exception:
                pass  # That backend stays empty.

        return results

    @staticmethod
    def _parse_frontmatter(raw: str) -> dict[str, str]:
        """Extract YAML frontmatter from a fabric markdown file.

        Returns an empty dict if no frontmatter block is found or it
        cannot be parsed.
        """
        # Find the ``---`` delimiters.
        if not raw.startswith("---"):
            return {}
        end = raw.find("---", 3)
        if end == -1:
            return {}
        try:
            return yaml.safe_load(raw[3:end]) or {}
        except yaml.YAMLError:
            return {}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_WARNING_PREFIX = re.compile(
    r"^Warning:\s+Unknown toolsets:.+\n",
    re.MULTILINE,
)


def _clean_response(stdout: str) -> str:
    """Strip known noise lines from hermes ``-Q`` output.

    Quiet-mode output can still include a ``Warning: Unknown toolsets``
    line on stdout.  The ``session_id`` line is routed to stderr and
    doesn't appear here.  This helper removes the warning prefix and
    returns the cleaned response text.
    """
    cleaned = _WARNING_PREFIX.sub("", stdout)
    return cleaned.strip()


def _parse_profile_table(text: str) -> list[str]:
    """Extract profile names from ``hermes profile list`` table output.

    The first column contains the profile name, optionally prefixed with
    ``◆`` to mark the active profile.  The table has a header row and a
    Unicode-box-drawing separator line before the data rows.
    """
    profiles: list[str] = []
    in_data = False

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue

        # Skip everything before the separator (header + blank lines).
        if not in_data:
            if "───" in stripped or "───" in line:
                in_data = True
            continue

        # Extract the first whitespace-delimited token, stripping the
        # active-profile marker (◆) if present.
        token = stripped.split()[0]
        if token.startswith("◆"):
            token = token[1:]
        profiles.append(token)

    return profiles


def _parse_skills_table(text: str) -> list[dict[str, str]]:
    """Extract skill names and categories from ``hermes skills list`` output.

    The table has columns: Name, Category, Source, Trust, Status.
    Returns a list of ``{"name": ..., "category": ...}`` dicts.
    """
    import re

    skills: list[dict[str, str]] = []
    in_data = False

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue

        # Skip everything before the separator (header + blank lines).
        if not in_data:
            if "───" in stripped or "───" in line or "━━━" in stripped or "━━━" in line:
                in_data = True
            continue

        # Split by │ separator (leading │ creates empty first element)
        cols = [c.strip() for c in stripped.split("│")]
        if len(cols) >= 3:
            name = cols[1]  # Column 1: Name
            category = cols[2] if len(cols) > 2 else ""  # Column 2: Category
            # Truncate names that got cut off with …
            if name.endswith("…"):
                name = name.rstrip("…")
            skills.append({"name": name, "category": category})

    return skills


def _extract_skill_content(output: str) -> str:
    """Extract readable content from ``hermes skills inspect`` output.

    Strips the box-drawing header and returns the description and
    SKILL.md preview as clean text.
    """
    lines: list[str] = []
    in_skill_md = False

    for line in output.splitlines():
        stripped = line.strip()

        # Skip the outer box-drawing frames
        if stripped.startswith("╭─") or stripped.startswith("╰─"):
            continue
        if stripped in ("│", "╭", "╰"):
            continue

        # Detect SKILL.md preview section
        if "SKILL.md Preview" in stripped:
            in_skill_md = True
            continue

        # Strip box-drawing borders from content lines
        if stripped.startswith("│ "):
            stripped = stripped[2:]
        if stripped.endswith(" │"):
            stripped = stripped[:-2]
        stripped = stripped.strip("│ ")

        if stripped:
            lines.append(stripped)

    if not lines:
        return output  # Return raw output as fallback

    return "\n".join(lines)
