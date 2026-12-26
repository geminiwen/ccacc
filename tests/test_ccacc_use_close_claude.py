"""use <name> --close-claude: close Claude Code without a question or a terminal.

Fixture HOME only; process control and Keychain are fake (see test_ccacc_use_confirmation).
"""
import json
import os
import unittest

import test_ccacc_unnamed_session as unnamed
import test_ccacc_use_confirmation as confirmation

# save/use read the weekly reset from Keychain and network; fixtures forbid both.
os.environ["CCACC_NO_WEEKLY_RESET"] = "1"
# list/current/use refresh the latest Release from GitHub; fixtures forbid the network.
os.environ["CCACC_NO_UPDATE_CHECK"] = "1"

# confirm_close_claude must never run with --close-claude. The guarded close
# is recorded as "close", use's later unguarded stop as "stop".
CLOSE_MOCKS = r'''
confirm_close_claude() { printf 'confirm\n' >> "$OPS"; return 97; }
stop_claude() {
    if [ "$*" = --guard-ancestors ]; then printf 'close\n' >> "$OPS"; else printf 'stop\n' >> "$OPS"; fi
}
'''


def borrow(source, names):
    def decorate(cls):
        for name in names:
            setattr(cls, name, source.__dict__[name])
        return cls
    return decorate


@borrow(confirmation.UseConfirmationTests,
        ("snapshot", "operations", "run_body", "run_pty", "assert_switched", "assert_report"))
class UseCloseClaudeTests(unittest.TestCase):
    def setUp(self):
        confirmation.UseConfirmationTests.setUp(self)
        self.mocks += CLOSE_MOCKS

    def launch_yolo(self):
        return json.loads((self.accounts / ".launch-mode").read_text())["yolo"]

    def test_closes_without_terminal_or_question_and_never_reads_stdin(self):
        result = self.run_body(r'''
main use tokyo --close-claude
IFS= read -r remaining
printf '%s\n' "$remaining"
''', stdin="stdin-sentinel\n")
        self.assertIn(" Switched to tokyo (not logged in)\n", result.stdout)
        self.assertTrue(result.stdout.endswith("stdin-sentinel\n"), result.stdout)
        self.assertNotIn("(y/N)", result.stderr)
        self.assert_report(result.stderr)
        self.assert_switched()
        ops = self.operations()
        self.assertNotIn("confirm", ops)
        # Closed once, guarding the caller's ancestors, before anything is migrated or saved.
        self.assertEqual(ops.count("close"), 1)
        self.assertLess(ops.index("close"), ops.index("password"))
        self.assertIs(self.launch_yolo(), False)

    def test_terminal_asks_nothing(self):
        # run_pty fails if the YOLO question appears; --close-claude asks nothing at all.
        status, stderr, stdout = self.run_pty(["tokyo", "--close-claude"])
        self.assertEqual(status, 0, stderr)
        self.assertNotIn("(y/N)", stderr)
        self.assertIn("Switched to tokyo", stdout)
        self.assertNotIn("confirm", self.operations())
        self.assertEqual(self.operations().count("close"), 1)
        self.assertIs(self.launch_yolo(), False)

    def test_yolo_options_and_always_yolo_still_apply(self):
        self.run_body("main use tokyo --close-claude --yolo")
        self.assertIs(self.launch_yolo(), True)
        self.run_body("main use sydney --no-yolo --close-claude")
        settings = self.home / ".ccacc/settings.json"
        settings.parent.mkdir(exist_ok=True)
        settings.write_text('{"alwaysYOLO": true}')
        result = self.run_body("main use --close-claude tokyo")
        self.assertIn("YOLO on (--no-yolo to turn off)", result.stderr)
        self.assertIs(self.launch_yolo(), True)
        self.run_body("main use sydney --no-yolo --close-claude")
        self.assertIs(self.launch_yolo(), False)

    def test_already_active_closes_nothing(self):
        self.run_body("main use sydney --close-claude --no-yolo")
        # The later stages are the settings.json and ~/.claude.json updates.
        self.assertEqual(self.operations(), ["stage", "surge", "stage", "stage"])

    def refuses_unchanged(self, args, message, pty=False):
        before = self.snapshot()
        if pty:
            status, stderr, stdout = self.run_pty(args.split())
            self.assertNotEqual(status, 0)
        else:
            result = self.run_body("main use " + args, success=False, stdin="y\n")
            stderr, stdout = result.stderr, result.stdout
        self.assertIn(message, stderr)
        self.assertNotIn("(y/N)", stderr)
        self.assertNotIn("Switched", stdout)
        self.assertEqual(self.snapshot(), before)
        for operation in ("close", "stop", "confirm", "password", "save_account", "load_account", "write"):
            self.assertNotIn(operation, self.operations())
        self.assertEqual((self.accounts / ".active").read_text(), "sydney\n")

    def test_name_is_required_and_picker_never_opens(self):
        message = "use --close-claude requires an account name"
        self.refuses_unchanged("--close-claude", message)
        self.refuses_unchanged("--close-claude --no-yolo", message, pty=True)
        self.assertEqual(self.operations(), [])

    def test_encrypted_backups_refuse_before_closing(self):
        (self.accounts / "tokyo.credentials.enc").write_bytes(b"Salted__fixture")
        self.refuses_unchanged("tokyo --close-claude",
                               "Encrypted login backups from an older ccacc need the old master password")
        self.refuses_unchanged("tokyo --close-claude --no-yolo",
                               "Encrypted login backups from an older ccacc need the old master password", pty=True)

    def test_removed_yes_option_is_still_rejected(self):
        for args in ("tokyo --close-claude --yes", "--yes tokyo --close-claude"):
            with self.subTest(args=args):
                self.refuses_unchanged(args, "Unknown use option '--yes'")
                self.assertEqual(self.operations(), [])


