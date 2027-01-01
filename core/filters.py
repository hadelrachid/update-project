import fnmatch
import os
from typing import Iterable, List, Set, Tuple, Optional, Union
from config.settings import ALLOWED_EXTENSIONS, is_test_file
from config.profiles import ExportProfile, get_profile
from core.gitignore import load_gitignore_patterns

class FileFilter:
    """Implementa o contrato FilePolicy para regras de exclusão e filtragem de arquivos."""
    def __init__(
        self,
        ignore_patterns: Optional[List[str]] = None,
        default_ignore_files: Optional[Set[str]] = None,
        default_ignore_dirs: Optional[Set[str]] = None,
        allowed_extensions: Tuple[str, ...] = ALLOWED_EXTENSIONS,
        profile: Union[str, ExportProfile] = "audit",
        is_test_file_fn: Optional[callable] = is_test_file
    ):
        self.ignore_patterns = list(ignore_patterns) if ignore_patterns else []
        self.default_ignore_files = set(default_ignore_files) if default_ignore_files is not None else set()
        self.default_ignore_dirs = set(default_ignore_dirs) if default_ignore_dirs is not None else set()
        self.allowed_extensions = allowed_extensions
        self.profile_obj: ExportProfile = get_profile(profile)
        self.profile: str = self.profile_obj.name.value
        self.is_test_file_fn = is_test_file_fn

    def should_ignore_file(self, filename: str, is_test: Optional[bool] = None) -> bool:
        if filename in self.default_ignore_files or filename.endswith('.tmp'):
            return True
        for default_pat in self.default_ignore_files:
            if ('*' in default_pat or '?' in default_pat) and fnmatch.fnmatch(filename.lower(), default_pat.lower()):
                return True
        if is_test is None and self.is_test_file_fn:
            is_test = self.is_test_file_fn(filename)
            
        # OCP: Avalia a política do perfil em vez de checar 'if profile == "dist"'
        if is_test and self.profile_obj.exclude_tests:
            return True
            
        for pattern in self.ignore_patterns:
            if fnmatch.fnmatch(filename.lower(), pattern.lower()):
                return True
        return False

    def should_ignore_dir(self, dirname: str) -> bool:
        if dirname in self.default_ignore_dirs:
            return True
        for pattern in self.ignore_patterns:
            if fnmatch.fnmatch(dirname.lower(), pattern.lower()):
                return True
        return False

    def is_allowed_for_report(self, filepath: str) -> bool:
        if not os.path.isfile(filepath):
            return False
        if not filepath.endswith(self.allowed_extensions):
            return False
        if filepath.endswith('.min.css') or filepath.endswith('.min.js'):
            return False
        filename = os.path.basename(filepath)
        if self.should_ignore_file(filename):
            return False
        return True


def create_file_filter(
    profile: Union[str, ExportProfile] = "audit",
    custom_ignore_patterns: Optional[List[str]] = None,
    root_path: str = "",
    disabled_default_patterns: Optional[Iterable[str]] = None,
    respect_gitignore: bool = False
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
        ignore_files.add(f"{project_name}.zip")
        ignore_files.add("project.txt")

    return FileFilter(
        ignore_patterns=combined_patterns,
        default_ignore_files=ignore_files,
        default_ignore_dirs=ignore_dirs,
        allowed_extensions=ALLOWED_EXTENSIONS,
        profile=profile_obj,
        is_test_file_fn=is_test_file
    )
