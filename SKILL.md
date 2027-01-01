---
name: update-project
description: Pack, map, and audit entire codebases cleanly with automatic secret scrubbing, .gitignore support, token estimation, chunking, and a zero-dependency MCP stdio server.
---

# Update-Project Agent Skill

Use **Update-Project** whenever you need a clean, structured overview of a codebase, a scoped module audit context, or a clean `.zip` archive without noise (`node_modules`, `vendor`, `.git`, nested backups).

## Capabilities

1. **In-Memory MCP Mode (`--mcp`, recommended for AI agents)**
   Start via stdio JSON-RPC 2.0:
   ```bash
   python main.py --mcp
   ```
   Exposed tools:
   - `get_project_tree(path, profile="audit", subpaths=None)` — filtered hierarchical ASCII tree.
   - `get_project_stats(path, profile="audit", top_n=10)` — file counts by extension, total size, and largest files.
   - `list_project_files(path, profile="audit", extensions=None, only_reportable=False)` — clean relative paths.
   - `get_module_context(path, profile="audit", subpaths=None, max_chars=200000)` — consolidated source code in memory with automatic secret redaction and explicit omission reporting when truncated.

2. **CLI Mode (context `.txt` + clean `.zip` on disk)**
   ```bash
   # Full audit context (keeps tests and docs, scrubs secrets, respects .gitignore)
   python main.py "/path/to/project" --profile audit --gitignore

   # Split large projects into chunks (e.g., 150 KB per part)
   python main.py "/path/to/project" --profile audit --gitignore --max-kb 150

   # Lean distribution archive (excludes tests and internal docs)
   python main.py "/path/to/project" --profile dist --gitignore
   ```

## Recommended Agent Workflow

1. Call `get_project_tree` and `get_project_stats` first to understand architecture and spot oversized files.
2. Call `get_module_context` scoped to specific `subpaths` (e.g., `["src/Core/Contracts", "src/Plugins/commerce"]`) instead of dumping an entire monorepo at once.
3. Rely on built-in `SecretScrubber` (enabled by default) to redact API keys, private keys, and tokens before sharing context.
