import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from core.fs_utils import atomic_replace, safe_remove


class TestFsUtils(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="test_fs_utils_")

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_atomic_replace_retries_on_transient_winerror_32(self):
        src = os.path.join(self.test_dir, "report.txt.tmp")
        dst = os.path.join(self.test_dir, "report.txt")
        with open(src, "w", encoding="utf-8") as f:
            f.write("conteudo novo")

        real_replace = os.replace
        attempts = {"count": 0}

        def flaky_replace(a, b):
            attempts["count"] += 1
            if attempts["count"] < 3:
                err = PermissionError(13, "Sharing violation")
                err.winerror = 32
                raise err
            return real_replace(a, b)

        with patch("core.fs_utils.os.replace", side_effect=flaky_replace), patch("core.fs_utils.time.sleep"):
            atomic_replace(src, dst, retries=5, base_delay=0.01)

        self.assertEqual(attempts["count"], 3)
        self.assertTrue(os.path.exists(dst))
        self.assertFalse(os.path.exists(src))
        with open(dst, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "conteudo novo")

    def test_atomic_replace_falls_back_to_copyfile_when_replace_always_locked(self):
        src = os.path.join(self.test_dir, "report.txt.tmp")
        dst = os.path.join(self.test_dir, "report.txt")
        with open(src, "w", encoding="utf-8") as f:
            f.write("conteudo fallback")

        def always_locked(a, b):
            err = PermissionError(13, "File in use")
            err.winerror = 32
            raise err

        with patch("core.fs_utils.os.replace", side_effect=always_locked), patch("core.fs_utils.time.sleep"):
            atomic_replace(src, dst, retries=3, base_delay=0.01)

        self.assertTrue(os.path.exists(dst))
        self.assertFalse(os.path.exists(src))
        with open(dst, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "conteudo fallback")

    def test_safe_remove_deletes_existing_and_ignores_missing(self):
        tmp = os.path.join(self.test_dir, "temp.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("x")
        safe_remove(tmp)
        self.assertFalse(os.path.exists(tmp))
        # Não deve falhar se já não existir
        safe_remove(tmp)


if __name__ == "__main__":
    unittest.main()
