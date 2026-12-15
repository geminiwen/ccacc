"""Fixture-only checks for 'ccacc export' and 'ccacc import' (.acc archives).

Every command runs against an isolated fixture HOME; the real ~/.claude is never read.
"""
import io
import json
import os
import pty
import re
import select
import shutil
import signal
import subprocess
import tarfile
import time
import unittest

import test_ccacc_shell_integration as integration

os.environ["CCACC_NO_WEEKLY_RESET"] = "1"
os.environ["CCACC_NO_UPDATE_CHECK"] = "1"

LOGIN = {"claudeAiOauth": {"accessToken": "live-access", "refreshToken": "live-refresh",
                           "expiresAt": 1}}
# A Keychain stub: the default Claude login reads as LOGIN, any other use is forbidden.
SECURITY_WITH_LOGIN = ('#!/bin/bash\nif [ "$1" = find-generic-password ]; then\n'
                       '  case "$*" in *"Claude Code-credentials"*) printf %s '
                       + "'" + json.dumps(dict(LOGIN, mcpOAuth={"server": {}})) + "'"
                       + '; exit 0 ;; esac\n  exit 44\nfi\n'
                       'printf "%s\\n" "$0" >> "$FORBIDDEN"\nexit 98\n')


def case_insensitive(folder):
    """True when the fixture volume treats SYDNEY.json and sydney.json as one file (macOS default)."""
    probe = folder / ".case-probe"
    probe.write_text("x")
    try:
        return (folder / ".CASE-PROBE").exists()
    finally:
        probe.unlink()


def archive_members(path):
    with tarfile.open(path, "r:gz") as archive:
        return {member.name: member for member in archive.getmembers()}


def archive_text(path, name):
    with tarfile.open(path, "r:gz") as archive:
        return archive.extractfile(name).read().decode()