# Real stop_claude and ancestor check; only the process list and kill are fake.
ANCESTOR_BODY = r'''
OUTER=$$; export OUTER
/bin/bash -c "$MOCKS"'
claude_process_ids() { printf "%s\n" "$OUTER"; }
kill() { printf "kill %s\n" "$*" >> "$OPS"; }
main use tokyo --close-claude --no-yolo
' && exit 90
printf 'outer alive\n'
'''


@borrow(confirmation.UseConfirmationTests, ("setUp", "snapshot", "operations"))
class CloseClaudeAncestorTests(unittest.TestCase):
    def test_never_closes_an_ancestor_and_changes_nothing(self):
        mocks = confirmation.MOCKS.replace("stop_claude() { printf 'stop\\n' >> \"$OPS\"; }\n", "")
        self.assertNotIn("stop_claude()", mocks)
        mocks += "confirm_close_claude() { printf 'confirm\\n' >> \"$OPS\"; return 97; }\n"
        self.fixture.env["MOCKS"] = mocks
        # The ancestry walk needs the real ps (the fixture's ps only records forbidden use).
        (self.fixture.bin / "ps").unlink()
        before = self.files()
        result = self.fixture.run_process(["/bin/bash", "-c", ANCESTOR_BODY], stdin="y\n")
        self.assertEqual(result.stdout, "outer alive\n")
        self.assertIn("Cleanup process ancestry is unsafe or unverifiable", result.stderr)
        self.assertIn("Claude Code was not closed; nothing changed", result.stderr)
        for operation in self.operations():
            self.assertNotIn(operation.split()[0], ("kill", "confirm", "password", "save_account", "load_account"))
        self.assertEqual(self.files(), before)
        self.assertEqual((self.accounts / ".active").read_text(), "sydney\n")

    def files(self):
        return {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file() and not p.is_symlink()}


@borrow(unnamed.UnnamedSessionTests,
        ("setUp", "run_body", "mocks", "run_pty", "snapshot", "operations", "login",
         "saved_active", "logged_out_leftovers"))
class CloseClaudeLeftoverTests(unittest.TestCase):
    def test_leftovers_refuse_instead_of_asking_with_or_without_terminal(self):
        self.logged_out_leftovers()
        before = self.snapshot()
        expected = ("Error: This session is not logged in but has leftover Claude Code files; "
                    "run 'ccacc new' to discard them, then 'ccacc use kept'")
        result = self.run_body("main use kept --close-claude", success=False, stdin="y\n")
        self.assertIn(expected, result.stderr)
        status, stderr, stdout = self.run_pty("main use kept --close-claude --no-yolo",
                                              unnamed.UnnamedSessionTests.DISCARD_PROMPT, None)
        self.assertNotEqual(status, 0)
        self.assertIn(expected, stderr)
        self.assertNotIn("Discard them", stderr)
        self.assertNotIn("Switched", stdout)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.active.exists())
        for operation in ("stop", "write", "delete", "password"):
            self.assertNotIn(operation, self.operations())


if __name__ == "__main__":
    unittest.main()
