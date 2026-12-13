import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("check_claude_json_keys",
                                              ROOT / "scripts" / "check_claude_json_keys.py")
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)
SOURCE = (ROOT / "ccacc").read_text()


class ClaudeJsonKeysTests(unittest.TestCase):
    def setUp(self):
        self.rows, problems = check.load_rows()
        self.assertEqual(problems, [])

    def row(self, key):
        return next(row for row in self.rows if row["key"] == key)

    def test_csv_matches_ccacc(self):
        self.assertEqual(check.check_ccacc(self.rows, SOURCE), [])
        account, dropped, on_new = check.ccacc_handling(SOURCE)
        self.assertEqual(on_new["userID"], "regenerate")
        self.assertEqual(on_new["projects"], "keep-project-mcp")
        self.assertEqual(on_new["hasCompletedOnboarding"], "set-false")
        self.assertEqual(on_new["knownAccounts"], "delete")
        self.assertEqual(on_new["tipsHistory"], "zero-values")
        self.assertEqual(on_new["numStartups"], "reset-0")
        self.assertEqual(set(on_new), set(account) | set(dropped))

    def test_reports_ccacc_drift(self):
        source = SOURCE.replace('"hasUsedStash", ', "", 1)
        self.assertIn("hasUsedStash is marked account in the CSV but is not in ACCOUNT_KEYS",
                      check.check_ccacc(self.rows, source))

        self.row("numStartups")["on_new"] = "delete"
        self.assertIn("numStartups: CSV says new does delete, ccacc does reset-0",
                      check.check_ccacc(self.rows, SOURCE))

        rows = [row for row in self.rows if row["key"] != "knownAccounts"]
        problems = check.check_ccacc(rows, SOURCE)
        self.assertIn("knownAccounts is in DROPPED_KEYS but missing from the CSV", problems)

    def test_account_bound_keys_are_never_shared(self):
        for row in self.rows:
            if row["scope"] == "shared":
                self.assertIn(row["bound_to"], ("device", "none"), row["key"])
        self.assertEqual(self.row("knownAccounts")["bound_to"], "account")
        self.assertEqual(self.row("machineID")["bound_to"], "device")
        self.assertEqual(self.row("copyOnSelect")["bound_to"], "none")

        text = check.CSV_PATH.read_text()
        for line, bound in (('mcpServers,shared,device,', 'mcpServers,shared,account,'),
                            ('mcpServers,shared,device,', 'mcpServers,shared,unknown,')):
            self.assertIn(line, text)
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "keys.csv"
                path.write_text(text.replace(line, bound, 1))
                _, problems = check.load_rows(path)
            self.assertEqual(len(problems), 1)
            self.assertIn("mcpServers is bound to", problems[0])

    def test_config_comparison_prints_key_names_only(self):
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / "claude.json"
            config.write_text(json.dumps({"mcpServers": {}, "brandNewKey": "secret-value"}))
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = check.main(["--config", str(config)])
        self.assertEqual(status, 1)
        self.assertIn("  brandNewKey\n", output.getvalue())
        self.assertNotIn("secret-value", output.getvalue())

        unknown, absent = check.check_config(self.rows, {"mcpServers": {}})
        self.assertEqual(unknown, [])
        self.assertIn("knownAccounts", absent)


if __name__ == "__main__":
    unittest.main()
