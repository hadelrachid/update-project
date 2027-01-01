---
name: update-project
description: Pack, map, and audit entire codebases cleanly with a unified integrity manifesto, universal text detection, secret scrubbing, .gitignore support, chunking, and a zero-dependency MCP stdio server.
---

# Update-Project Agent Skill

Use **Update-Project** whenever you need a clean, verifiable overview of a codebase, a scoped module audit context, or a clean `.zip` archive without noise (`node_modules`, `vendor`, `.git`, nested backups).

## Capabilities

1. **In-Memory MCP Mode (`--mcp`, recommended for AI agents)**
   Start via stdio JSON-RPC 2.0:
   ```bash
   python main.py --mcp
   ```
   Exposed tools (all accept `profile="audit"|"dist"`, `custom_ignore_patterns=[]`, `subpaths=None`, `respect_gitignore=True`):
   - `get_project_tree(path, profile="audit", custom_ignore_patterns=None, subpaths=None, respect_gitignore=True)` — filtered hierarchical ASCII tree.
   - `get_project_stats(path, profile="audit", custom_ignore_patterns=None, subpaths=None, respect_gitignore=True, top_n=10)` — file counts by extension, total size, and largest files.
   - `list_project_files(path, profile="audit", custom_ignore_patterns=None, subpaths=None, respect_gitignore=True, extensions=None, only_reportable=False)` — clean relative paths.
   - `get_module_context(path, profile="audit", custom_ignore_patterns=None, subpaths=None, respect_gitignore=True, max_chars=200000, include_tree=True, start_line=None, end_line=None)` — consolidated source code in memory + structured `INTEGRITY_MANIFEST_JSON` with completeness status, omitted items with reasons, redacted lines, and line-range pagination for large files.

2. **CLI Mode (context `.txt` + clean `.zip` on disk)**
   ```bash
   # Full audit context (keeps tests and docs, scrubs secrets, respects .gitignore)
   python main.py "/path/to/project" --profile audit --gitignore

   # Split large projects into chunks with continuity headers (e.g., 150 KB per part)
   python main.py "/path/to/project" --profile audit --gitignore --max-kb 150

   # Lean distribution archive (excludes tests and internal docs)
   python main.py "/path/to/project" --profile dist --gitignore

   # Run directly on the current directory
   python main.py --cli --gitignore
   ```

## Recommended Agent Workflow

1. Call `get_project_tree` and `get_project_stats` first to understand architecture and spot oversized files.
2. Call `get_module_context` scoped to specific `subpaths` (e.g., `["src/Core/Contracts", "src/Plugins/commerce"]`). For very large single files, paginate with `start_line` and `end_line`.
3. Inspect `INTEGRITY_MANIFEST_JSON` to verify `completeness`, `omitted_items`, `redacted_files`, and `encoding_warnings` before making audit claims.
