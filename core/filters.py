import fnmatch
import os
from typing import Iterable, List, Optional, Set, Tuple, Union

from config.profiles import ExportProfile, get_profile
from config.settings import ALLOWED_EXTENSIONS, is_test_file
from core.fs_utils import is_text_file
from core.gitignore import load_gitignore_rules


def _matches_pattern(name: str, rel_path: Optional[str], pattern: str) -> bool:
    pat = pattern.strip().replace("\\", "/").lower()
    if not pat:
        return False
    name_low = name.lower()
    rel_low = rel_path.replace("\\", "/").strip("/").lower() if rel_path else ""

    if "/" in pat:
        if not rel_low:
            return False
        return fnmatch.fnmatch(rel_low, pat) or fnmatch.fnmatch(rel_low, f"*/{pat}")

    if fnmatch.fnmatch(name_low, pat):
        return True
    if rel_low and fnmatch.fnmatch(rel_low, pat):
        return True
    return False


class FileFilter:
    """Implementa o contrato FilePolicy para regras de exclusão e filtragem de arquivos."""

    def __init__(
        self,
        ignore_patterns: Optional[List[str]] = None,
        default_ignore_files: Optional[Set[str]] = None,
        default_ignore_dirs: Optional[Set[str]] = None,
        allowed_extensions: Tuple[str, ...] = ALLOWED_EXTENSIONS,
        profile: Union[str, ExportProfile] = "audit",
        is_test_file_fn: Optional[callable] = is_test_file,
        gitignore_rules: Optional[List[Tuple[str, bool]]] = None,
        tool_output_patterns: Optional[Set[str]] = None,
    ):
        self.ignore_patterns = list(ignore_patterns) if ignore_patterns else []
        self.default_ignore_files = set(default_ignore_files) if default_ignore_files is not None else set()
        self.default_ignore_dirs = set(default_ignore_dirs) if default_ignore_dirs is not None else set()
        self.allowed_extensions = tuple(e.lower() for e in allowed_extensions)
        self.profile_obj: ExportProfile = get_profile(profile)
        self.profile: str = self.profile_obj.name.value
        self.is_test_file_fn = is_test_file_fn
        self.gitignore_rules: List[Tuple[str, bool]] = list(gitignore_rules) if gitignore_rules else []
        self.tool_output_patterns: Set[str] = set(tool_output_patterns) if tool_output_patterns else set()

    def is_tool_output(self, filename: str) -> bool:
        """Indica se o arquivo é um artefato de saída gerado pelo próprio Update-Project."""
        if filename.lower().endswith(".tmp"):
            return True
        for pat in self.tool_output_patterns:
            if _matches_pattern(filename, None, pat):
                return True
        return False

    def _matches_gitignore(self, name: str, rel_path: Optional[str]) -> bool:
        """Avalia regras do .gitignore em ordem (suporta negação `!keep.log`)."""
        ignored = False
        for pat, is_negated in self.gitignore_rules:
            if _matches_pattern(name, rel_path, pat):
                ignored = not is_negated
        return ignored

    def get_ignore_reason_for_file(
        self, filename: str, is_test: Optional[bool] = None, rel_path: Optional[str] = None
    ) -> Optional[str]:
        if filename.lower().endswith(".tmp") or self.is_tool_output(filename):
            return "artefato de saída"
        if filename in self.default_ignore_files:
            return "regra padrão"
        for default_pat in self.default_ignore_files:
            if ("*" in default_pat or "?" in default_pat) and _matches_pattern(filename, rel_path, default_pat):
                return "regra padrão"
        if is_test is None and self.is_test_file_fn:
            is_test = self.is_test_file_fn(filename)
        if is_test and self.profile_obj.exclude_tests:
            return "perfil dist"
        if self._matches_gitignore(filename, rel_path):
            return ".gitignore"
        for pattern in self.ignore_patterns:
            if _matches_pattern(filename, rel_path, pattern):
                return "regra personalizada"
        return None

    def get_ignore_reason_for_dir(
        self, dirname: str, rel_path: Optional[str] = None
    ) -> Optional[str]:
        if dirname in self.default_ignore_dirs:
            return "regra padrão"
        if self._matches_gitignore(dirname, rel_path):
            return ".gitignore"
        for pattern in self.ignore_patterns:
            if _matches_pattern(dirname, rel_path, pattern):
                return "regra personalizada"
        return None

    def should_ignore_file(
        self, filename: str, is_test: Optional[bool] = None, rel_path: Optional[str] = None
    ) -> bool:
        return self.get_ignore_reason_for_file(filename, is_test=is_test, rel_path=rel_path) is not None

    def should_ignore_dir(self, dirname: str, rel_path: Optional[str] = None) -> bool:
        return self.get_ignore_reason_for_dir(dirname, rel_path=rel_path) is not None

    def evaluate_for_report(
        self, filepath: str, rel_path: Optional[str] = None
    ) -> Tuple[bool, Optional[str]]:
        """
        Avalia se o arquivo pode entrar no relatório textual e retorna (permitido, motivo_exclusao).
        Usa detecção de texto por conteúdo (sem depender apenas de lista fixa de extensões).
        """
        if not os.path.isfile(filepath):
            return False, "não é arquivo"

        low_path = filepath.lower()
        if low_path.endswith(".min.css") or low_path.endswith(".min.js"):
            return False, "minificado"

        filename = os.path.basename(filepath)
        ignore_reason = self.get_ignore_reason_for_file(filename, rel_path=rel_path)
        if ignore_reason is not None:
            return False, ignore_reason

        if not is_text_file(filepath):
            return False, "binário"

        return True, None

    def is_allowed_for_report(self, filepath: str, rel_path: Optional[str] = None) -> bool:
        allowed, _ = self.evaluate_for_report(filepath, rel_path=rel_path)
        return allowed


def create_file_filter(
    profile: Union[str, ExportProfile] = "audit",
    custom_ignore_patterns: Optional[List[str]] = None,
    root_path: str = "",
    disabled_default_patterns: Optional[Iterable[str]] = None,
    respect_gitignore: bool = False,
) -> FileFilter:
    """Fábrica centralizada para garantir paridade total entre CLI e GUI."""
    profile_obj = get_profile(profile)
    ignore_dirs = set(profile_obj.ignore_dirs)
    ignore_files = set(profile_obj.ignore_files)

    if disabled_default_patterns:
        disabled_lower = {str(p).strip().lower() for p in disabled_default_patterns if str(p).strip()}
        ignore_dirs = {d for d in ignore_dirs if d.lower() not in disabled_lower}
        ignore_files = {f for f in ignore_files if f.lower() not in disabled_lower}

    gitignore_rules = load_gitignore_rules(root_path) if (respect_gitignore and root_path) else []

    tool_outputs: Set[str] = {"project.txt"}
    if root_path:
        project_name = os.path.basename(os.path.normpath(root_path))
        tool_outputs.add(f"{project_name}.txt")
        tool_outputs.add(f"{project_name}_part*.txt")
        tool_outputs.add(f"{project_name}.zip")
        ignore_files.update(tool_outputs)

    return FileFilter(
        ignore_patterns=list(custom_ignore_patterns or []),
        default_ignore_files=ignore_files,
        default_ignore_dirs=ignore_dirs,
        allowed_extensions=ALLOWED_EXTENSIONS,
        profile=profile_obj,
        is_test_file_fn=is_test_file,
        gitignore_rules=gitignore_rules,
        tool_output_patterns=tool_outputs,
    )
