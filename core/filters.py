import os
from typing import Iterable, List, Optional, Set, Tuple, Union

from config.profiles import ExportProfile, get_profile
from config.settings import ALLOWED_EXTENSIONS, is_test_file
from core.filter_pipeline import (
    CustomRulesStage,
    DefaultRulesStage,
    FilterCandidate,
    FilterPipeline,
    GitignoreStage,
    ProfilePolicyStage,
    ReportContentStage,
    ToolOutputStage,
)
from core.gitignore import load_gitignore_rules


class FileFilter:
    """
    Fachada compatível com FilePolicy impulsionada por uma linha de montagem (FilterPipeline).
    Cada verificação ocorre em estações ordenadas e independentes.
    """

    def __init__(
        self,
        ignore_patterns: Optional[List[str]] = None,
        default_ignore_files: Optional[Set[str]] = None,
        default_ignore_dirs: Optional[Set[str]] = None,
        allowed_extensions: Tuple[str, ...] = ALLOWED_EXTENSIONS,
        profile: Union[str, ExportProfile] = "audit",
        is_test_file_fn: Optional[callable] = is_test_file,
        gitignore_rules: Optional[List[Tuple]] = None,
        tool_output_exact: Optional[Set[str]] = None,
        chunk_prefix: Optional[str] = None,
    ):
        self.ignore_patterns = list(ignore_patterns) if ignore_patterns else []
        self.default_ignore_files = set(default_ignore_files) if default_ignore_files is not None else set()
        self.default_ignore_dirs = set(default_ignore_dirs) if default_ignore_dirs is not None else set()
        self.allowed_extensions = tuple(e.lower() for e in allowed_extensions)
        self.profile_obj: ExportProfile = get_profile(profile)
        self.profile: str = self.profile_obj.name.value
        self.is_test_file_fn = is_test_file_fn
        self.gitignore_rules = list(gitignore_rules) if gitignore_rules else []

        # Estações da esteira de verificação (ordem explícita e fácil de estender)
        self._tool_stage = ToolOutputStage(tool_output_exact or set(), chunk_prefix=chunk_prefix)
        self._scan_pipeline = FilterPipeline(
            [
                self._tool_stage,
                DefaultRulesStage(self.default_ignore_dirs, self.default_ignore_files),
                ProfilePolicyStage(self.profile_obj.exclude_tests, is_test_file_fn=self.is_test_file_fn),
                GitignoreStage(self.gitignore_rules),
                CustomRulesStage(self.ignore_patterns),
            ]
        )
        self._report_pipeline = FilterPipeline(
            [
                ReportContentStage(),
                *self._scan_pipeline.stages,
            ]
        )

    def is_tool_output(self, filename: str) -> bool:
        return self._tool_stage.check(FilterCandidate(name=filename, is_dir=False)) is not None

    def get_ignore_reason_for_file(
        self, filename: str, is_test: Optional[bool] = None, rel_path: Optional[str] = None
    ) -> Optional[str]:
        return self._scan_pipeline.evaluate(
            FilterCandidate(name=filename, rel_path=rel_path, is_dir=False, is_test=is_test)
        )

    def get_ignore_reason_for_dir(
        self, dirname: str, rel_path: Optional[str] = None
    ) -> Optional[str]:
        return self._scan_pipeline.evaluate(
            FilterCandidate(name=dirname, rel_path=rel_path, is_dir=True)
        )

    def should_ignore_file(
        self, filename: str, is_test: Optional[bool] = None, rel_path: Optional[str] = None
    ) -> bool:
        return self.get_ignore_reason_for_file(filename, is_test=is_test, rel_path=rel_path) is not None

    def should_ignore_dir(self, dirname: str, rel_path: Optional[str] = None) -> bool:
        return self.get_ignore_reason_for_dir(dirname, rel_path=rel_path) is not None

    def evaluate_for_report(
        self, filepath: str, rel_path: Optional[str] = None
    ) -> Tuple[bool, Optional[str]]:
        filename = os.path.basename(filepath)
        reason = self._report_pipeline.evaluate(
            FilterCandidate(name=filename, rel_path=rel_path, is_dir=False, filepath=filepath)
        )
        return (reason is None), reason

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

    tool_exact: Set[str] = {"project.txt"}
    chunk_prefix: Optional[str] = None
    if root_path:
        project_name = os.path.basename(os.path.normpath(root_path))
        chunk_prefix = project_name
        tool_exact.add(f"{project_name}.txt")
        tool_exact.add(f"{project_name}.zip")

    return FileFilter(
        ignore_patterns=list(custom_ignore_patterns or []),
        default_ignore_files=ignore_files,
        default_ignore_dirs=ignore_dirs,
        allowed_extensions=ALLOWED_EXTENSIONS,
        profile=profile_obj,
        is_test_file_fn=is_test_file,
        gitignore_rules=gitignore_rules,
        tool_output_exact=tool_exact,
        chunk_prefix=chunk_prefix,
    )
