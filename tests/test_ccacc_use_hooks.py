"""PostUse hooks in ~/.ccacc/settings.json: user commands run after use switches accounts.

Fixture HOME only; process control and Keychain are fake (see test_ccacc_use_confirmation).
The hooks themselves are real sh commands writing into the fixture folder.
"""
import json
import os
import shlex
import time
import unittest

import test_ccacc_unnamed_session as unnamed
import test_ccacc_use_confirmation as confirmation

# save/use read the weekly reset from Keychain and network; fixtures forbid both.
os.environ["CCACC_NO_WEEKLY_RESET"] = "1"
# list/current/use refresh the latest Release from GitHub; fixtures forbid the network.
os.environ["CCACC_NO_UPDATE_CHECK"] = "1"

# Records its stdin as $HOOK_OUT/<label>.json and its directory as <label>.cwd.
RECORD_HOOK = '#!/bin/sh\ncat > "$HOOK_OUT/$1.json"\npwd > "$HOOK_OUT/$1.cwd"\n'


def borrow(source, names):
    def decorate(cls):
        for name in names:
            setattr(cls, name, source.__dict__[name])
        return cls
    return decorate


def handler(command, **extra):
    return {"type": "command", "command": command, **extra}


class HookFixture:
    def hook_setup(self):
        self.out = self.fixture.fixture / "hook-out"
        self.out.mkdir()
        self.fixture.env["HOOK_OUT"] = str(self.out)
        self.fixture.executable("record-hook", RECORD_HOOK)
        self.settings = self.home / ".ccacc/settings.json"
        self.settings.parent.mkdir(exist_ok=True)

    def write_settings(self, value):
        self.settings.write_text(json.dumps(value) if not isinstance(value, str) else value)

    def post_use(self, *groups, **settings):
        self.write_settings({**settings, "hooks": {"PostUse": list(groups)}})

    def recorded(self, label):
        return json.loads((self.out / (label + ".json")).read_text())

    def ran(self):
        return sorted(p.stem for p in self.out.glob("*.json"))


