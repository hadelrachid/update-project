import os
from typing import List


def load_gitignore_patterns(root_path: str) -> List[str]:
    """
    Lê o arquivo `.gitignore` na raiz do projeto (se existir) e extrai
    padrões compatíveis com `fnmatch` para filtrar arquivos e diretórios.
    """
    if not root_path:
        return []
    gitignore_path = os.path.join(root_path, ".gitignore")
    if not os.path.isfile(gitignore_path):
        return []

    patterns: List[str] = []
    try:
        with open(gitignore_path, "r", encoding="utf-8", errors="ignore") as f:
            for raw_line in f:
                line = raw_line.strip()
                # Ignora linhas vazias, comentários e negações (!)
                if not line or line.startswith("#") or line.startswith("!"):
                    continue
                # Normaliza barra inicial e barra final (ex: "/build/" -> "build")
                cleaned = line.strip("/")
                if not cleaned:
                    continue
                # Se for caminho relativo com subpasta simples, extrai também o nome-base quando seguro
                if cleaned not in patterns:
                    patterns.append(cleaned)
    except OSError:
        return []

    return patterns