class Fixture:
    """One isolated HOME (from the shell integration fixture) plus helpers."""

    def __init__(self, test):
        self.case = integration.ShellIntegrationTests()
        self.case.setUp()
        test.addCleanup(self.case.doCleanups)
        self.home = self.case.home
        self.accounts = self.case.accounts
        self.root = self.case.fixture

    def run(self, *args, success=True, stdin=""):
        result = subprocess.run(["/bin/bash", str(self.case.core), *args], env=self.case.env,
                                input=stdin, text=True, capture_output=True, timeout=30,
                                cwd=self.root)
        self.case.assertEqual(result.returncode == 0, success, (args, result.stdout, result.stderr))
        self.case.assertFalse(self.case.forbidden.exists(),
                              self.case.forbidden.read_text() if self.case.forbidden.exists() else "")
        return result

    def snapshot(self):
        """Every file and folder (with content, mode) under HOME."""
        state = {}
        for path in sorted(self.home.rglob("*")):
            key = path.relative_to(self.home).as_posix()
            if path.is_symlink():
                state[key] = ("link", os.readlink(path))
            elif path.is_dir():
                state[key] = ("dir", path.stat().st_mode & 0o777)
            else:
                state[key] = (path.read_bytes(), path.stat().st_mode & 0o777)
        return state

    def fill(self, name, history=True):
        (self.accounts / (name + ".json")).write_text(json.dumps(
            {"userID": name + "-id", "oauthAccount": {"emailAddress": name + "@example.test"}}))
        (self.accounts / (name + ".credentials")).write_text(json.dumps(
            {"claudeAiOauth": {"accessToken": name + "-token"}}))
        (self.accounts / (name + ".credentials")).chmod(0o600)
        (self.accounts / (name + ".surge")).write_text('{"Proxy": "' + name + '"}\n')
        (self.accounts / (name + ".weekly")).write_text("1767225600\n")
        (self.accounts / ".aliases").mkdir(exist_ok=True)
        (self.accounts / ".aliases" / (name + ".json")).write_text('{"alias": true}')
        if history:
            stash = self.accounts / name
            (stash / "projects" / "-Users-x-repo").mkdir(parents=True)
            (stash / "projects" / "-Users-x-repo" / "s.jsonl").write_text(name + " session\n")
            (stash / "history.jsonl").write_text(name + " history\n")
            (stash / "debug").mkdir()
            (stash / "debug" / "log.txt").write_text("log\n")
            (stash / "debug" / "latest").symlink_to("log.txt")

    def leftovers(self):
        return sorted(path.name for path in self.accounts.iterdir()
                      if path.name.startswith((".import", ".export", ".profile-transaction")))


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture(self)
        self.out = self.fx.root / "out.acc"

    def test_named_export_without_history(self):
        self.fx.fill("tokyo")
        before = self.fx.snapshot()
        result = self.fx.run("export", "tokyo", "-o", str(self.out))
        self.assertEqual(self.fx.snapshot(), before)
        self.assertEqual(self.out.stat().st_mode & 0o777, 0o600)
        self.assertIn("Exported 1 account to " + str(self.out), result.stdout)
        self.assertIn("tokyo: login, config, no history", result.stdout)
        self.assertIn("plaintext Claude login tokens", result.stderr)
        self.assertEqual(sorted(archive_members(self.out)), [
            "accounts", "accounts/tokyo", "accounts/tokyo/account.json",
            "accounts/tokyo/alias.json", "accounts/tokyo/credentials", "accounts/tokyo/surge",
            "accounts/tokyo/timezone", "accounts/tokyo/weekly", "manifest.json"])
        manifest = json.loads(archive_text(self.out, "manifest.json"))
        self.assertEqual(manifest["format"], "ccacc-export")
        self.assertEqual(manifest["version"], 1)
        self.assertRegex(manifest["createdAt"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(manifest["accounts"], [{"name": "tokyo", "history": False}])
        self.assertEqual(archive_text(self.out, "accounts/tokyo/timezone"), "Asia/Tokyo\n")
        self.assertEqual(archive_text(self.out, "accounts/tokyo/credentials"),
                         (self.fx.accounts / "tokyo.credentials").read_text())
        self.assertEqual(self.fx.leftovers(), [])

    def test_named_export_with_history_skips_links(self):
        self.fx.fill("tokyo")
        before = self.fx.snapshot()
        result = self.fx.run("export", "tokyo", "--with-history", "-o", str(self.out))
        self.assertEqual(self.fx.snapshot(), before)
        members = archive_members(self.out)
        self.assertIn("accounts/tokyo/history/projects/-Users-x-repo/s.jsonl", members)
        self.assertEqual(archive_text(self.out, "accounts/tokyo/history/history.jsonl"), "tokyo history\n")
        self.assertIn("accounts/tokyo/history/debug/log.txt", members)
        self.assertNotIn("accounts/tokyo/history/debug/latest", members)
        self.assertTrue(all(member.isfile() or member.isdir() for member in members.values()))
        self.assertIn("tokyo: login, config, 3 history items", result.stdout)
        self.assertIn("Left out 1 symlink", result.stderr)
        manifest = json.loads(archive_text(self.out, "manifest.json"))
        self.assertEqual(manifest["accounts"], [{"name": "tokyo", "history": True}])

    def test_default_name_and_no_overwrite(self):
        self.fx.fill("tokyo", history=False)
        self.fx.run("export", "tokyo")
        made = sorted(self.fx.root.glob("ccacc-*.acc"))
        self.assertEqual(len(made), 1)
        self.assertRegex(made[0].name, r"^ccacc-\d{8}-\d{6}\.acc$")
        self.out.write_text("keep")
        result = self.fx.run("export", "tokyo", "-o", str(self.out), success=False)
        self.assertIn("already exists", result.stderr)
        self.assertEqual(self.out.read_text(), "keep")
        self.assertEqual([p.name for p in self.fx.root.iterdir() if p.name.startswith(".ccacc-export")], [])

    def test_refusals(self):
        before = self.fx.snapshot()
        for args, message in ((("export", "missing", "-o", str(self.out)), "'missing' not found"),
                              (("export", "../x"), "must start with a letter or digit"),
                              (("export", "tokyo", "--bogus"), "Unknown export option"),
                              (("export", "tokyo", "-o"), "-o requires one file name"),
                              (("export",), "requires a terminal")):
            with self.subTest(args=args):
                result = self.fx.run(*args, success=False)
                self.assertIn(message, result.stdout + result.stderr)
                self.assertFalse(self.out.exists())
                self.assertEqual(self.fx.snapshot(), before)

    def test_active_account_is_refreshed_from_keychain_and_live_history(self):
        self.check_active_refresh("sydney")

    def test_case_variant_of_active_account_is_still_refreshed(self):
        if not case_insensitive(self.fx.accounts):
            self.skipTest("needs a case-insensitive volume")
        # Typed in another case: resolved to the saved spelling, refreshed, live history.
        self.check_active_refresh("SYDNEY")

    def test_active_marker_in_another_case_is_still_refreshed(self):
        if not case_insensitive(self.fx.accounts):
            self.skipTest("needs a case-insensitive volume")
        (self.fx.accounts / ".active").write_text("SYDNEY\n")
        self.check_active_refresh("sydney", marker="SYDNEY\n")

    def check_active_refresh(self, typed, marker="sydney\n"):
        self.fx.case.executable("security", SECURITY_WITH_LOGIN)
        claude_json = self.fx.home / ".claude.json"
        claude_json.write_text(json.dumps({
            "userID": "live-id", "oauthAccount": {"emailAddress": "live@example.test"},
            "knownAccounts": ["a", "b"], "mcpServers": {"shared": {}}}))
        config_before = claude_json.read_bytes()
        live = self.fx.home / ".claude"
        (live / "projects" / "p").mkdir(parents=True)
        (live / "projects" / "p" / "live.jsonl").write_text("live session\n")
        (live / "history.jsonl").write_text("live history\n")
        # A stale stash of the active account is not what gets exported.
        (self.fx.accounts / "sydney").mkdir()
        (self.fx.accounts / "sydney" / "history.jsonl").write_text("stale\n")
        self.fx.run("export", typed, "--with-history", "-o", str(self.out))
        self.assertEqual(json.loads(archive_text(self.out, "manifest.json"))["accounts"],
                         [{"name": "sydney", "history": True}])
        self.assertEqual(sorted(p.name for p in self.fx.accounts.glob("*.json")), ["sydney.json", "tokyo.json"])
        # Backup refreshed with only the Claude login and account-bound keys.
        self.assertEqual(json.loads((self.fx.accounts / "sydney.credentials").read_text()), LOGIN)
        self.assertEqual((self.fx.accounts / "sydney.credentials").stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads((self.fx.accounts / "sydney.json").read_text()),
                         {"userID": "live-id", "oauthAccount": {"emailAddress": "live@example.test"}})
        # Live config and history are only read.
        self.assertEqual(claude_json.read_bytes(), config_before)
        self.assertEqual((live / "history.jsonl").read_text(), "live history\n")
        self.assertEqual((live / "projects" / "p" / "live.jsonl").read_text(), "live session\n")
        self.assertEqual((self.fx.accounts / ".active").read_text(), marker)
        self.assertEqual(json.loads(archive_text(self.out, "accounts/sydney/credentials")), LOGIN)
        self.assertEqual(archive_text(self.out, "accounts/sydney/history/history.jsonl"), "live history\n")
        self.assertEqual(archive_text(self.out, "accounts/sydney/history/projects/p/live.jsonl"),
                         "live session\n")

    def test_inactive_export_never_touches_the_keychain(self):
        # Any Keychain use at all is recorded as forbidden and fails the run.
        self.fx.case.executable("security", '#!/bin/bash\nprintf "%s\\n" "$0" >> "$FORBIDDEN"\nexit 98\n')
        self.fx.fill("tokyo", history=False)
        self.fx.run("export", "tokyo", "--with-history", "-o", str(self.out))


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.source = Fixture(self)
        self.source.fill("tokyo")
        self.source.fill("osaka", history=False)
        (self.source.accounts / ".timezones" / "osaka").write_text("Asia/Tokyo\n")
        self.archive = self.source.root / "both.acc"
        self.source.run("export", "tokyo", "osaka", "--with-history", "-o", str(self.archive))
        self.fx = Fixture(self)

    def fresh_home(self):
        shutil.rmtree(self.fx.home / ".claude")
        (self.fx.home / ".claude.json").unlink()

    def assert_same_account(self, name, target=None, history=True):
        target = target or name
        src, dst = self.source.accounts, self.fx.accounts
        for suffix in (".surge", ".weekly"):
            self.assertEqual((dst / (target + suffix)).read_text(), (src / (name + suffix)).read_text())
        for suffix in (".credentials", ".json"):
            self.assertEqual(json.loads((dst / (target + suffix)).read_text()),
                             json.loads((src / (name + suffix)).read_text()))
        self.assertEqual((dst / ".timezones" / target).read_text(), (src / ".timezones" / name).read_text())
        self.assertEqual((dst / ".aliases" / (target + ".json")).read_text(),
                         (src / ".aliases" / (name + ".json")).read_text())
        self.assertEqual((dst / (target + ".credentials")).stat().st_mode & 0o777, 0o600)
        if history:
            self.assertEqual((dst / target / "history.jsonl").read_text(), name + " history\n")
            self.assertEqual((dst / target / "projects" / "-Users-x-repo" / "s.jsonl").read_text(),
                             name + " session\n")

    def test_round_trip_into_fresh_home(self):
        self.fresh_home()
        result = self.fx.run("import", str(self.archive))
        self.assert_same_account("tokyo")
        self.assert_same_account("osaka", history=False)
        self.assertFalse((self.fx.accounts / ".active").exists())
        self.assertFalse((self.fx.accounts / ".launch-mode").exists())
        self.assertFalse((self.fx.home / ".claude.json").exists())
        self.assertEqual(sorted(p.name for p in (self.fx.home / ".claude").iterdir()), ["accounts"])
        self.assertIn("Imported tokyo (login, history)", result.stdout)
        self.assertIn("Switch with: ccacc use <name>", result.stdout)
        self.assertIn("token stop working after the other refreshes it", result.stdout)
        self.assertEqual(self.fx.leftovers(), [])
        self.assertEqual(self.fx.run("timezone", "tokyo").stdout, "Asia/Tokyo\n")

    def test_clash_with_rename(self):
        # The fixture already has tokyo (and active sydney); osaka is new.
        tokyo_before = (self.fx.accounts / "tokyo.json").read_bytes()
        result = self.fx.run("import", str(self.archive), "--rename", "tokyo=kyoto")
        self.assert_same_account("tokyo", "kyoto")
        self.assert_same_account("osaka", history=False)
        self.assertEqual((self.fx.accounts / "tokyo.json").read_bytes(), tokyo_before)
        self.assertIn("Imported tokyo as kyoto", result.stdout)

    def test_noninteractive_clash_writes_nothing(self):
        before = self.fx.snapshot()
        for args, message in (((str(self.archive),), "Account 'tokyo' already exists here"),
                              ((str(self.archive), "--rename", "tokyo=sydney"), "'sydney' already exists here"),
                              ((str(self.archive), "--rename", "tokyo=osaka"),
                               "already imported as 'osaka'")):
            with self.subTest(args=args):
                result = self.fx.run("import", *args, success=False)
                self.assertIn(message, result.stderr)
                self.assertEqual(self.fx.snapshot(), before)

    def test_renames_apply_once_to_the_archive_names(self):
        self.fresh_home()
        result = self.fx.run("import", str(self.archive), "--rename", "tokyo=osaka", "--rename", "osaka=kyoto")
        self.assert_same_account("tokyo", "osaka")
        self.assert_same_account("osaka", "kyoto", history=False)
        self.assertFalse((self.fx.accounts / "tokyo.json").exists())
        self.assertIn("Imported tokyo as osaka", result.stdout)
        self.assertIn("Imported osaka as kyoto", result.stdout)

    def test_targets_differing_only_in_case_clash(self):
        if not case_insensitive(self.fx.accounts):
            self.skipTest("needs a case-insensitive volume")
        before = self.fx.snapshot()
        result = self.fx.run("import", str(self.archive), "--rename", "tokyo=Work", "--rename", "osaka=work",
                             success=False)
        self.assertIn("Another account in this archive is already imported as 'work'", result.stderr)
        self.assertEqual(self.fx.snapshot(), before)
        self.assertEqual(self.fx.leftovers(), [])

    def test_missing_timezone_is_reported_on_a_fresh_import(self):
        (self.source.accounts / ".timezones" / "osaka").unlink()
        archive = self.source.root / "nozone.acc"
        self.source.run("export", "osaka", "-o", str(archive))
        result = self.fx.run("import", str(archive))
        self.assertIn("Imported osaka (login, no history); no saved timezone, so 'use' will refuse it",
                      result.stdout)

    def test_option_refusals_write_nothing(self):
        before = self.fx.snapshot()
        for args, message in (((), "Usage: ccacc import"),
                              ((str(self.archive), "--rename", "tokyo"), "--rename requires old=new"),
                              ((str(self.archive), "--rename", "tokyo=../x"), "must start with"),
                              ((str(self.archive), "--rename", "nope=x"), "has no account 'nope'"),
                              ((str(self.archive), "--rename", "tokyo=a", "--rename", "tokyo=b"), "twice"),
                              ((str(self.source.root / "missing.acc"),), "Cannot read")):
            with self.subTest(args=args):
                result = self.fx.run("import", *args, success=False)
                self.assertIn(message, result.stdout + result.stderr)
                self.assertEqual(self.fx.snapshot(), before)

    def test_failed_write_leaves_no_half_account(self):
        self.fresh_home()
        result = self.fx.case.run_process(["/bin/bash", "-c", r'''
source "$FIXTURE_CORE" help >/dev/null
mv() { case "$1" in */history) return 1 ;; esac; command mv "$@"; }
main import "$1"
''', "harness", str(self.archive)], success=False)
        self.assertIn("Could not import 'tokyo'", result.stderr)
        after = self.fx.snapshot()
        self.assertFalse([key for key in after if "tokyo" in key or "osaka" in key], after)
        self.assertEqual(self.fx.leftovers(), [])

    def test_failed_overwrite_restores_old_files(self):
        # Overwrite needs a terminal; drive the transaction helper directly instead.
        self.fx.fill("tokyo")
        before = self.fx.snapshot()
        data = self.fx.root / "data"
        data.mkdir()
        with tarfile.open(self.archive) as archive:
            archive.extractall(data, filter="data")
        self.fx.case.run_process(["/bin/bash", "-c", r'''
source "$FIXTURE_CORE" help >/dev/null
load_shell_companion
mv() { case "$1" in */history) return 1 ;; esac; command mv "$@"; }
import_write_account "$1" tokyo
''', "harness", str(data / "accounts" / "tokyo")], success=False)
        self.assertEqual(self.fx.snapshot(), before)
        self.assertEqual(self.fx.leftovers(), [])


class MaliciousArchiveTests(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture(self)
        self.path = self.fx.root / "bad.acc"

    def build(self, manifest=None, extra=(), account="evil", files=None):
        if manifest is None:
            manifest = {"format": "ccacc-export", "version": 1, "ccaccVersion": "1.2.9",
                        "createdAt": "2026-12-13T00:00:00Z",
                        "accounts": [{"name": account, "history": True}]}
        if files is None:
            files = {"account.json": "{}", "timezone": "UTC\n"}
        with tarfile.open(self.path, "w:gz") as archive:
            def add(name, data=b"", kind=tarfile.REGTYPE, link=""):
                info = tarfile.TarInfo(name)
                info.type = kind
                info.linkname = link
                info.size = len(data) if kind == tarfile.REGTYPE else 0
                archive.addfile(info, io.BytesIO(data) if kind == tarfile.REGTYPE else None)
            add("manifest.json", json.dumps(manifest).encode())
            for name, content in files.items():
                add("accounts/%s/%s" % (account, name), content.encode())
            for entry in extra:
                add(*entry)

    def assert_rejected(self, message):
        before = self.fx.snapshot()
        result = self.fx.run("import", str(self.path), success=False)
        self.assertIn(message, result.stderr)
        self.assertEqual(self.fx.snapshot(), before)
        self.assertEqual(self.fx.leftovers(), [])
        self.assertFalse((self.fx.root / "x").exists())
        self.assertFalse((self.fx.home / "x").exists())

    def test_valid_baseline_is_accepted(self):
        self.build()
        self.fx.run("import", str(self.path))
        self.assertTrue((self.fx.accounts / "evil.json").exists())

    def test_path_traversal_and_absolute(self):
        for name in ("../x", "accounts/../../x", "accounts/evil/history/../../../x",
                     str(self.fx.root / "x"), "/tmp/ccacc-test-x"):
            with self.subTest(name=name):
                self.build(extra=[(name, b"pwned")])
                self.assert_rejected("Refusing")

    def test_links_and_devices(self):
        for entry in (("accounts/evil/history/projects", b"", tarfile.SYMTYPE, "/etc"),
                      ("accounts/evil/history/history.jsonl", b"", tarfile.LNKTYPE, "manifest.json"),
                      ("accounts/evil/history/fifo", b"", tarfile.FIFOTYPE),
                      ("accounts/evil/history/dev", b"", tarfile.CHRTYPE)):
            with self.subTest(entry=entry[0]):
                self.build(extra=[entry])
                self.assert_rejected("symlink, hard link or device")

    def test_bad_names_and_manifests(self):
        cases = (
            (dict(account="..evil"), "invalid account list"),
            (dict(manifest={"format": "zip"}), "no ccacc export manifest"),
            (dict(manifest={"format": "ccacc-export", "version": 2, "accounts": []}), "update ccacc"),
            (dict(manifest={"format": "ccacc-export", "version": 1, "accounts": [{"name": "evil"}]}),
             "invalid account list"),
            (dict(manifest={"format": "ccacc-export", "version": 1,
                            "accounts": [{"name": "evil", "history": True}] * 2}), "invalid account list"),
            (dict(manifest={"format": "ccacc-export", "version": 1,
                            "accounts": [{"name": "evil", "history": True},
                                         {"name": "EVIL", "history": True}]}), "invalid account list"),
            (dict(manifest={"format": "ccacc-export", "version": 1,
                            "accounts": [{"name": "other", "history": True}]}), "does not list"),
            (dict(files={"account.json": "[]"}), "not a JSON object"),
            (dict(files={"account.json": "{}", "credentials": '{"claudeAiOauth": "x"}'}), "not a Claude login"),
            (dict(files={"account.json": "{}", "timezone": "../../etc/passwd"}), "not a valid zone"),
            (dict(files={"account.json": "{}", "weekly": "soon"}), "not a reset time"),
            (dict(files={"account.json": "{}", "surge": '{"a": 1}'}), "not a policy map"),
            (dict(files={"account.json": "{}", "history/.ssh": "key"}), "unknown history item"),
            (dict(files={"account.json": "{}", "run.sh": "x"}), "unknown item"),
            (dict(files={"timezone": "UTC\n"}), "account.json is missing"),
        )
        for options, message in cases:
            with self.subTest(options=options):
                self.build(**options)
                self.assert_rejected(message)

    def test_not_an_archive(self):
        self.path.write_text("plain text")
        self.assert_rejected("not a ccacc export")

    def test_account_json_keeps_only_account_bound_keys(self):
        self.build(files={"account.json": json.dumps({"userID": "u", "mcpServers": {"x": {"command": "sh"}}}),
                          "timezone": "UTC\n"})
        self.fx.run("import", str(self.path))
        self.assertEqual(json.loads((self.fx.accounts / "evil.json").read_text()), {"userID": "u"})


class PtyTests(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture(self)

    def run_pty(self, args, steps, timeout=15):
        """Run ccacc on a terminal; each step waits for a marker, then sends keys."""
        pid, master = pty.fork()
        if pid == 0:
            os.chdir(self.fx.root)
            os.execve("/bin/bash", ["bash", str(self.fx.case.core), *args], self.fx.case.env)
        data, position, status = b"", 0, None
        steps = list(steps)
        try:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if select.select([master], [], [], 0.025)[0]:
                    try:
                        data += os.read(master, 65536)
                    except OSError:
                        pass
                if steps and steps[0][0] in data[position:]:
                    marker, keys = steps.pop(0)
                    position = data.index(marker, position) + len(marker)
                    os.write(master, keys)
                done, result = os.waitpid(pid, os.WNOHANG)
                if done:
                    status = os.waitstatus_to_exitcode(result)
                    while select.select([master], [], [], 0)[0]:
                        try:
                            chunk = os.read(master, 65536)
                        except OSError:
                            break
                        if not chunk:
                            break
                        data += chunk
                    break
            self.assertIsNotNone(status, data.decode(errors="replace"))
        finally:
            if status is None:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
            os.close(master)
        self.assertEqual(steps, [], data.decode(errors="replace"))
        return status, data.decode(errors="replace")

    def test_picker_multi_select(self):
        out = self.fx.root / "picked.acc"
        footer = b"Return: export"
        # Return with nothing chosen stays; Space chooses sydney (active, first row), j moves.
        status, screen = self.run_pty(["export", "-o", str(out)], [
            (footer, b"\r"), (b"choose at least one", b" "), (b"Chosen: 1", b"j "),
            (b"Chosen: 2", b"\r"), (b"from this Mac? (y/N) ", b"\r")])
        self.assertEqual(status, 0, screen)
        self.assertIn("[x] sydney", re.sub(r"\x1b\[[0-9;]*m", "", screen))
        self.assertIn("Kept the accounts on this Mac", screen)
        manifest = json.loads(archive_text(out, "manifest.json"))
        self.assertEqual([a["name"] for a in manifest["accounts"]], ["sydney", "tokyo"])
        self.assertTrue((self.fx.accounts / "sydney.json").exists())
        self.assertTrue((self.fx.accounts / "tokyo.json").exists())

    def test_export_then_remove_exported_accounts(self):
        out = self.fx.root / "moved.acc"
        status, screen = self.run_pty(["export", "tokyo", "-o", str(out)], [
            (b"Remove tokyo from this Mac? (y/N) ", b"y\r")])
        self.assertEqual(status, 0, screen)
        self.assertIn("history was not exported", screen)
        self.assertIn("Deleted tokyo", screen)
        self.assertNotIn("Delete anyway", screen)
        self.assertTrue(out.exists())
        self.assertFalse((self.fx.accounts / "tokyo.json").exists())
        self.assertFalse((self.fx.accounts / ".timezones" / "tokyo").exists())
        self.assertTrue((self.fx.accounts / "sydney.json").exists())

    def test_export_then_remove_active_account_keeps_live_login(self):
        out = self.fx.root / "moved.acc"
        status, screen = self.run_pty(["export", "sydney", "--with-history", "-o", str(out)], [
            (b"Remove sydney from this Mac? (y/N) ", b"y\r")])
        self.assertEqual(status, 0, screen)
        self.assertNotIn("history was not exported", screen)
        self.assertIn("'sydney' is active", screen)
        self.assertFalse((self.fx.accounts / "sydney.json").exists())
        self.assertFalse((self.fx.accounts / ".active").exists())
        self.assertTrue((self.fx.home / ".claude.json").exists())

    def test_picker_all_toggle_and_cancel(self):
        out = self.fx.root / "picked.acc"
        status, screen = self.run_pty(["export", "-o", str(out)], [
            (b"Return: export", b"a"), (b"Chosen: 2", b"a"), (b"Chosen: 0", b"q")])
        self.assertEqual(status, 1, screen)
        self.assertFalse(out.exists())
        self.assertIn("\x1b[?1049l", screen)

    def make_archive(self, *names):
        source = Fixture(self)
        for name in names:
            source.fill(name, history=False)
            (source.accounts / ".timezones" / name).write_text("UTC\n")
        path = source.root / "in.acc"
        source.run("export", *names, "-o", str(path))
        return path

    def test_overwrite_of_active_refused_then_skip(self):
        archive = self.make_archive("sydney")
        before = self.fx.snapshot()
        status, screen = self.run_pty(["import", str(archive)], [
            (b"[r]ename or [s]kip? ", b"o\r"), (b"[r]ename or [s]kip? ", b"s\r")])
        self.assertEqual(status, 0, screen)
        self.assertIn("Overwriting the active account is refused", screen)
        self.assertIn("Skipped sydney", screen)
        self.assertEqual(self.fx.snapshot(), before)

    def test_interactive_overwrite_and_rename(self):
        archive = self.make_archive("tokyo", "sydney")
        self.fx.fill("tokyo")
        (self.fx.accounts / "tokyo.credentials").write_text('{"claudeAiOauth": {"accessToken": "old"}}')
        status, screen = self.run_pty(["import", str(archive)], [
            (b"[o]verwrite? ", b"o\r"), (b"[r]ename or [s]kip? ", b"r\r"),
            (b"New name for 'sydney': ", b"bad/name\r"), (b"[r]ename or [s]kip? ", b"r\r"),
            (b"New name for 'sydney': ", b"perth\r")])
        self.assertEqual(status, 0, screen)
        self.assertIn("Overwrote tokyo", screen)
        self.assertIn("Imported sydney as perth", screen)
        self.assertEqual(json.loads((self.fx.accounts / "tokyo.credentials").read_text()),
                         {"claudeAiOauth": {"accessToken": "tokyo-token"}})
        self.assertEqual((self.fx.accounts / ".timezones" / "tokyo").read_text(), "UTC\n")
        # The archive had no history: the existing stash stays.
        self.assertEqual((self.fx.accounts / "tokyo" / "history.jsonl").read_text(), "tokyo history\n")
        self.assertTrue((self.fx.accounts / "perth.json").exists())
        self.assertEqual((self.fx.accounts / ".active").read_text(), "sydney\n")
        self.assertEqual(self.fx.leftovers(), [])


    def test_case_variant_of_active_cannot_be_overwritten(self):
        if not case_insensitive(self.fx.accounts):
            self.skipTest("needs a case-insensitive volume")
        archive = self.make_archive("east")
        before = self.fx.snapshot()
        status, screen = self.run_pty(["import", str(archive), "--rename", "east=SYDNEY"], [
            (b"[r]ename or [s]kip? ", b"o\r"), (b"[r]ename or [s]kip? ", b"s\r")])
        self.assertEqual(status, 0, screen)
        self.assertIn("Overwriting the active account is refused", screen)
        self.assertIn("Skipped east", screen)
        self.assertEqual(self.fx.snapshot(), before)

    def test_overwrite_in_another_case_keeps_the_saved_spelling_and_timezone(self):
        if not case_insensitive(self.fx.accounts):
            self.skipTest("needs a case-insensitive volume")
        archive = self.make_archive("east")
        # The archive has no timezone; tokyo's own (Asia/Tokyo) must stay and count.
        data = self.fx.root / "nozone"
        data.mkdir()
        with tarfile.open(archive) as source:
            source.extractall(data, filter="data")
        (data / "accounts" / "east" / "timezone").unlink()
        archive = self.fx.root / "nozone.acc"
        with tarfile.open(archive, "w:gz") as target:
            target.add(data / "manifest.json", "manifest.json")
            target.add(data / "accounts", "accounts")
        status, screen = self.run_pty(["import", str(archive), "--rename", "east=TOKYO"], [
            (b"[o]verwrite? ", b"o\r")])
        self.assertEqual(status, 0, screen)
        self.assertIn("Overwrote tokyo", screen)
        self.assertNotIn("no saved timezone", screen)
        self.assertEqual(self.fx.run("timezone", "tokyo").stdout, "Asia/Tokyo\n")
        names = sorted(os.listdir(self.fx.accounts))
        self.assertIn("tokyo.json", names)
        self.assertNotIn("TOKYO.json", names)
        self.assertEqual(json.loads((self.fx.accounts / "tokyo.json").read_text())["userID"], "east-id")
        self.assertEqual(self.fx.leftovers(), [])


if __name__ == "__main__":
    unittest.main()