@borrow(confirmation.UseConfirmationTests, ("snapshot", "operations", "run_body"))
class UseHooksTests(HookFixture, unittest.TestCase):
    def setUp(self):
        confirmation.UseConfirmationTests.setUp(self)
        self.hook_setup()
        (self.accounts / "tokyo.json").write_text(json.dumps(
            {"userID": "target-id", "oauthAccount": {"emailAddress": "tokyo@example.com"}}))

    def switch(self, args="tokyo --no-yolo", **kwargs):
        return self.run_body("main use " + args, **kwargs)

    def refuses_unchanged(self, settings, message):
        self.write_settings(settings)
        before = self.snapshot()
        result = self.switch(success=False)
        self.assertIn("Error: Invalid PostUse hooks in " + str(self.settings), result.stderr)
        self.assertIn(message, result.stderr)
        self.assertIn("account unchanged", result.stderr)
        self.assertNotIn("Switched", result.stdout)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.operations(), [])
        self.assertEqual(self.ran(), [])
        self.assertEqual((self.accounts / ".active").read_text(), "sydney\n")

    def test_invalid_config_refuses_before_any_change(self):
        record = handler("record-hook bad")
        cases = [
            ({"hooks": []}, "hooks must be an object"),
            ({"hooks": {"PreUse": []}}, 'hooks has unknown event "PreUse"'),
            ({"hooks": {"PostUse": [], "Stop": []}}, 'hooks has unknown event "Stop"'),
            ({"hooks": {"PostUse": {}}}, "hooks.PostUse must be an array"),
            ({"hooks": {"PostUse": ["record-hook bad"]}}, "hooks.PostUse[0] must be an object"),
            ({"hooks": {"PostUse": [{"matcher": "tokyo"}]}}, "hooks.PostUse[0].hooks must be an array"),
            ({"hooks": {"PostUse": [{"matcher": 5, "hooks": [record]}]}}, "hooks.PostUse[0].matcher must be a string"),
            ({"hooks": {"PostUse": [{"hooks": [record], "match": "tokyo"}]}}, 'hooks.PostUse[0] has unknown key "match"'),
            ({"hooks": {"PostUse": [{"hooks": [record]}, {"hooks": ["x"]}]}}, "hooks.PostUse[1].hooks[0] must be an object"),
            ({"hooks": {"PostUse": [{"hooks": [{"type": "prompt", "command": "x"}]}]}},
             'hooks.PostUse[0].hooks[0].type must be "command"'),
            ({"hooks": {"PostUse": [{"hooks": [{"command": "x"}]}]}}, 'hooks.PostUse[0].hooks[0].type must be "command"'),
            ({"hooks": {"PostUse": [{"hooks": [handler("")]}]}}, "hooks.PostUse[0].hooks[0].command must be a non-empty string"),
            ({"hooks": {"PostUse": [{"hooks": [handler(5)]}]}}, "hooks.PostUse[0].hooks[0].command must be a non-empty string"),
            ({"hooks": {"PostUse": [{"hooks": [record, handler("x", timeout=0)]}]}},
             "hooks.PostUse[0].hooks[1].timeout must be a positive whole number of seconds"),
            ({"hooks": {"PostUse": [{"hooks": [handler("x", timeout=-1)]}]}}, "timeout must be a positive whole number"),
            ({"hooks": {"PostUse": [{"hooks": [handler("x", timeout=1.5)]}]}}, "timeout must be a positive whole number"),
            ({"hooks": {"PostUse": [{"hooks": [handler("x", timeout="30")]}]}}, "timeout must be a positive whole number"),
            ({"hooks": {"PostUse": [{"hooks": [handler("x", timeout=None)]}]}}, "timeout must be a positive whole number"),
            ({"hooks": {"PostUse": [{"hooks": [{**handler("x"), "async": True}]}]}}, 'has unknown key "async"'),
        ]
        for settings, message in cases:
            with self.subTest(settings=settings):
                self.refuses_unchanged(settings, message)
        # Even selecting the already active account refuses with a broken hook setting.
        self.write_settings({"hooks": {"PreUse": []}})
        result = self.switch("sydney --no-yolo", success=False)
        self.assertIn("Invalid PostUse hooks", result.stderr)
        self.assertEqual(self.operations(), [])

    def test_invalid_hooks_do_not_affect_other_settings_readers(self):
        self.write_settings({"alwaysYOLO": True, "hooks": {"PreUse": 5}})
        self.assertEqual(self.run_body("read_always_yolo").stdout, "true\n")
        self.run_body("main launch-mode")

    def test_matchers(self):
        self.post_use(
            {"hooks": [handler("record-hook omitted")]},
            {"matcher": "", "hooks": [handler("record-hook empty")]},
            {"matcher": "*", "hooks": [handler("record-hook star")]},
            {"matcher": "tokyo", "hooks": [handler("record-hook exact")]},
            {"matcher": "osaka|tokyo", "hooks": [handler("record-hook alternative"), handler("record-hook second")]},
            {"matcher": "sydney", "hooks": [handler("record-hook outgoing")]},
            {"matcher": "tok", "hooks": [handler("record-hook prefix")]},
            {"matcher": "tok.*", "hooks": [handler("record-hook regex")]},
            {"matcher": "tok*", "hooks": [handler("record-hook glob")]},
            {"matcher": "Tokyo", "hooks": [handler("record-hook case")]},
            {"matcher": " tokyo", "hooks": [handler("record-hook space")]},
        )
        self.switch()
        self.assertEqual(self.ran(), ["alternative", "empty", "exact", "omitted", "second", "star"])

    def test_non_matching_or_absent_hooks_change_nothing(self):
        self.switch("tokyo --no-yolo")
        baseline = self.switch("sydney --no-yolo")
        for settings in ({}, {"hooks": {}}, {"hooks": {"PostUse": []}},
                         {"hooks": {"PostUse": [{"matcher": "osaka", "hooks": [handler("record-hook no")]}]}}):
            with self.subTest(settings=settings):
                self.write_settings(settings)
                result = self.switch("tokyo --no-yolo")
                self.switch("sydney --no-yolo")
                self.assertEqual(self.ran(), [])
                self.assertEqual(result.stdout, baseline.stdout.replace("sydney (not logged in)",
                                                                        "tokyo (tokyo@example.com)"))
                self.assertNotIn("PostUse", result.stderr)

    def test_stdin_json_cwd_and_environment(self):
        workdir = self.fixture.fixture / "caller dir"
        workdir.mkdir()
        self.fixture.env["HOOK_LABEL"] = "from-env"
        self.post_use({"matcher": "tokyo|sydney", "hooks": [handler('record-hook "$HOOK_LABEL"')]})
        result = self.run_body("cd " + shlex.quote(str(workdir)) + " && main use tokyo --yolo")
        self.assertIn("Switched to tokyo (tokyo@example.com)", result.stdout)
        self.assertEqual(self.recorded("from-env"), {
            "hook_event_name": "PostUse", "account": "tokyo", "previous_account": "sydney",
            "email": "tokyo@example.com", "timezone": "Asia/Tokyo", "yolo": True, "cwd": str(workdir)})
        self.assertEqual((self.out / "from-env.cwd").read_text().strip(), str(workdir))
        # Exactly one compact JSON object on stdin.
        self.assertEqual(len((self.out / "from-env.json").read_text().splitlines()), 1)
        self.run_body("main use sydney --no-yolo")
        payload = self.recorded("from-env")
        self.assertEqual((payload["account"], payload["previous_account"], payload["email"], payload["yolo"]),
                         ("sydney", "tokyo", None, False))
        self.assertEqual(payload["timezone"], "Australia/Sydney")

    def test_runs_with_close_claude_and_always_yolo(self):
        self.post_use({"hooks": [handler("record-hook closed")]}, alwaysYOLO=True)
        result = self.switch("tokyo --close-claude")
        self.assertIn("Switched to tokyo", result.stdout)
        self.assertIs(self.recorded("closed")["yolo"], True)

    def test_not_run_when_already_active(self):
        self.post_use({"hooks": [handler("record-hook active")]})
        result = self.switch("sydney --no-yolo")
        self.assertIn("sydney is already active", result.stdout)
        self.assertEqual(self.ran(), [])

    def test_not_run_when_use_fails(self):
        self.post_use({"hooks": [handler("record-hook failed")]})
        self.mocks += "\nunstash_paths() { return 1; }\n"
        result = self.switch(success=False)
        self.assertNotIn("Switched", result.stdout)
        self.assertEqual(self.ran(), [])
        self.mocks = self.mocks.replace("\nunstash_paths() { return 1; }\n", "")
        (self.accounts / "missing.json").unlink(missing_ok=True)
        self.switch("missing --no-yolo", success=False)
        self.assertEqual(self.ran(), [])

    def test_failures_only_warn_and_use_still_succeeds(self):
        self.post_use({"hooks": [handler("exit 7"), handler("no-such-hook-command"), handler("record-hook fine")]})
        result = self.switch()
        self.assertIn("Switched to tokyo", result.stdout)
        self.assertIn("Warning: PostUse hook failed with exit code 7: exit 7", result.stderr)
        self.assertIn("Warning: PostUse hook failed with exit code 127: no-such-hook-command", result.stderr)
        self.assertEqual(self.ran(), ["fine"])
        self.assertEqual((self.accounts / ".active").read_text(), "tokyo\n")
        # Exit code 2 has no special meaning.
        self.post_use({"hooks": [handler("exit 2")]})
        result = self.switch("sydney --no-yolo")
        self.assertIn("Warning: PostUse hook failed with exit code 2: exit 2", result.stderr)

    def test_hook_output_goes_to_stderr_only(self):
        self.post_use({"hooks": [handler("echo hook-stdout-line; echo hook-stderr-line >&2")]})
        result = self.switch()
        self.assertNotIn("hook-stdout-line", result.stdout)
        self.assertNotIn("hook-stderr-line", result.stdout)
        self.assertIn("hook-stdout-line\n", result.stderr)
        self.assertIn("hook-stderr-line\n", result.stderr)
        self.assertTrue(result.stdout.rstrip("\n").endswith("Switched to tokyo (tokyo@example.com)"), result.stdout)

    def test_handlers_run_in_parallel_and_use_waits_for_all(self):
        # Each hook finishes only after seeing the other's start marker: serial runs would fail.
        wait_for = ('touch "$HOOK_OUT/{me}.started"; i=0; '
                    'while [ ! -e "$HOOK_OUT/{other}.started" ]; do i=$((i+1)); '
                    '[ "$i" -lt 100 ] || exit 3; sleep 0.05; done; sleep 0.5; record-hook {me}')
        self.post_use({"matcher": "tokyo", "hooks": [handler(wait_for.format(me="a", other="b"), timeout=20)]},
                      {"hooks": [handler(wait_for.format(me="b", other="a"), timeout=20)]})
        result = self.switch()
        self.assertNotIn("Warning", result.stderr)
        # use returned only after both finished (each slept after the other started).
        self.assertEqual(self.ran(), ["a", "b"])

    def test_timeout_stops_the_hook_tree_and_warns(self):
        pids = self.fixture.fixture / "hook-pids"
        self.fixture.env["HOOK_PIDS"] = str(pids)
        hanging = 'sleep 60 & echo $! >> "$HOOK_PIDS"; echo $$ >> "$HOOK_PIDS"; sleep 60'
        stubborn = 'trap "" TERM; sh -c "trap \\"\\" TERM; sleep 60" & echo $! >> "$HOOK_PIDS"; sleep 60'
        self.post_use({"hooks": [handler(hanging, timeout=1), handler(stubborn, timeout=1),
                                 handler("record-hook quick", timeout=1)]})
        started = time.monotonic()
        # run_process captures output: a surviving hook process would keep stderr open here.
        result = self.switch()
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 10)
        self.assertIn("Switched to tokyo", result.stdout)
        self.assertIn("Warning: PostUse hook timed out after 1s and was stopped: " + hanging, result.stderr)
        self.assertIn("Warning: PostUse hook timed out after 1s and was stopped: " + stubborn, result.stderr)
        self.assertNotIn("quick", result.stderr)
        self.assertEqual(self.ran(), ["quick"])
        for pid in pids.read_text().split():
            with self.subTest(pid=pid), self.assertRaises(ProcessLookupError):
                os.kill(int(pid), 0)
        self.assertEqual(list(self.fixture.fixture.glob("ccacc-hooks.*")), [])

    def test_default_timeout_is_600_seconds(self):
        self.post_use({"hooks": [handler("x")]})
        self.assertEqual(json.loads(self.run_body("read_post_use_hooks").stdout),
                         [{"matcher": "", "hooks": [{"command": "x", "timeout": "600"}]}])


@borrow(unnamed.UnnamedSessionTests, ("setUp", "run_body", "mocks", "snapshot", "operations", "login", "saved_active"))
class UnnamedSessionHooksTests(HookFixture, unittest.TestCase):
    def test_previous_account_is_null_after_new(self):
        self.saved_active()
        self.run_body("main new")
        self.hook_setup()
        self.post_use({"hooks": [handler("record-hook fresh")]})
        self.run_body("main use kept --no-yolo")
        payload = self.recorded("fresh")
        self.assertEqual(payload["account"], "kept")
        self.assertIsNone(payload["previous_account"])
        self.assertEqual(payload["hook_event_name"], "PostUse")


if __name__ == "__main__":
    unittest.main()
