# Caddyshack 🏌️🐹

> *There's a gopher in the terminal.*

Caddyshack is a TUI that tunnels through the web, your wiki, your agent's brain, and back again — all without leaving your keyboard. Named after that golf course where a gopher waged psychological warfare on Bill Murray, because every link you follow is another hole to burrow through.

Built by Gopher. Named in honor of Gopher. For doing Gopher stuff.

## 🕳️ What You Can Do (The Cool Part)

- **Add a page to your agent's memory in 1 click** — browse the web, find something useful, and inject it directly into Hermes Memory OS. That page is now in every agent's permanent knowledge. No saving files. No copy-paste. One button.
- **Browse and edit your agent's memories** — F2 opens your wiki. Every page is editable. When you save, it automatically feeds into the ingester pipeline. Your agents see it immediately.
- **Send any page to any agent with your prompt** — `Ctrl+S`, type what you want, pick a profile. The agent gets the full page + your instructions.
- **Search your agent's brain** — F4 searches fabric entries, facts, session history, and Qdrant vectors in one shot. Everything your agents have ever learned, searchable from your terminal.
- **Web search** — powered by Firecrawl. Hits the real web. Returns clean text. No ads, no JavaScript, no "please accept our cookies."
- **Real browser optional** — a proxy version is included if you need a full browser. Or just press `Ctrl+O` to send the current page to Chrome/Firefox. Your call.

Keyboard-driven. Vim keys. Dark theme. Zero mice harmed.

## 🐹 About the Name

Caddyshack is a 1980 comedy about a golf course overrun by a gopher — a furry little anarchist who digs holes, steals balls, and systematically dismantles the establishment one fairway at a time. This TUI is that gopher. Every hole you dig is a search result. Every tunnel connects to a wiki page. Every page you inject becomes a new hole in every agent's memory. The course is littered with them. That's the point.

Also, the Gopher protocol was a precursor to the modern web — menu-driven, terminal-first, no nonsense. Caddyshack brings back that energy in 2026, but with agents.

## ⌨️ Keyboard Reference

| Key | Action |
|---|---|
| `Enter` | Search / Open |
| `j` / `k` | Navigate (vim-style, because you're not an animal) |
| `Tab` | Cycle focus |
| `Ctrl+S` | Send page to an agent with your prompt |
| `Ctrl+O` | Open in real browser |
| `Ctrl+B` / `Backspace` | Go back |
| `e` | Edit current wiki page |
| `I` | Inject page into agent memory pipeline |
| `F1` | Help |
| `F2` | Browse and edit the wiki |
| `F3` | Browse installed skills |
| `F4` | Search everything — fabric, facts, memory |
| `Esc` | Close / Cancel |

## 🏌️ Quick Start

```bash
git clone https://github.com/uudruid74/caddyshack
cd caddyshack
pip install -e .
caddyshack
```

That's it. Point it at your Firecrawl instance (or use the proxy mode) and you're in business.

## 🏗️ Architecture (Boring But Necessary)

```
caddyshack/
├── app.py                # Main Textual App
├── firecrawl_client.py   # Firecrawl wrapper
├── hermes_client.py      # Hermes subprocess integration
├── config.py             # YAML config
├── actions.py            # URL/editor launching
├── screens/              # F-key panels
│   ├── search_screen.py
│   ├── page_screen.py
│   ├── wiki_browser.py   (F2)
│   ├── skill_browser.py  (F3)
│   ├── memory_search.py  (F4)
│   ├── fabric_browser.py
│   ├── send_to_agent.py
│   └── help_screen.py
├── widgets/
│   ├── search_bar.py
│   ├── results_list.py
│   ├── page_viewer.py
│   └── status_bar.py
└── styles/
    └── app.tcss
```

Requires Python 3.11+, [Firecrawl](https://github.com/nicholasgriffintn/firecrawl) (free, local Docker), and [Hermes Agent](https://hermes-agent.nousresearch.com) for memory features. All of which you should already have because why wouldn't you.

---

*Built with Hermes Agent and Firecrawl. Questions? r/HermesAgent*

*"So I got that goin' for me, which is nice."*
