import os
import time
import zipfile
from typing import Set, Callable, Optional
from core.contracts import FilePolicy
from core.fs_utils import atomic_replace, safe_remove

class Compressor:
    """Implementa CompressorProtocol para criar pacotes ZIP com integridade atômica."""
    ALREADY_COMPRESSED_EXTS = {
        '.zip', '.rar', '.7z', '.gz', '.tgz', '.bz2', '.xz', '.wpress',
        '.png', '.jpg', '.jpeg', '.gif', '.webp', '.avif', '.ico',
        '.mp4', '.mkv', '.avi', '.mov', '.webm', '.mp3', '.ogg', '.flac',
        '.woff', '.woff2', '.ttf', '.eot', '.pdf', '.swf', '.pyc', '.whl'
    }

    def compress(
        self,
        root_path: str,
        selected_paths: Set[str],
        file_filter: FilePolicy,
        output_zip_path: str,
        progress_callback: Optional[Callable[[int, int, str], None]] = None
    ) -> bool:
        """
        Cria o arquivo ZIP de forma atômica e resiliente.
        Retorna True se o arquivo foi criado com sucesso, ou False se nenhum arquivo foi compactado.
        """
        real_root = os.path.realpath(root_path)

        def _is_within_root(candidate_path: str) -> bool:
            try:
                real_target = os.path.realpath(candidate_path)
                return os.path.commonpath([real_root, real_target]) == real_root
            except (ValueError, OSError):
                return False

        files_to_zip = []
        prep_count = 0
        for root, dirs, files in os.walk(root_path):
            rel_root_dir = os.path.relpath(root, root_path).replace("\\", "/")
            kept_dirs = []
            for d in dirs:
                d_full = os.path.join(root, d)
                if os.path.islink(d_full) and not _is_within_root(d_full):
                    continue
                d_rel = d if rel_root_dir == "." else f"{rel_root_dir}/{d}"
                try:
                    ignored_d = file_filter.should_ignore_dir(d, rel_path=d_rel)
                except TypeError:
                    ignored_d = file_filter.should_ignore_dir(d)
                if not ignored_d:
                    kept_dirs.append(d)
            dirs[:] = kept_dirs

            for file in files:
                file_path = os.path.join(root, file)
                if os.path.islink(file_path) and not _is_within_root(file_path):
                    continue
                f_rel = file if rel_root_dir == "." else f"{rel_root_dir}/{file}"
                prep_count += 1
                
                if progress_callback and (prep_count == 1 or prep_count % 50 == 0):
                    progress_callback(0, 0, f"Preparando ZIP ({prep_count} verificados): {file}")
                
                try:
                    ignored_f = file_filter.should_ignore_file(file, rel_path=f_rel)
                except TypeError:
                    ignored_f = file_filter.should_ignore_file(file)
                if ignored_f:
                    continue
                
                if file_path in selected_paths:
                    if file_path.endswith('.tmp') or os.path.abspath(file_path) == os.path.abspath(output_zip_path):
                        continue
                    arcname = os.path.relpath(file_path, root_path)
                    files_to_zip.append((file_path, arcname))
        
        total_zip = len(files_to_zip)
        if total_zip == 0:
            if progress_callback:
                progress_callback(0, 0, "Nenhum arquivo selecionado para compactação.")
            return False

        temp_zip_path = output_zip_path + ".tmp"
        last_emit = 0.0
        zip_count = 0
        
        try:
            with zipfile.ZipFile(temp_zip_path, 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as zipf:
                for file_path, arcname in files_to_zip:
                    zip_count += 1
                    now = time.monotonic()
                    if progress_callback and (zip_count == 1 or zip_count == total_zip or (now - last_emit) >= 0.035):
                        last_emit = now
                        progress_callback(zip_count, total_zip, arcname)
                    
                    ext = os.path.splitext(file_path)[1].lower()
                    compress_type = zipfile.ZIP_STORED if ext in self.ALREADY_COMPRESSED_EXTS else zipfile.ZIP_DEFLATED
                    zipf.write(file_path, arcname, compress_type=compress_type)

            atomic_replace(temp_zip_path, output_zip_path)
            return True
            
        except Exception:
            safe_remove(temp_zip_path)
            raise
