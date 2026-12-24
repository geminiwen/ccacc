"""Hooked launches in every kind of zsh, with real startup files in a fixture HOME."""
import os
import shlex
import subprocess
import unittest

import test_ccacc_shell_integration as integration

# save/use read the weekly reset from Keychain and network; fixtures forbid both.
os.environ["CCACC_NO_WEEKLY_RESET"] = "1"
# list/current/use refresh the latest Release from GitHub; fixtures forbid the network.
os.environ["CCACC_NO_UPDATE_CHECK"] = "1"

YOLO = "--dangerously-skip-permissions"
MARKER = b"# >>> ccacc shell hook >>>"


class ZshenvTests(unittest.TestCase):
    def setUp(self):
        self.case = integration.ShellIntegrationTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.home = self.case.home
        self.env = self.case.env
        self.env["SHELL"] = "/bin/zsh"
        self.mode = self.case.accounts / ".launch-mode"
        self.mode.write_text('{"version":1,"account":"sydney","yolo":true}\n')
        self.mode.chmod(0o600)

    def zsh(self, *args):
        result = self.case.run_process(["/bin/zsh", *args])
        self.assertEqual(result.stderr, "")
        return result.stdout

    def launch(self, *args):
        self.zsh(*args)
        entry = self.case.records(self.case.launches)[-1]
        self.assertEqual(entry["browser"], "false")
        return entry["tz"], entry["args"]

    def install(self):
        self.case.cli("configure-shell")
        self.case.harness("require_shell_hook")

    def script(self):
        path = self.home / "script.zsh"
        path.write_text('claude "$@"\n')
        return str(path)

    def assert_every_shell(self, zone):
        for flag in ("-lc", "-ic", "-lic"):
            with self.subTest(flag=flag):
                self.assertEqual(self.launch(flag, "claude 'two words'"), (zone, [YOLO, "two words"]))
        self.assertEqual(self.launch("-c", "claude 'two words'"), (zone, ["two words"]))
        self.assertEqual(self.launch("-c", "(claude nested) | cat"), (zone, ["nested"]))
        self.assertEqual(self.launch(self.script(), "two words"), (zone, ["two words"]))

    def test_every_shell_gets_the_zone_and_scripts_keep_permissions(self):
        self.install()
        self.assert_every_shell("Australia/Sydney")
        # Flags the script passes itself are still forwarded.
        self.assertEqual(self.launch("-c", "claude " + YOLO), ("Australia/Sydney", [YOLO]))

    def test_unnamed_default_unsets_the_zone(self):
        self.install()
        (self.case.accounts / ".active").unlink()
        self.mode.unlink()
        settings = self.home / ".ccacc/settings.json"
        settings.parent.mkdir()
        settings.write_text('{"alwaysYOLO": true}')
        self.env["TZ"] = "America/New_York"
        self.assert_every_shell(None)

    def test_later_alias_is_still_overridden(self):
        for name in (".zshenv", ".zshrc", ".zlogin"):
            (self.home / name).write_text("alias claude=false\n")
        self.install()
        self.assert_every_shell("Australia/Sydney")

    def test_path_is_unchanged_from_a_two_file_install(self):
        # Without the tools directory on PATH, as in a terminal started by launchd.
        self.env["PATH"] = "/usr/bin:/bin:/usr/local/bin"
        commands = [("-lc", "print -r -- $PATH"), ("-ic", "print -r -- $PATH"),
                    ("-lic", "print -r -- $PATH"), ("-c", "print -r -- $PATH"),
                    # A script that starts a login shell must not reorder its PATH.
                    ("-c", "/bin/zsh -lc 'print -r -- $PATH'")]
        rcs = [self.home / ".zshrc", self.home / ".zlogin"]
        for rc in rcs:
            rc.write_text("")
        self.case.v3_install(rcs)
        before = [self.zsh(*command) for command in commands]
        self.assertTrue(before[0].startswith(str(self.case.core.parent) + ":"))
        # configure-shell itself needs jq from the fixture PATH.
        fixture_path = self.env["PATH"]
        self.env["PATH"] = str(self.case.bin) + ":" + os.environ["PATH"]
        self.install()
        self.env["PATH"] = fixture_path
        self.assertEqual([self.zsh(*command) for command in commands], before)

    def test_loading_is_silent_and_starts_no_process(self):
        self.install()
        traced = subprocess.run(["/bin/zsh", "-xc", ":"], env=self.env, text=True, capture_output=True)
        self.assertEqual((traced.returncode, traced.stdout), (0, ""))
        for word in ("bash", "jq", "timezone", "launch-mode"):
            self.assertNotIn("command " + word, traced.stderr)
        # An empty PATH would expose any external command as an error.
        self.env["PATH"] = ""
        self.assertEqual(self.zsh("-c", "whence -w claude"), "claude: function\n")
        # Moving hook.sh aside, as the repair text asks, keeps scripts quiet.
        hook = self.home / ".ccacc-shell/hook.sh"
        hook.rename(hook.with_suffix(".aside"))
        self.assertEqual(self.zsh("-c", "print ok"), "ok\n")

    def test_zdotdir_in_the_environment(self):
        dot = self.home / "dot dir's"
        dot.mkdir()
        self.env["ZDOTDIR"] = str(dot)
        self.install()
        self.assertIn(MARKER, (dot / ".zshenv").read_bytes())
        self.assertFalse((self.home / ".zshrc").exists())
        self.assert_every_shell("Australia/Sydney")

    def test_zdotdir_set_by_zshenv(self):
        for prefix in ("", "export "):
            with self.subTest(prefix=prefix):
                self.case.doCleanups()
                self.setUp()
                dot = self.home / "dot dir's"
                dot.mkdir()
                own = (prefix + "ZDOTDIR=" + shlex.quote(str(dot))).encode()
                (self.home / ".zshenv").write_bytes(own)
                self.install()
                self.assertTrue((self.home / ".zshenv").read_bytes().startswith(own + b"\n" + MARKER))
                self.assert_every_shell("Australia/Sydney")
                # Inside a terminal an exported ZDOTDIR reaches child scripts, and
                # ccacc must accept the same install there as outside it.
                self.assertEqual(self.launch("-c", "/bin/zsh -c 'claude child'"),
                                 ("Australia/Sydney", ["child"]))
                if prefix:
                    self.env["ZDOTDIR"] = str(dot)
                    self.case.harness("require_shell_hook")
                    self.assertEqual(self.launch("-c", "claude child"), ("Australia/Sydney", ["child"]))

    def test_existing_zshenv_bytes_and_mode_are_kept_and_reinstall_is_idempotent(self):
        zshenv = self.home / ".zshenv"
        own = b"# caf\xc3\xa9\r\nexport KEEP=1\n\n# no final newline"
        zshenv.write_bytes(own)
        zshenv.chmod(0o640)
        self.install()
        content = zshenv.read_bytes()
        self.assertTrue(content.startswith(own + b"\n" + MARKER))
        self.assertEqual(zshenv.stat().st_mode & 0o777, 0o640)
        before = self.case.home_snapshot()
        self.case.cli("configure-shell")
        self.assertEqual(self.case.home_snapshot(), before)

    def test_missing_or_changed_zshenv_entry_requires_reinstall(self):
        self.install()
        zshenv = self.home / ".zshenv"
        saved = zshenv.read_bytes()
        for content in (b"", saved + b"alias claude=false\n", saved.replace(b"--ccacc-zshenv", b"")):
            zshenv.write_bytes(content)
            result = self.case.harness("require_shell_hook", success=False)
            self.assertIn("reinstall with", result.stderr)
        zshenv.unlink()
        self.case.harness("require_shell_hook", success=False)
        self.install()
        self.assertEqual(zshenv.read_bytes(), saved)

    def test_failed_upgrade_restores_every_file(self):
        for own in (None, b"export KEEP=1\n"):
            with self.subTest(own=own):
                self.case.doCleanups()
                self.setUp()
                rcs = [self.home / ".zshrc", self.home / ".zlogin"]
                for rc in rcs:
                    rc.write_text("# mine\n")
                self.case.v3_install(rcs)
                # Text after the block makes the upgrade rewrite .zshrc as well.
                with rcs[0].open("a") as stream:
                    stream.write("# later\n")
                zshenv = self.home / ".zshenv"
                if own is not None:
                    zshenv.write_bytes(own)
                before = self.case.home_snapshot()
                self.case.harness("""
. "${CCACC_ABSOLUTE_SCRIPT%/*}/ccacc_shell.sh"
_ccacc_shell_replace() {
    mv -f "$1" "$2"
    [ "$2" != "$HOME/.zshenv" ]
}
ccacc_install_shell_hook "$CCACC_ABSOLUTE_SCRIPT"
""", success=False)
                self.assertEqual(self.case.home_snapshot(), before)
                self.install()


if __name__ == "__main__":
    unittest.main()
