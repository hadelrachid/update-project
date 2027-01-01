import fnmatch
import os
from typing import Iterable, List, Optional, Set, Tuple, Union

from config.profiles import ExportProfile, get_profile
from config.settings import ALLOWED_EXTENSIONS, is_test_file
from core.fs_utils import is_text_file
from core.gitignore import load_gitignore_patterns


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
    ):
        self.ignore_patterns = list(ignore_patterns) if ignore_patterns else []
        self.default_ignore_files = set(default_ignore_files) if default_ignore_files is not None else set()
        self.default_ignore_dirs = set(default_ignore_dirs) if default_ignore_dirs is not None else set()
        self.allowed_extensions = tuple(e.lower() for e in allowed_extensions)
        self.profile_obj: ExportProfile = get_profile(profile)
        self.profile: str = self.profile_obj.name.value
        self.is_test_file_fn = is_test_file_fn

    def should_ignore_file(
        self, filename: str, is_test: Optional[bool] = None, rel_path: Optional[str] = None
    ) -> bool:
        if filename in self.default_ignore_files or filename.lower().endswith(".tmp"):
            return True
        for default_pat in self.default_ignore_files:
            if ("*" in default_pat or "?" in default_pat) and _matches_pattern(filename, rel_path, default_pat):
                return True
        if is_test is None and self.is_test_file_fn:
            is_test = self.is_test_file_fn(filename)

        # OCP: Avalia a política do perfil em vez de checar 'if profile == "dist"'
        if is_test and self.profile_obj.exclude_tests:
            return True

        for pattern in self.ignore_patterns:
            if _matches_pattern(filename, rel_path, pattern):
                return True
        return False

    def should_ignore_dir(self, dirname: str, rel_path: Optional[str] = None) -> bool:
        if dirname in self.default_ignore_dirs:
            return True
        for pattern in self.ignore_patterns:
            if _matches_pattern(dirname, rel_path, pattern):
                return True
        return False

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
        if self.should_ignore_file(filename, rel_path=rel_path):
            return False, "regra de exclusão"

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

    combined_patterns = list(custom_ignore_patterns or [])
    if respect_gitignore and root_path:
        for pat in load_gitignore_patterns(root_path):
            if pat not in combined_patterns:
                combined_patterns.append(pat)

    if root_path:
        project_name = os.path.basename(os.path.normpath(root_path))
        ignore_files.add(f"{project_name}.txt")
        ignore_files.add(f"{project_name}_part*.txt")
        ignore_files.add(f"{project_name}.zip")
        ignore_files.add("project.txt")

    return FileFilter(
        ignore_patterns=combined_patterns,
        default_ignore_files=ignore_files,
        default_ignore_dirs=ignore_dirs,
        allowed_extensions=ALLOWED_EXTENSIONS,
        profile=profile_obj,
        is_test_file_fn=is_test_file,
    )
