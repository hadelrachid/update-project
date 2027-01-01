import fnmatch
import os
import re
from dataclasses import dataclass
from typing import List, Optional, Protocol, Set, Tuple

from core.fs_utils import is_text_file


@dataclass(frozen=True, slots=True)
class FilterCandidate:
    """Item que percorre as estações da esteira de verificação (FilterPipeline)."""
    name: str
    rel_path: Optional[str] = None
    is_dir: bool = False
    is_test: Optional[bool] = None
    filepath: Optional[str] = None


def match_glob(name: str, rel_path: Optional[str], pattern: str, anchored: bool = False) -> bool:
    """Compara nome/caminho relativo contra padrão glob, respeitando ancoragem na raiz (`/root.txt`)."""
    pat = pattern.strip().replace("\\", "/").lower()
    if not pat:
        return False
    name_low = name.lower()
    rel_low = rel_path.replace("\\", "/").strip("/").lower() if rel_path else ""

    if anchored:
        target = rel_low or name_low
        return fnmatch.fnmatch(target, pat)

    if "/" in pat:
        if not rel_low:
            return False
        return fnmatch.fnmatch(rel_low, pat) or fnmatch.fnmatch(rel_low, f"*/{pat}")

    if fnmatch.fnmatch(name_low, pat):
        return True
    if rel_low and fnmatch.fnmatch(rel_low, pat):
        return True
    return False


class FilterStage(Protocol):
    """Estação individual da esteira de filtragem. Retorna None (passa) ou o motivo da rejeição."""
    def check(self, item: FilterCandidate) -> Optional[str]:
        ...


class ToolOutputStage:
    """Estação 1: Bloqueia artefatos gerados pelo próprio Update-Project (.tmp, project.txt, _partN.txt)."""

    def __init__(self, exact_outputs: Set[str], chunk_prefix: Optional[str] = None):
        self.exact_outputs = {p.lower() for p in exact_outputs}
        self.chunk_regex = (
            re.compile(rf"^{re.escape(chunk_prefix.lower())}_part\d+\.txt$")
            if chunk_prefix
            else None
        )

    def check(self, item: FilterCandidate) -> Optional[str]:
        if item.is_dir:
            return None
        low = item.name.lower()
        if low.endswith(".tmp") or low in self.exact_outputs:
            return "artefato de saída"
        if self.chunk_regex and self.chunk_regex.match(low):
            return "artefato de saída"
        return None


class DefaultRulesStage:
    """Estação 2: Aplica diretórios e arquivos ignorados por padrão (.git, vendor, .env.*, *.pem)."""

    def __init__(self, default_dirs: Set[str], default_files: Set[str]):
        self.default_dirs = default_dirs
        self.default_files = default_files

    def check(self, item: FilterCandidate) -> Optional[str]:
        if item.is_dir:
            if item.name in self.default_dirs:
                return "regra padrão"
            return None

        if item.name in self.default_files:
            return "regra padrão"
        for pat in self.default_files:
            if ("*" in pat or "?" in pat) and match_glob(item.name, item.rel_path, pat):
                return "regra padrão"
        return None


class ProfilePolicyStage:
    """Estação 3: Aplica a política do perfil ativo (ex: perfil 'dist' exclui arquivos de teste)."""

    def __init__(self, exclude_tests: bool, is_test_file_fn: Optional[callable] = None):
        self.exclude_tests = exclude_tests
        self.is_test_file_fn = is_test_file_fn

    def check(self, item: FilterCandidate) -> Optional[str]:
        if item.is_dir or not self.exclude_tests:
            return None
        is_test = item.is_test
        if is_test is None and self.is_test_file_fn:
            is_test = self.is_test_file_fn(item.name)
        if is_test:
            return "perfil dist"
        return None


class GitignoreStage:
    """Estação 4: Avalia regras do .gitignore em ordem (suporta `/raiz`, subcaminhos e `!negação`)."""

    def __init__(self, rules: List[Tuple[str, bool, bool]]):
        self.rules = list(rules)

    def check(self, item: FilterCandidate) -> Optional[str]:
        if not self.rules:
            return None
        ignored = False
        for rule in self.rules:
            if len(rule) == 3:
                pat, is_negated, is_anchored = rule
            else:
                pat, is_negated = rule
                is_anchored = False
            if match_glob(item.name, item.rel_path, pat, anchored=is_anchored):
                ignored = not is_negated
        return ".gitignore" if ignored else None


class CustomRulesStage:
    """Estação 5: Aplica padrões personalizados configurados pelo usuário na GUI/CLI/MCP."""

    def __init__(self, patterns: List[str]):
        self.patterns = list(patterns)

    def check(self, item: FilterCandidate) -> Optional[str]:
        for pat in self.patterns:
            if match_glob(item.name, item.rel_path, pat):
                return "regra personalizada"
        return None


class ReportContentStage:
    """Estação 6 (somente relatório textual): rejeita arquivos inexistentes, minificados e binários."""

    def check(self, item: FilterCandidate) -> Optional[str]:
        if item.is_dir or not item.filepath:
            return None
        if not os.path.isfile(item.filepath):
            return "não é arquivo"
        low = item.filepath.lower()
        if low.endswith(".min.css") or low.endswith(".min.js"):
            return "minificado"
        if not is_text_file(item.filepath):
            return "binário"
        return None


class FilterPipeline:
    """
    Linha de montagem (esteira) sequencial de verificação de arquivos e pastas.
    Cada estação verifica um critério e para imediatamente com o motivo exato se rejeitar.
    """

    def __init__(self, stages: List[FilterStage]):
        self.stages = list(stages)

    def evaluate(self, item: FilterCandidate) -> Optional[str]:
        for stage in self.stages:
            reason = stage.check(item)
            if reason is not None:
                return reason
        return None
