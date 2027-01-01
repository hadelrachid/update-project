import os
import time
from typing import Optional, Callable
from core.models import FileNode, ScanProgressEvent, Phase
from core.contracts import FilePolicy

class Scanner:
    def __init__(self, root_path: str, file_filter: FilePolicy, is_test_file_fn: Optional[Callable[[str], bool]] = None):
        self.root_path = root_path
        self.total_dirs = 0
        self.total_files = 0
        self.file_filter = file_filter
        self.is_test_file_fn = is_test_file_fn
        self._last_emit_time = 0.0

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
            phase=phase
        )
        progress_callback(event)

    def scan(self, progress_callback: Optional[Callable[[ScanProgressEvent], None]] = None, item_callback=None) -> FileNode:
        self.total_dirs = 0
        self.total_files = 0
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
            items = os.listdir(node.path)
        except PermissionError:
            return

        for item in items:
            full_path = os.path.join(node.path, item)
            rel_path = os.path.relpath(full_path, self.root_path).replace("\\", "/")
            is_dir = os.path.isdir(full_path)
            
            if is_dir:
                try:
                    ignored = self.file_filter.should_ignore_dir(item, rel_path=rel_path)
                except TypeError:
                    ignored = self.file_filter.should_ignore_dir(item)
                if ignored:
                    continue
            else:
                is_test = self.is_test_file_fn(item) if self.is_test_file_fn else None
                try:
                    ignored = self.file_filter.should_ignore_file(item, is_test, rel_path=rel_path)
                except TypeError:
                    ignored = self.file_filter.should_ignore_file(item, is_test)
                if ignored:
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
