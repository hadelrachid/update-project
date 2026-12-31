import io
import json
import os
import shutil
import tempfile
import unittest

from core.context_builder import ContextBuilder
from core.filters import create_file_filter
from core.mcp_server import McpServer


class TestContextBuilderAndMcpServer(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="test_mcp_")
        os.makedirs(os.path.join(self.test_dir, "src", "module_a"), exist_ok=True)
        os.makedirs(os.path.join(self.test_dir, "src", "module_b"), exist_ok=True)
        os.makedirs(os.path.join(self.test_dir, "tests"), exist_ok=True)
        os.makedirs(os.path.join(self.test_dir, "node_modules", "pkg"), exist_ok=True)

        with open(os.path.join(self.test_dir, "src", "module_a", "service.py"), "w", encoding="utf-8") as f:
            f.write("def run_a():\n    return 'A'\n")
        with open(os.path.join(self.test_dir, "src", "module_b", "helper.php"), "w", encoding="utf-8") as f:
            f.write("<?php\nfunction run_b() { return 'B'; }\n")
        with open(os.path.join(self.test_dir, "tests", "test_a.py"), "w", encoding="utf-8") as f:
            f.write("def test_ok():\n    assert True\n")
        with open(os.path.join(self.test_dir, "node_modules", "pkg", "index.js"), "w", encoding="utf-8") as f:
            f.write("console.log('ignored');\n")

        self.builder = ContextBuilder()
        self.server = McpServer(self.builder)

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_context_builder_respects_profiles_and_subpaths(self):
        audit_filter = create_file_filter(profile="audit", root_path=self.test_dir)
        dist_filter = create_file_filter(profile="dist", root_path=self.test_dir)

        audit_list = self.builder.list_files(self.test_dir, audit_filter)
        dist_list = self.builder.list_files(self.test_dir, dist_filter)

        self.assertIn("tests/test_a.py", audit_list["files"])
        self.assertNotIn("tests/test_a.py", dist_list["files"])
        self.assertNotIn("node_modules/pkg/index.js", audit_list["files"])

        scoped = self.builder.build_context(
            self.test_dir, audit_filter, subpaths=["src/module_a"]
        )
        self.assertEqual(scoped["included_count"], 1)
        self.assertIn("def run_a():", scoped["context"])
        self.assertNotIn("function run_b()", scoped["context"])
        # Não cria nenhum .txt no disco
        self.assertFalse(os.path.exists(os.path.join(self.test_dir, "project.txt")))

    def test_context_builder_blocks_path_traversal(self):
        audit_filter = create_file_filter(profile="audit", root_path=self.test_dir)
        with self.assertRaises(ValueError):
            self.builder.build_tree(self.test_dir, audit_filter, subpaths=["../"])

    def test_context_builder_truncation_lists_omitted_files(self):
        audit_filter = create_file_filter(profile="audit", root_path=self.test_dir)
        result = self.builder.build_context(
            self.test_dir, audit_filter, max_chars=200, include_tree=False
        )
        self.assertTrue(result["truncated"])
        self.assertGreater(result["omitted_count"], 0)
        self.assertIn("LIMITE DE CARACTERES ATINGIDO", result["context"])

    def test_mcp_protocol_initialize_list_and_call_tools(self):
        init_resp = self.server.handle_request(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}
        )
        self.assertEqual(init_resp["id"], 1)
        self.assertIn("tools", init_resp["result"]["capabilities"])

        # Notificação não gera resposta
        notif_resp = self.server.handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertIsNone(notif_resp)

        list_resp = self.server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tool_names = [t["name"] for t in list_resp["result"]["tools"]]
        self.assertEqual(
            set(tool_names),
            {"get_project_tree", "get_project_stats", "list_project_files", "get_module_context"},
        )

        # Chamada get_project_tree
        tree_resp = self.server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "get_project_tree", "arguments": {"path": self.test_dir}},
            }
        )
        self.assertFalse(tree_resp["result"]["isError"])
        self.assertIn("service.py", tree_resp["result"]["content"][0]["text"])

        # Chamada get_project_stats
        stats_resp = self.server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "get_project_stats", "arguments": {"path": self.test_dir}},
            }
        )
        stats_data = json.loads(stats_resp["result"]["content"][0]["text"])
        self.assertEqual(stats_data["total_files"], 3)
        self.assertIn(".py", stats_data["by_extension"])

        # Chamada get_module_context com subpaths
        ctx_resp = self.server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "get_module_context",
                    "arguments": {"path": self.test_dir, "subpaths": ["src/module_b"]},
                },
            }
        )
        self.assertFalse(ctx_resp["result"]["isError"])
        self.assertIn("function run_b()", ctx_resp["result"]["content"][0]["text"])

    def test_mcp_stdio_roundtrip_and_errors(self):
        requests = "\n".join(
            [
                json.dumps({"jsonrpc": "2.0", "id": 10, "method": "ping"}),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 11,
                        "method": "tools/call",
                        "params": {"name": "unknown_tool", "arguments": {}},
                    }
                ),
                "{invalid json",
            ]
        ) + "\n"

        out = io.StringIO()
        self.server.serve_stdio(io.StringIO(requests), out)
        lines = [json.loads(line) for line in out.getvalue().strip().splitlines()]

        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0]["result"], {})
        self.assertTrue(lines[1]["result"]["isError"])
        self.assertEqual(lines[2]["error"]["code"], -32700)

    def test_mcp_config_json_generation_for_python_and_exe(self):
        from gui.mcp_config_widget import build_mcp_config_json

        py_cfg = json.loads(build_mcp_config_json(mode="python"))
        self.assertEqual(py_cfg["mcpServers"]["update-project"]["command"], "python")
        self.assertEqual(py_cfg["mcpServers"]["update-project"]["args"][-1], "--mcp")
        self.assertTrue(py_cfg["mcpServers"]["update-project"]["args"][0].endswith("main.py"))

        exe_cfg = json.loads(build_mcp_config_json(mode="exe"))
        self.assertEqual(exe_cfg["mcpServers"]["update-project"]["args"], ["--mcp"])
        self.assertIn("UpdateProject", exe_cfg["mcpServers"]["update-project"]["command"])


if __name__ == "__main__":
    unittest.main()
