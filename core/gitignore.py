import os
from typing import List, Tuple


def load_gitignore_rules(root_path: str) -> List[Tuple[str, bool, bool]]:
    """
    Lê o arquivo `.gitignore` na raiz do projeto (se existir) e retorna uma lista
    ordenada de tuplas `(pattern, is_negated, is_anchored)`:
      - `is_negated`: True quando começa com `!` (ex: `!keep.log`).
      - `is_anchored`: True quando começa com `/` (ex: `/root.txt` casa apenas na raiz).
    """
    if not root_path:
        return []
    gitignore_path = os.path.join(root_path, ".gitignore")
    if not os.path.isfile(gitignore_path):
        return []

    rules: List[Tuple[str, bool, bool]] = []
    try:
        with open(gitignore_path, "r", encoding="utf-8", errors="ignore") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                is_negated = line.startswith("!")
                if is_negated:
                    line = line[1:].strip()
                is_anchored = line.startswith("/")
                cleaned = line.strip("/")
                if not cleaned:
                    continue
                rules.append((cleaned, is_negated, is_anchored))
    except OSError:
        return []

    return rules


def load_gitignore_patterns(root_path: str) -> List[str]:
    """Compatibilidade: retorna apenas padrões positivos (não-negados) do `.gitignore`."""
    patterns: List[str] = []
    for pat, is_negated, _ in load_gitignore_rules(root_path):
        if not is_negated and pat not in patterns:
            patterns.append(pat)
    return patterns
