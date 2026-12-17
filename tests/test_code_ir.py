from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import code_ir  # noqa: E402
import sec_gate  # noqa: E402


class TestCodeIR(unittest.TestCase):
    def test_js_multi_hop_taint_and_sanitizer_kill(self) -> None:
        js = (
            "router.get('/proxy', async (req, res) => {\n"
            "  const raw = req.query.url;\n"
            "  const target = raw;\n"
            "  await fetch(target);\n"
            "  const safeId = parseInt(req.query.id, 10);\n"
            "  await db.query(safeId);\n"
            "});\n"
        )
        fns = code_ir.extract_functions(js, "js")
        self.assertEqual(len(fns), 1)
        self.assertTrue(fns[0].is_route_handler)
        df = code_ir.analyze_function_dataflow(fns[0])
        self.assertEqual(len(df.flows), 1)
        self.assertEqual(df.flows[0].sink_kind, "ssrf")
        self.assertEqual(df.flows[0].sink_call, "fetch")
        self.assertIn("target", df.flows[0].chain)

    def test_go_method_receiver_taint_and_long_body_authz(self) -> None:
        padding = "    _ = x\n" * 200  # > 1,600 chars, beyond old 900-char regex window
        go_src = (
            "package api\n"
            "func (s *Server) DeleteOrder(w http.ResponseWriter, r *http.Request) {\n"
            '    cmd := r.URL.Query().Get("cmd")\n'
            '    exec.Command("sh", "-c", cmd)\n'
            f"{padding}"
            "    if !checkOwner(r, current_user) {\n"
            "        w.WriteHeader(403)\n"
            "        return\n"
            "    }\n"
            "}\n"
        )
        fns = code_ir.extract_functions(go_src, "go")
        self.assertEqual(len(fns), 1)
        self.assertEqual(fns[0].name, "DeleteOrder")
        self.assertTrue(fns[0].is_route_handler)
        df = code_ir.analyze_function_dataflow(fns[0])
        self.assertTrue(df.has_authz)
        self.assertTrue(any(f.sink_kind == "cmd" for f in df.flows))

    def test_java_annotations_and_preauthorize(self) -> None:
        java_src = (
            "public class OrderController {\n"
            '    @DeleteMapping("/orders/{id}")\n'
            '    @PreAuthorize("hasRole(\'ADMIN\')")\n'
            "    public void deleteOrder(@PathVariable String id) {\n"
            "        String q = id;\n"
            "        stmt.executeUpdate(q);\n"
            "    }\n"
            "}\n"
        )
        fns = code_ir.extract_functions(java_src, "java")
        self.assertEqual(len(fns), 1)
        self.assertEqual(fns[0].name, "deleteOrder")
        self.assertTrue(fns[0].is_route_handler)
        df = code_ir.analyze_function_dataflow(fns[0])
        self.assertTrue(df.has_authz)
        self.assertTrue(any(f.sink_kind == "sql" for f in df.flows))

    def test_rust_route_attr_and_command_taint(self) -> None:
        rs_src = (
            '#[post("/exec")]\n'
            "pub async fn run_cmd(Query(arg): Query<String>) {\n"
            "    let target = arg;\n"
            "    Command::new(target);\n"
            "}\n"
        )
        fns = code_ir.extract_functions(rs_src, "rust")
        self.assertEqual(len(fns), 1)
        self.assertEqual(fns[0].name, "run_cmd")
        self.assertTrue(fns[0].is_route_handler)
        df = code_ir.analyze_function_dataflow(fns[0])
        self.assertFalse(df.has_authz)
        self.assertTrue(any(f.sink_kind == "cmd" for f in df.flows))

    def test_file_dataflow_propagates_same_file_authz_helpers(self) -> None:
        js = (
            "function ensureOwner(req, res) {\n"
            "  if (req.user.id !== owner_id) return res.status(403).end();\n"
            "}\n"
            "function guardOrder(req, res) {\n"
            "  ensureOwner(req, res);\n"
            "}\n"
            "router.delete('/orders/:id', async (req, res) => {\n"
            "  guardOrder(req, res);\n"
            "  await db.delete(req.params.id);\n"
            "});\n"
        )
        summary = code_ir.analyze_file_dataflow(js, "js")
        self.assertIn("ensureOwner", summary.authz_helpers)
        self.assertIn("guardOrder", summary.authz_helpers)
        route_fns = [f for f in summary.functions if f.is_route_handler]
        self.assertEqual(len(route_fns), 1)
        route_df = summary.dataflows[f"{route_fns[0].name}@{route_fns[0].start_line}"]
        self.assertTrue(route_df.has_authz)

    def test_file_dataflow_propagates_same_file_sink_helpers(self) -> None:
        js = (
            "function runShell(cmd) {\n"
            "  return execSync(cmd);\n"
            "}\n"
            "router.post('/run', async (req, res) => {\n"
            "  const userCmd = req.body.cmd;\n"
            "  runShell(userCmd);\n"
            "  const safe = parseInt(req.body.num, 10);\n"
            "  runShell(safe);\n"
            "});\n"
        )
        summary = code_ir.analyze_file_dataflow(js, "js")
        self.assertIn("runShell", summary.sink_helpers)
        inter_flows = [f for f in summary.flows if "runShell" in f.sink_call]
        self.assertEqual(len(inter_flows), 1)
        self.assertEqual(inter_flows[0].sink_kind, "cmd")
        self.assertIn("runShell", inter_flows[0].chain)
        self.assertIn("execSync", inter_flows[0].chain)

    def test_cross_file_sink_helper_detected_via_repo_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "shell_helper.js").write_text(
                "export function runHelperCmd(cmd) {\n"
                "  return execSync(cmd);\n"
                "}\n",
                encoding="utf-8",
            )
            (root / "routes.js").write_text(
                "import { runHelperCmd } from './shell_helper.js';\n"
                "router.post('/exec', async (req, res) => {\n"
                "  const raw = req.body.cmd;\n"
                "  runHelperCmd(raw);\n"
                "});\n",
                encoding="utf-8",
            )
            rep = sec_gate.check_path_report(root, lang="en")
            cmds = [f for f in rep.findings if f.rule_id == "SEC_APP_INJECTION_SQL_OR_CMD"]
            self.assertTrue(
                any(f.file == "routes.js" and "runHelperCmd" in f.detail for f in cmds),
                rep.findings,
            )

    def test_cross_file_sanitizer_helper_kills_taint_via_repo_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "clean.js").write_text(
                "export function cleanArg(raw) {\n"
                "  return encodeURIComponent(raw);\n"
                "}\n",
                encoding="utf-8",
            )
            (root / "shell_helper.js").write_text(
                "export function runHelperCmd(cmd) {\n"
                "  return execSync(cmd);\n"
                "}\n",
                encoding="utf-8",
            )
            (root / "routes.js").write_text(
                "import { cleanArg } from './clean.js';\n"
                "import { runHelperCmd } from './shell_helper.js';\n"
                "router.post('/exec', async (req, res) => {\n"
                "  const safe = cleanArg(req.body.cmd);\n"
                "  runHelperCmd(safe);\n"
                "});\n",
                encoding="utf-8",
            )
            rep = sec_gate.check_path_report(root, lang="en")
            cmds = [
                f
                for f in rep.findings
                if f.rule_id == "SEC_APP_INJECTION_SQL_OR_CMD" and f.file == "routes.js"
            ]
            self.assertEqual(cmds, [], rep.findings)

    def test_cross_file_authz_helper_via_wrapper_suppresses_bola(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.js").write_text(
                "export function ensureTenantOwner(req) {\n"
                "  if (!req.user || !req.user.tenantId) {\n"
                "    throw new Error('403 Forbidden');\n"
                "  }\n"
                "}\n",
                encoding="utf-8",
            )
            (root / "routes.js").write_text(
                "import { ensureTenantOwner } from './auth.js';\n"
                "function loadOrderForActor(req, res) {\n"
                "  ensureTenantOwner(req);\n"
                "  return db.orders.find(req.params.id);\n"
                "}\n"
                "app.get('/orders/:id', async (req, res) => {\n"
                "  const order = await loadOrderForActor(req, res);\n"
                "  res.json(order);\n"
                "});\n",
                encoding="utf-8",
            )
            rep = sec_gate.check_path_report(root, lang="en")
            bolas = [
                f
                for f in rep.findings
                if f.rule_id == "SEC_APP_BOLA_MISSING_AUTHZ" and f.file == "routes.js"
            ]
            self.assertEqual(bolas, [], rep.findings)

    def test_repo_index_skips_generated_and_test_dataflow(self) -> None:
        import repo_index

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "gen.go").write_text(
                "// Code generated by ent, DO NOT EDIT.\n"
                "package ent\n"
                "func RunCmd(cmd string) { exec.Command(\"sh\", \"-c\", cmd) }\n",
                encoding="utf-8",
            )
            (root / "helper_test.go").write_text(
                "package app\n"
                "func RunTestCmd(cmd string) { exec.Command(\"sh\", \"-c\", cmd) }\n",
                encoding="utf-8",
            )
            (root / "prod.go").write_text(
                "package app\n"
                "func RunProdCmd(cmd string) { exec.Command(\"sh\", \"-c\", cmd) }\n",
                encoding="utf-8",
            )
            idx = repo_index.build_repo_index(root, use_cache=False)
            go_sinks = idx.sink_helpers_by_lang.get("go", {})
            self.assertIn("prod.RunProdCmd", go_sinks)
            self.assertNotIn("gen.RunCmd", go_sinks)
            self.assertNotIn("helper_test.RunTestCmd", go_sinks)
            self.assertEqual(idx.defined_symbols.get("gen.go"), [])


if __name__ == "__main__":
    unittest.main()
