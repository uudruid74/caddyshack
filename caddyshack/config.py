"""Configuration loading and saving for Caddyshack TUI Browser.

Config is stored at ~/.config/caddyshack/config.yaml.
Created on first run with sensible defaults.
"""

from dataclasses import asdict, dataclass, field
import logging
import os
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

# Fields that should not be persisted to YAML (derived/computed)
_DERIVED_FIELDS = frozenset({"config_dir", "config_path"})

# Default config as written to YAML on first run
_DEFAULT_CONFIG_YAML = """\
# Caddyshack TUI Browser Configuration
# See README for all options

firecrawl_api_url: null
default_agent_profile: null
search_limit: 10
scrape_timeout: 30000
theme: dark
history_size: 100
"""


@dataclass
class Config:
    """Application configuration for Caddyshack TUI Browser."""

    firecrawl_api_url: str | None = None        # Override default API URL
    default_agent_profile: str | None = None     # Default Hermes profile for "Send to Agent"
    search_limit: int = 10                       # Default search results count
    scrape_timeout: int = 30000                  # Firecrawl scrape timeout in ms
    theme: str = "dark"                          # UI theme: dark / light
    history_size: int = 100                      # Max history entries

    # Derived — not in YAML
    config_dir: Path = field(default_factory=lambda: Path.home() / ".config" / "caddyshack")
    config_path: Path = field(init=False)

    def __post_init__(self):
        if isinstance(self.config_dir, str):
            self.config_dir = Path(self.config_dir)
        self.config_path = self.config_dir / "config.yaml"


def load_config() -> Config:
    """Load config from ~/.config/caddyshack/config.yaml.

    - Creates the directory if it doesn't exist
    - Creates default config file on first run
    - Returns Config object with any user overrides merged

    Returns:
        Config with user overrides applied (or defaults if no config exists).
    """
    config = Config()
    config_dir = config.config_dir
    config_path = config.config_path

    # Ensure directory exists
    try:
        config_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(config_dir, 0o700)
    except OSError as e:
        logger.warning("Could not create config directory %s: %s", config_dir, e)
        return config

    # First run: seed config.yaml with defaults
    if not config_path.exists():
        try:
            config_path.write_text(_DEFAULT_CONFIG_YAML)
            os.chmod(config_path, 0o600)
            logger.info("Created default config at %s", config_path)
        except OSError as e:
            logger.warning("Could not create default config at %s: %s", config_path, e)
        return config

    # Tighten file permissions if needed
    try:
        os.chmod(config_path, 0o600)
    except OSError:
        pass

    # Load and merge user overrides
    try:
        raw = config_path.read_text()
        data = yaml.safe_load(raw)
    except (OSError, yaml.YAMLError) as e:
        logger.warning("Could not read config from %s: %s — using defaults", config_path, e)
        return config

    if not isinstance(data, dict):
        logger.warning("Config at %s is not a mapping — using defaults", config_path)
        return config

    # Merge known fields — any key not in this set is silently ignored
    known_fields = {
        "firecrawl_api_url",
        "default_agent_profile",
        "search_limit",
        "scrape_timeout",
        "theme",
        "history_size",
    }
    for key, value in data.items():
        if key in known_fields and value is not None:
            setattr(config, key, value)

    return config


def save_config(config: Config) -> None:
    """Save config to ~/.config/caddyshack/config.yaml.

    Only saves non-derived fields.  config_dir and config_path are
    computed at startup and never written to YAML.
    """
    config_path = config.config_path

    # Ensure directory exists
    try:
        config.config_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(config.config_dir, 0o700)
    except OSError as e:
        logger.warning("Could not create config directory %s: %s", config.config_dir, e)
        return

    # Serialize only persistable fields
    raw = asdict(config)
    data = {k: v for k, v in raw.items() if k not in _DERIVED_FIELDS}

    try:
        with open(config_path, "w") as f:
            yaml.safe_dump(data, f, default_flow_style=False, sort_keys=False)
        os.chmod(config_path, 0o600)
    except OSError as e:
        logger.warning("Could not save config to %s: %s", config_path, e)
