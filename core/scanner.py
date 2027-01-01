import os
import time
from typing import Callable, List, Optional, Tuple

from core.contracts import FilePolicy
from core.models import FileNode, Phase, ScanProgressEvent


class Scanner:
    def __init__(self, root_path: str, file_filter: FilePolicy, is_test_file_fn: Optional[Callable[[str], bool]] = None):
        self.root_path = root_path
        self._real_root = os.path.realpath(root_path)
        self.total_dirs = 0
        self.total_files = 0
        self.ignored_items: List[Tuple[str, str]] = []
        self.file_filter = file_filter
        self.is_test_file_fn = is_test_file_fn
        self._last_emit_time = 0.0
        self._visited_real_dirs: set = set()

    def _notify_progress(self, progress_callback, current_item: str, phase: Phase = Phase.SCANNING, force: bool = False):
        if not progress_callback:
            return
        now = time.monotonic()
        if not force and (now - self._last_emit_time) < 0.035:
            return
        self._last_emit_time = now
        event = ScanProgressEvent(
            total_dirs=self.total_dirs,
            total_files=self.total_files,
            current_item=current_item,
            phase=phase,
        )
        progress_callback(event)

    def _is_within_root(self, candidate_path: str) -> bool:
        try:
            real_target = os.path.realpath(candidate_path)
            return os.path.commonpath([self._real_root, real_target]) == self._real_root
        except (ValueError, OSError):
            return False

    def scan(self, progress_callback: Optional[Callable[[ScanProgressEvent], None]] = None, item_callback=None) -> FileNode:
        self._real_root = os.path.realpath(self.root_path)
        self._visited_real_dirs = {self._real_root}
        self.total_dirs = 0
        self.total_files = 0
        self.ignored_items = []
        self._last_emit_time = 0.0
        root_name = os.path.basename(os.path.normpath(self.root_path))
        root_node = FileNode(root_name, self.root_path, is_dir=True)
        if item_callback:
            item_callback("", self.root_path, True, root_name)

        self._notify_progress(progress_callback, root_name, phase=Phase.SCANNING, force=True)
        self._build_tree(root_node, progress_callback, item_callback)
        root_node.sort_children()
        self._notify_progress(progress_callback, root_name, phase=Phase.COMPLETED, force=True)
        return root_node

    def _build_tree(self, node: FileNode, progress_callback=None, item_callback=None):
        try:
            items = sorted(os.listdir(node.path))
        except PermissionError:
            rel_dir = os.path.relpath(node.path, self.root_path).replace("\\", "/")
            label = f"{rel_dir}/" if rel_dir != "." else "./"
            self.ignored_items.append((label, "erro de permissão"))
            return

        for item in items:
            full_path = os.path.join(node.path, item)
            rel_path = os.path.relpath(full_path, self.root_path).replace("\\", "/")
            is_link = os.path.islink(full_path)
            is_dir = os.path.isdir(full_path)

            if is_link:
                if not self._is_within_root(full_path):
                    label = f"{rel_path}/" if is_dir else rel_path
                    self.ignored_items.append((label, "symlink fora do projeto"))
                    continue
                if is_dir:
                    real_dir = os.path.realpath(full_path)
                    if real_dir in self._visited_real_dirs:
                        self.ignored_items.append((f"{rel_path}/", "symlink cíclico"))
                        continue
                    self._visited_real_dirs.add(real_dir)

            if is_dir:
                reason = None
                if hasattr(self.file_filter, "get_ignore_reason_for_dir"):
                    reason = self.file_filter.get_ignore_reason_for_dir(item, rel_path=rel_path)
                else:
                    try:
                        ignored = self.file_filter.should_ignore_dir(item, rel_path=rel_path)
                    except TypeError:
                        ignored = self.file_filter.should_ignore_dir(item)
                    if ignored:
                        reason = "regra de exclusão"
                if reason is not None:
                    self.ignored_items.append((f"{rel_path}/", reason))
                    continue
            else:
                is_test = self.is_test_file_fn(item) if self.is_test_file_fn else None
                reason = None
                if hasattr(self.file_filter, "get_ignore_reason_for_file"):
                    reason = self.file_filter.get_ignore_reason_for_file(item, is_test=is_test, rel_path=rel_path)
                else:
                    try:
                        ignored = self.file_filter.should_ignore_file(item, is_test, rel_path=rel_path)
                    except TypeError:
                        ignored = self.file_filter.should_ignore_file(item, is_test)
                    if ignored:
                        reason = "regra de exclusão"
                if reason is not None:
                    # Não polui o manifesto com os próprios arquivos de saída do Update-Project
                    if reason != "artefato de saída":
                        self.ignored_items.append((rel_path, reason))
                    continue

            size_bytes = 0
            is_reportable = False
            if not is_dir:
                try:
                    size_bytes = os.path.getsize(full_path)
                except OSError:
                    size_bytes = 0
                try:
                    is_reportable = self.file_filter.is_allowed_for_report(full_path, rel_path=rel_path)
                except TypeError:
                    is_reportable = self.file_filter.is_allowed_for_report(full_path)

            child_node = FileNode(item, full_path, is_dir, size_bytes=size_bytes, is_reportable=is_reportable)
            node.add_child(child_node)

            if is_dir:
                self.total_dirs += 1
                self._notify_progress(progress_callback, f"Pasta: {item}", phase=Phase.SCANNING)
                if item_callback:
                    item_callback(node.path, full_path, True, item)
                self._build_tree(child_node, progress_callback, item_callback)
            else:
                self.total_files += 1
                self._notify_progress(progress_callback, f"Arquivo: {item}", phase=Phase.SCANNING)
                if item_callback:
                    item_callback(node.path, full_path, False, item)
