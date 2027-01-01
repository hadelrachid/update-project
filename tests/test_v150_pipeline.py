import json
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from core.context_builder import ContextBuilder
from core.filter_pipeline import FilterCandidate, FilterPipeline, GitignoreStage, ToolOutputStage
from core.filters import create_file_filter
from core.mcp_server import DEFAULT_PROTOCOL_VERSION, McpServer
from core.report import ReportGenerator
from core.security import SecretScrubber


class TestV150PipelineAndHardening(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="test_v150_")

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_anchored_gitignore_rule_only_matches_root(self):
        with open(os.path.join(self.test_dir, ".gitignore"), "w", encoding="utf-8") as f:
            f.write("/root.txt\n")

        file_filter = create_file_filter(profile="audit", root_path=self.test_dir, respect_gitignore=True)
        self.assertTrue(file_filter.should_ignore_file("root.txt", rel_path="root.txt"))
        self.assertFalse(file_filter.should_ignore_file("root.txt", rel_path="sub/root.txt"))

    def test_filter_pipeline_runs_stages_in_order(self):
        pipeline = FilterPipeline(
            [
                ToolOutputStage({"project.txt"}, chunk_prefix="demo"),
                GitignoreStage([("*.log", False, False), ("keep.log", True, False)]),
            ]
        )
        self.assertEqual(pipeline.evaluate(FilterCandidate(name="demo_part1.txt")), "artefato de saída")
        self.assertIsNone(pipeline.evaluate(FilterCandidate(name="demo_part_notes.txt")))
        self.assertEqual(pipeline.evaluate(FilterCandidate(name="app.log")), ".gitignore")
        self.assertIsNone(pipeline.evaluate(FilterCandidate(name="keep.log")))

    def test_safe_chunk_cleanup_preserves_user_files_and_cleans_numbered_parts(self):
        src = os.path.join(self.test_dir, "app.py")
        user_notes = os.path.join(self.test_dir, "out_part_notes.txt")
        old_part2 = os.path.join(self.test_dir, "out_part2.txt")
        out_txt = os.path.join(self.test_dir, "out.txt")

        with open(src, "w", encoding="utf-8") as f:
            f.write("print('ok')\n")
        with open(user_notes, "w", encoding="utf-8") as f:
            f.write("minhas anotacoes pessoais\n")
        with open(old_part2, "w", encoding="utf-8") as f:
            f.write("parte antiga\n")

        file_filter = create_file_filter(profile="audit", root_path=self.test_dir)
        # Exporta SEM --max-kb: ainda deve limpar out_part2.txt e PRESERVAR out_part_notes.txt
        ReportGenerator().generate(self.test_dir, {src}, file_filter, out_txt)

        self.assertTrue(os.path.exists(user_notes))
        self.assertFalse(os.path.exists(old_part2))

    def test_multiline_pem_redaction_preserves_line_numbers_and_new_secret_patterns(self):
        sample = (
            "line 1\n"
            "-----BEGIN RSA PRIVATE KEY-----\n"
            "MIIEowIBAAKCAQEAline3\n"
            "line4secretkeydata\n"
            "-----END RSA PRIVATE KEY-----\n"
            "def target_func():\n"
            "    return 42\n"
            "TOKEN=tok_unquoted_999\n"
            '{"senha": "minha_senha_ptbr"}\n'
            "Authorization: Basic dXNlcjpwYXNzMTIz\n"
        )
        sanitized, count, lines = SecretScrubber.scrub_with_details(sample)
        self.assertEqual(count, 4)
        # Verifica que 'def target_func():' continua EXATAMENTE na linha 6 (índice 5)!
        sanitized_lines = sanitized.splitlines()
        self.assertEqual(sanitized_lines[5], "def target_func():")
        self.assertNotIn("tok_unquoted_999", sanitized)
        self.assertNotIn("minha_senha_ptbr", sanitized)
        self.assertNotIn("dXNlcjpwYXNzMTIz", sanitized)
        self.assertIn("[REDACTED_BASIC_AUTH]", sanitized)

    def test_scanner_records_permission_error_as_parcial(self):
        ok_file = os.path.join(self.test_dir, "ok.py")
        locked_dir = os.path.join(self.test_dir, "restrita")
        os.makedirs(locked_dir, exist_ok=True)
        with open(ok_file, "w", encoding="utf-8") as f:
            f.write("print('ok')\n")

        real_listdir = os.listdir

        def guarded_listdir(p):
            if os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(locked_dir)):
                raise PermissionError("Acesso negado simulado")
            return real_listdir(p)

        file_filter = create_file_filter(profile="audit", root_path=self.test_dir)
        out_txt = os.path.join(self.test_dir, "out.txt")
        with patch("core.scanner.os.listdir", side_effect=guarded_listdir):
            meta = ReportGenerator().generate(self.test_dir, {ok_file}, file_filter, out_txt)

        self.assertEqual(meta["integrity"]["completeness"], "PARCIAL")
        omitted_map = {item["path"]: item["reason"] for item in meta["integrity"]["omitted_items"]}
        self.assertEqual(omitted_map.get("restrita/"), "erro de permissão")

    def test_pagination_marks_parcial_and_rejects_multiple_files(self):
        f1 = os.path.join(self.test_dir, "big.py")
        f2 = os.path.join(self.test_dir, "other.py")
        with open(f1, "w", encoding="utf-8") as f:
            for i in range(1, 31):
                f.write(f"x_{i} = {i}\n")
        with open(f2, "w", encoding="utf-8") as f:
            f.write("y = 1\n")

        file_filter = create_file_filter(profile="audit", root_path=self.test_dir)
        builder = ContextBuilder()

        # Paginando 1 arquivo parcialmente -> DEVE marcar PARCIAL
        res = builder.build_context(
            self.test_dir, file_filter, subpaths=["big.py"], start_line=1, end_line=10, include_tree=False
        )
        self.assertEqual(res["integrity"]["completeness"], "PARCIAL")
        self.assertIn("paginado (linhas 1-10 de 30)", res["context"])

        # Paginando >1 arquivo -> DEVE levantar ValueError
        with self.assertRaises(ValueError):
            builder.build_context(self.test_dir, file_filter, start_line=1, end_line=5)

    def test_mcp_protocol_negotiation_and_allowed_roots_boundary(self):
        server = McpServer(allowed_roots=[self.test_dir])

        # Versão suportada é aceita
        ok_init = server.handle_request(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}
        )
        self.assertEqual(ok_init["result"]["protocolVersion"], "2025-03-26")

        # Versão desconhecida cai para DEFAULT_PROTOCOL_VERSION (não ecoa cegamente)
        bad_init = server.handle_request(
            {"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {"protocolVersion": "2099-01-01"}}
        )
        self.assertEqual(bad_init["result"]["protocolVersion"], DEFAULT_PROTOCOL_VERSION)

        # Diretório fora de allowed_roots é bloqueado
        outside_dir = os.path.dirname(self.test_dir)
        blocked = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "get_project_tree", "arguments": {"path": outside_dir}},
            }
        )
        self.assertTrue(blocked["result"]["isError"])
        self.assertIn("Acesso negado", blocked["result"]["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
