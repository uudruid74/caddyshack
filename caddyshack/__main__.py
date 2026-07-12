"""Entry point for python -m caddyshack and the caddyshack console script.

Usage:
    caddyshack          # Launch the TUI browser
    caddyshack --help   # Show help
    caddyshack <url>    # Open a URL directly
"""

import sys


def main():
    """Main entry point."""
    try:
        from caddyshack.app import Caddyshack

        url = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else None
        app = Caddyshack(initial_url=url)
        app.run()
    except ImportError as e:
        print(f"caddyshack: {e}", file=sys.stderr)
        print("Missing dependencies? Run: pip install -e .", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
