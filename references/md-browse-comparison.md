# md-browse — CaddyShack comparison reference

**Repo:** https://github.com/needle-tools/md-browse

md-browse is a terminal browser that fetches and renders Markdown from the web, very similar to CaddyShack. It can be used for:

- Feature comparison — what does md-browse do that we don't?
- Test benchmarks — performance, accuracy, edge cases
- Missing-feature discovery — anything md-browse handles that we should add

## Key notes from Evan (2026-07-21)

> "that github can be used for comparison tests and any missing features we don't have"

It's a useful reference for the CaddyShack project.

## Custom non-Firecrawl fetch API (design note, 2026-07-21)

Instead of always routing through Firecrawl, CaddyShack should have its own **direct fetch** pipeline:

1. **Try `Accept: text/markdown` first** — many platforms serve native markdown when asked (GitHub READMEs, static sites, docs). Faster, less CPU, cleaner output.
2. **Fall back to HTML + trafilatura** — if the server returns HTML (no `text/markdown` in response), feed the raw HTML into [trafilatura](https://trafilatura.readthedocs.io/) (or similar) for extraction and markdown conversion.
3. **Firecrawl, browser-use, and others become alternate search backends**, selectable from a dropdown rather than having F-keys for each search type.

### Search screen UX

Rather than dedicated F-keys per search backend (Firecrawl, browser-use, direct, etc.), the search screen should have a **source dropdown** that selects the backend:

| Option | Backend |
|---|---|
| Direct (default) | Custom fetch: `Accept: text/markdown` → trafilatura fallback |
| Firecrawl | Firecrawl API |
| Browser-Use | Vision-based browser automation |
| Wikipedia | MediaWiki API |
| ... | ... |

Default selection: **Direct + trafilatura** — lightweight, local, no API credits. This makes Firecrawl just one option among several, not the core pipeline.
