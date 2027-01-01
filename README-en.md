<p align="center">
  <img src="assets/banner.png" alt="Update-Project Banner" width="100%" />
</p>

<p align="center">
  <a href="README.md">🇧🇷 Português</a> | <strong>🇺🇸 English</strong>
</p>

[![Tests](https://github.com/hadelrachid/update-project/actions/workflows/tests.yml/badge.svg)](https://github.com/hadelrachid/update-project/actions/workflows/tests.yml)
[![Release](https://github.com/hadelrachid/update-project/actions/workflows/release.yml/badge.svg)](https://github.com/hadelrachid/update-project/releases)
[![Version](https://img.shields.io/badge/version-1.5.2-blue.svg)](https://github.com/hadelrachid/update-project/releases/tag/v1.5.2)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python: 3.10+](https://img.shields.io/badge/python-3.10+-green.svg)](https://www.python.org/)

A fast, pragmatic developer utility built to solve an everyday engineering pain point: **packing, mapping, and documenting entire codebases cleanly** — whether for code reviews, cross-AI architecture audits, or clean distribution archives.

Runs in **3 modes** powered by the same modular core:
- **Desktop GUI** (PySide6 Dark Mode) with an interactive checkbox directory tree.
- **Command-Line Interface (CLI)** for terminal workflows and scripts.
- **Zero-Dependency MCP Server (`--mcp`)** to plug directly into AI agents (Antigravity, Claude Desktop, Cursor, VS Code / Kilo Code) **with no API keys required** and **without writing `.txt` files to disk**.

---

## 🎯 Why I Built Update-Project

When auditing a real-world codebase across multiple AI models (ChatGPT, Claude, Gemini, NVIDIA Nemotron) to get a solid second opinion on architecture, manually copy-pasting scattered files leads to fragmented context and shallow feedback.

**Update-Project** keeps it simple:
1. **Single Structured Context File (`{project}.txt` & `project.txt`)**: Generates a metadata header, a complete ASCII directory tree, and clearly delimited source code for every selected file.
2. **Clean, Fast `.zip` Archive (`{project}.zip`)**: Packages only what matters, automatically skipping caches, heavy dependencies (`node_modules`, `vendor`, `.git`), and nested backups.
3. **On-Demand In-Memory Context via MCP (`--mcp`)**: Lets local AI agents inspect project trees, file stats, and specific modules directly in memory without cluttering your workspace.

---

## 🧠 Why This Reduces AI Hallucinations (*Context Engineering*)

In AI-assisted code reviews, most hallucinations aren't caused by model capability — they come from **noisy or silently incomplete context**. **Update-Project** directly targets the 3 main failure modes in codebase audits:

1. **Higher signal-to-noise ratio (less *lost in the middle*)**: when an agent explores a large repo via scattered shell commands, its context window fills up with noisy directory dumps, caches, and irrelevant files — degrading attention. Delivering a clean tree and scoped module context in 1–2 calls keeps nearly 100% high-signal code.
2. **Eliminates the "illusion of completeness"**: models guess or hallucinate when they assume they saw the whole codebase while missing an interface or migration. The **Integrity Manifesto** explicitly reports `COMPLETO`, `COMPLETO (com exclusões de regra)`, or `PARCIAL`, listing every omitted file with its reason and every redacted line.
3. **Fast architectural bottleneck discovery**: with `get_project_stats` and line-paginated `get_module_context` over MCP, agents spot oversized files (*God Classes*) and audit critical modules on demand without blowing the context budget.

---

## ✨ Key Highlights (v1.5.2)

- **Ordered Verification Pipeline (`FilterPipeline`)**: modular assembly-line filtering (`ToolOutput` → `DefaultRules` → `ProfilePolicy` → `Gitignore` with `/root` anchoring & `!negation` → `CustomRules` → `ReportContent`), tagging every exclusion with its exact reason.

- **Unified Integrity & Completeness Manifesto (GUI, CLI & MCP)**: distinguishes `COMPLETO`, `COMPLETO (com exclusões de regra)`, and `PARCIAL` (when truncated, unselected, or unreadable), reporting omitted items with reasons, exact redacted line numbers, and encoding fallbacks (`cp1252`/`latin-1`).
- **Universal Content-Based Text Detection**: automatically captures `Dockerfile`, `Makefile`, `.go`, `.java`, `.toml`, `.scss`, `.MD`, and any text source file without a hardcoded extension allowlist.
- **Text-Only Heuristic Token Estimator + Copy Context Button**: provides a transparent heuristic token estimate based on text size (ignoring binary images, without claiming exact model-tokenizer parity) and copies context straight to clipboard.
- **Hardened Secret Scrubber**: redacts API keys, WordPress `define('DB_PASSWORD', ...)`, JSON passwords/tokens, database URLs (`postgres://...`), unquoted `PASSWORD=...`, `.env.*`, `*.pem`, and `*.key` without corrupting valid code (`os.environ.get(...)`), reporting exact redacted line numbers.
- **Full `.gitignore` Support (relative paths, `!negation`, and MCP) + Continuous Chunking (`--max-kb`)** with part continuity headers (`PARTE 02/05`) and `// Arquivo: ... (continuação)` labels.
- **Agent Skill (`SKILL.md`) & `pyproject.toml` Ready**: Compatible with Claude Code, Cursor, Codex, and Antigravity out of the box, and installable via `pip install .`.
- **Ready-to-Run Binaries for Windows, Linux & macOS**: Built automatically via GitHub Actions on the [Releases](https://github.com/hadelrachid/update-project/releases) page — no Python installation required.
- **Built for Large Repositories (WordPress, monorepos, thousands of files)**:
  - Batch tree rendering in memory with smooth 30 FPS status updates (no UI freezes).
  - Smart selective compression (`ZIP_STORED` for already-compressed media/images/fonts, `ZIP_DEFLATED` for source code), dramatically speeding up archiving.
- **Nested Backup Protection**: Automatically ignores nested archives (`.zip`, `.rar`, `.7z`, `.wpress`) and backup folders (`ai1wm-backups`, `backups`) to prevent multi-gigabyte loops.
- **Export Profiles (`audit` vs `dist`)**:
  - **`audit` (Default)**: Preserves test suites, contracts, and technical docs for thorough reviews.
  - **`dist`**: Lean package for deployment, stripping tests and internal documentation.
- **Per-Project Preferences**: Remembers your last opened directory, global exception rules, and unchecked folders per project.
- **Resilient Atomic Writes on Windows**: Writes to `.tmp` first and atomically replaces targets with progressive retries against transient antivirus/indexer locks (`WinError 32`).
- **Built-in "AI Integration (MCP)" Tab**: Auto-detects your local path and lets you copy the ready-to-use MCP JSON config in one click.
- **Clean, Tested Architecture**: Layered SOLID core with formal `typing.Protocol` contracts, immutable progress events, and **63 automated unit tests**.

---

## 📥 Download (No Python Required)

Grab the standalone package for your operating system from:
👉 **[GitHub Releases](https://github.com/hadelrachid/update-project/releases)**

- **Windows**: `UpdateProject-windows-x64.zip`
- **Linux**: `UpdateProject-linux-x64.tar.gz`
- **macOS**: `UpdateProject-macos-arm64.zip`

---

## 💻 Running from Source

### 1. Setup
```bash
git clone https://github.com/hadelrachid/update-project.git
cd update-project
pip install -r requirements.txt
```

### 2. Desktop GUI Mode
```bash
python main.py
```
- **Packer & Audit Tab**: Open any project folder, choose your profile (`audit` or `dist`), check/uncheck folders in the tree, and export `.txt` + `.zip`.
- **Exception Rules Tab**: Customize and persist global ignore patterns.
- **AI Integration (MCP) Tab**: Copy the auto-generated MCP JSON config with one click.

### 3. Command-Line Mode (CLI)
```bash
# Full audit profile respecting .gitignore (keeps tests and documentation)
python main.py "/path/to/your/project" --profile audit --gitignore

# Split large repositories into ~150 KB parts
python main.py "/path/to/your/project" --profile audit --gitignore --max-kb 150

# Lean distribution profile (optionally disabling secret redaction)
python main.py "/path/to/your/project" --profile dist --gitignore --no-scrub

# Run directly on the current working directory
python main.py --cli --gitignore

# Check version
python main.py --version
```

### 4. MCP Server Mode (`--mcp` — Direct AI Agent Integration)
Zero external dependencies and no API key needed. Add this to your MCP configuration (`mcp_config.json` in Antigravity, `claude_desktop_config.json` in Claude Desktop, or Cursor / VS Code MCP settings):

```json
{
  "mcpServers": {
    "update-project": {
      "command": "python",
      "args": ["/path/to/update-project/main.py", "--mcp"]
    }
  }
}
```
*(If you use the standalone binary, point `command` directly to `UpdateProject.exe` / `UpdateProject` with `"args": ["--mcp"]` — the exact JSON is also available inside the app's **MCP** tab).*

**Tools exposed to AI agents:**
- `get_project_tree` — filtered hierarchical ASCII tree by profile (`audit`/`dist`) and optional subpaths.
- `get_project_stats` — file counts by extension, total size, and largest files.
- `list_project_files` — clean list of relative file paths.
- `get_module_context` — consolidated in-memory source context scoped to specific `subpaths`, with configurable character limits and explicit reporting of omitted files.

**Scope Security (`UPDATE_PROJECT_ALLOWED_ROOTS`):**
- By default (for local convenience), the MCP server can inspect any local directory readable by the process while always blocking symlinks that escape the project root.
- To lock the MCP server down to specific workspaces, set the `UPDATE_PROJECT_ALLOWED_ROOTS` environment variable (`;` separated on Windows, `:` on Linux/macOS).

---

## 🏗️ Architecture

The codebase is organized into 4 decoupled layers (**Entry Points**, **Agent Integration**, **Context & Export**, and **Scanning & Policy**) with zero circular dependencies. Click the diagram below to explore the interactive blueprint:

[![Architecture diagram of hadelrachid/update-project](https://gitdiagram.com/hadelrachid/update-project/diagram.png)](https://gitdiagram.com/hadelrachid/update-project?utm_source=readme&utm_medium=picture)

---

## 🧪 Running Tests

```bash
python -m unittest discover -s tests -t . -v
```

---

## 📄 License

Distributed under the [MIT License](LICENSE). Feel free to use, adapt, and contribute.
