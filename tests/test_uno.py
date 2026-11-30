"""Тесты без сети и без ключа: python3 -m unittest discover -s tests -v"""
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("uno", ROOT / "skills" / "unorouter-subagents" / "scripts" / "uno.py")
uno = importlib.util.module_from_spec(spec)
spec.loader.exec_module(uno)


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(sys, "argv", ["uno.py"] + argv), redirect_stdout(out), redirect_stderr(err):
        try:
            uno.main()
            code = 0
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    return code, out.getvalue(), err.getvalue()


class KeyTests(unittest.TestCase):
    def test_key_from_env_file_and_mask(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "env"
            f.write_text("export UNOROUTER_API_KEY='sk-test-123'\n")
            with mock.patch.object(uno, "ENV_FILE", f), mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("UNOROUTER_API_KEY", None)
                key = uno.load_key()
        self.assertEqual(key, "sk-test-123")
        self.assertEqual(uno.mask("ключ sk-test-123 утёк", key), "ключ *** утёк")

    def test_no_key_exits_with_hint(self):
        with mock.patch.object(uno, "ENV_FILE", Path("/nonexistent/env")), mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("UNOROUTER_API_KEY", None)
            with self.assertRaises(SystemExit) as cm:
                uno.load_key()
        self.assertIn("setup", str(cm.exception.code))


class NewAgentTests(unittest.TestCase):
    def test_creates_valid_frontmatter(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = run(["new-agent", "cheap-reader", "-m", "deepseek-v4.1-flash", "--dir", d])
            self.assertEqual(code, 0)
            text = (Path(d) / ".claude" / "agents" / "cheap-reader.md").read_text()
        self.assertTrue(text.startswith("---\nname: cheap-reader\n"))
        self.assertIn("model: deepseek-v4.1-flash\n", text)
        self.assertIn("tools: Read, Glob, Grep\n", text)

    def test_refuses_overwrite_and_bad_name(self):
        with tempfile.TemporaryDirectory() as d:
            run(["new-agent", "coder", "-m", "glm-5.3-flash", "--dir", d])
            code, _, _ = run(["new-agent", "coder", "-m", "glm-5.3-flash", "--dir", d])
            self.assertNotEqual(code, 0)
            code, _, _ = run(["new-agent", "Bad Name", "-m", "x", "--dir", d])
            self.assertNotEqual(code, 0)


class ErrorTextTests(unittest.TestCase):
    def test_explain_hides_key_and_gives_hint(self):
        msg = uno.explain(401, {"error": {"message": "bad key sk-abc", "code": "x"}}, "sk-abc")
        self.assertNotIn("sk-abc", msg)
        self.assertIn("Tokens", msg)
        msg = uno.explain(403, {"error": {"message": "need consent", "code": "consent_required"}})
        self.assertIn("согласие", msg)


class FanoutTests(unittest.TestCase):
    def test_fanout_writes_results_and_summary(self):
        def fake_chat(key, model, prompt, system=None, max_tokens=0, timeout=0):
            return {"ok": True, "model": model, "answered_by": model, "text": f"ответ {model}", "usage": {}, "seconds": 0.1}

        with tempfile.TemporaryDirectory() as d:
            tasks = Path(d) / "tasks.json"
            tasks.write_text(json.dumps([{"name": "a", "model": "m1", "prompt": "p"},
                                         {"name": "b", "model": "m2", "prompt": "p"}]))
            out_dir = Path(d) / "res"
            with mock.patch.object(uno, "chat", fake_chat), mock.patch.dict(os.environ, {"UNOROUTER_API_KEY": "sk-x"}):
                code, out, _ = run(["fanout", str(tasks), "--out-dir", str(out_dir)])
            self.assertEqual(code, 0)
            self.assertEqual((out_dir / "b.md").read_text(), "ответ m2")
            summary = json.loads((out_dir / "summary.json").read_text())
        self.assertEqual([s["name"] for s in summary], ["a", "b"])


class TemplateTests(unittest.TestCase):
    def test_templates_have_required_fields(self):
        for f in (ROOT / "templates" / "agents").glob("*.md"):
            text = f.read_text()
            for field in ("name:", "description:", "tools:", "model:"):
                self.assertIn(field, text, f"{f.name}: нет {field}")


if __name__ == "__main__":
    unittest.main()
