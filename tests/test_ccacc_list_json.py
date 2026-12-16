"""ccacc list --json: one JSON document on stdout for programs, in fixtures only."""

import json
import os
import pty
import select
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

# list refreshes the latest Release from GitHub and save/use read the weekly
# reset online; fixtures forbid both.
os.environ["CCACC_NO_UPDATE_CHECK"] = "1"
os.environ["CCACC_NO_WEEKLY_RESET"] = "1"

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "ccacc").read_text().rsplit('main "$@"', 1)[0]
WEEK = 7 * 86400
TOKEN = "sk-ant-oat01-fixture_token"


class ListJsonTests(unittest.TestCase):
    def setUp(self):
        (ROOT / ".orca").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=ROOT / ".orca", prefix="list-json-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "home"
        self.accounts = self.home / ".claude/accounts"
        self.accounts.mkdir(parents=True)
        (self.home / ".claude.json").write_text("{}")
        self.env = dict(os.environ, HOME=str(self.home), TZ="UTC")
        self.env.pop("CLAUDE_CONFIG_DIR", None)

    def run_list(self, *args, credentials=None, success=True, env=None):
        # The live Keychain login is the only fake: everything else is real code.
        mocks = "read_credentials() { printf '%s' " + repr(json.dumps(credentials or {})) + "; }\n"
        body = "main " + " ".join(args or ("list", "--json"))
        result = subprocess.run(["/bin/bash", "-c", SOURCE + mocks + body],
                                env=env or self.env, text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode == 0, success, (result.stdout, result.stderr))
        return result

    def listing(self, **kwargs):
        result = self.run_list(**kwargs)
        self.assertNotIn("\x1b", result.stdout)
        return json.loads(result.stdout)

    def profile(self, name, account=None, login_expires_ms=None, zone=None, surge=None, weekly=None):
        (self.accounts / (name + ".json")).write_text(json.dumps({"oauthAccount": account} if account else {}))
        if login_expires_ms is not None:
            (self.accounts / (name + ".credentials")).write_text(json.dumps(
                {"claudeAiOauth": {"accessToken": TOKEN, "refreshTokenExpiresAt": login_expires_ms}}))
        if zone is not None:
            (self.accounts / ".timezones").mkdir(exist_ok=True)
            (self.accounts / ".timezones" / name).write_text(zone + "\n")
        if surge is not None:
            (self.accounts / (name + ".surge")).write_text(surge)
        if weekly is not None:
            (self.accounts / (name + ".weekly")).write_text(weekly)

    def test_empty_list(self):
        result = self.run_list()
        self.assertEqual(json.loads(result.stdout), {"version": 1, "active": None, "accounts": []})
        self.assertEqual(result.stdout.count("\n"), result.stdout.rstrip("\n").count("\n") + 1)

    def test_fields_values_and_nulls_in_table_order(self):
        future = int(time.time()) + 3 * 86400
        self.profile("cg-jp1", {"emailAddress": "jp1@example.com", "planDisplayName": "Ultra"},
                     login_expires_ms=1_900_000_000_123, zone="Asia/Tokyo",
                     surge='{"Claude":"WebShare-JP1"}', weekly=f"{future}\n")
        self.profile("bare")
        self.profile("team", {"emailAddress": "team@example.com", "organizationType": "claude_team"},
                     login_expires_ms=1_800_000_000_999, zone="Bad/Zone", surge="not json")
        (self.accounts / ".active").write_text("cg-jp1\n")
        # The active profile reads the live Keychain login, not its backup.
        live = {"claudeAiOauth": {"accessToken": TOKEN, "refreshTokenExpiresAt": 2_000_000_000_500}}
        data = self.listing(credentials=live)
        self.assertEqual(data, {"version": 1, "active": "cg-jp1", "accounts": [
            {"name": "bare", "email": None, "plan": None, "weeklyResetAt": None, "loginExpiresAt": None,
             "surge": None, "timezone": None, "active": False},
            {"name": "cg-jp1", "email": "jp1@example.com", "plan": "Ultra", "weeklyResetAt": future,
             "loginExpiresAt": 2_000_000_000, "surge": {"Claude": "WebShare-JP1"},
             "timezone": "Asia/Tokyo", "active": True},
            {"name": "team", "email": "team@example.com", "plan": "Team", "weeklyResetAt": None,
             "loginExpiresAt": 1_800_000_000, "surge": None, "timezone": None, "active": False},
        ]})
        # Same order as the table (which, unlike --json, fails on a malformed .surge file).
        (self.accounts / "team.surge").unlink()
        table = self.run_list("list").stdout
        self.assertLess(table.index("bare"), table.index("cg-jp1"))
        self.assertLess(table.index("cg-jp1"), table.index("team"))
        # Without a readable live login the active profile falls back to its backup.
        self.assertEqual(self.listing()["accounts"][1]["loginExpiresAt"], 1_900_000_000)
        self.assertNotIn(TOKEN, self.run_list(credentials=live).stdout)

    def test_weekly_reset_rolls_forward_whole_weeks(self):
        now = int(time.time())
        past = now - 300 * WEEK + 3 * 3600
        self.profile("tokyo", weekly=f"{past}\n")
        self.profile("later", weekly=f"{now + 2 * 86400}")
        self.profile("broken", weekly="soon\n")
        accounts = {a["name"]: a["weeklyResetAt"] for a in self.listing()["accounts"]}
        self.assertEqual(accounts["tokyo"], past + 300 * WEEK)
        self.assertGreater(accounts["tokyo"], now)
        self.assertLessEqual(accounts["tokyo"] - now, WEEK)
        self.assertEqual(accounts["later"], now + 2 * 86400)
        self.assertIsNone(accounts["broken"])

    def test_no_active_when_unnamed_or_recovery_pending(self):
        self.profile("tokyo", {"emailAddress": "t@example.com"})
        self.assertIsNone(self.listing()["active"])
        (self.accounts / ".active").write_text("tokyo\n")
        self.assertEqual(self.listing()["active"], "tokyo")
        (self.accounts / ".cleanup-recovery").mkdir()
        data = self.listing()
        self.assertIsNone(data["active"])
        self.assertFalse(data["accounts"][0]["active"])

    def test_notes_go_to_stderr_and_stdout_stays_valid_json(self):
        self.profile("tokyo", {"emailAddress": "t@example.com"})
        env = dict(self.env, CLAUDE_CONFIG_DIR=str(self.home / "elsewhere"))
        for command in ("list", "ls"):
            result = self.run_list(command, "--json", env=env)
            self.assertIn("CLAUDE_CONFIG_DIR is ignored", result.stderr)
            self.assertNotIn("CLAUDE_CONFIG_DIR", result.stdout)
            self.assertNotIn("\x1b", result.stdout)
            self.assertEqual(json.loads(result.stdout)["accounts"][0]["name"], "tokyo")

    def test_errors_exit_nonzero_with_empty_stdout(self):
        (self.home / ".claude.json").unlink()
        result = self.run_list(success=False)
        self.assertEqual(result.stdout, "")
        self.assertIn(".claude.json not found", result.stderr)
        result = self.run_list("list", "--jsn", success=False)
        self.assertEqual(result.stdout, "")
        self.assertIn("Unknown list option '--jsn'", result.stderr)

    def test_surge_file_must_hold_exactly_one_object(self):
        self.profile("tokyo", surge='{"Claude":"JP"}')
        for content in ('{"Claude":"JP"}\n{"Claude":"US"}\n', '[{"Claude":"JP"}]', '"JP"', "", "{"):
            with self.subTest(content=content):
                (self.accounts / "tokyo.surge").write_text(content)
                self.assertIsNone(self.listing()["accounts"][0]["surge"])
        (self.accounts / "tokyo.surge").write_text('\n{"Claude":"JP"}\n\n')
        self.assertEqual(self.listing()["accounts"][0]["surge"], {"Claude": "JP"})

    def test_terminal_stdout_has_no_colour_codes(self):
        self.profile("tokyo", {"emailAddress": "t@example.com"}, surge='{"Claude":"JP"}')
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        env = dict(self.env, TERM="xterm-256color")
        env.pop("NO_COLOR", None)
        env.pop("JQ_COLORS", None)
        mocks = "read_credentials() { printf '{}'; }\n"
        result = subprocess.run(["/bin/bash", "-c", SOURCE + mocks + "main list --json"], env=env,
                                stdout=slave, stderr=subprocess.PIPE, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        output = b""
        while select.select([master], [], [], 0.2)[0]:
            try:
                chunk = os.read(master, 65536)
            except OSError:
                break
            if not chunk:
                break
            output += chunk
        text = output.decode().replace("\r\n", "\n")
        self.assertNotIn("\x1b", text)
        self.assertEqual(json.loads(text)["accounts"][0]["surge"], {"Claude": "JP"})

    def test_plain_list_is_unchanged(self):
        self.assertIn("No accounts saved", self.run_list("list").stdout)
        self.profile("tokyo", {"emailAddress": "t@example.com"})
        result = self.run_list("ls")
        self.assertIn("Saved accounts", result.stdout)
        self.assertIn("t@example.com", result.stdout)


if __name__ == "__main__":
    unittest.main()
