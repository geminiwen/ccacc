"""use does not wait for the weekly reset lookup or a whole second per process check.

Fixture HOME only; Keychain, network and process control are fake.
"""
import json
import os
from pathlib import Path
import pty
import select
import signal
import time
import unittest

import test_ccacc_use_confirmation as confirmation

# list/current/use refresh the latest Release from GitHub; fixtures forbid the network.
os.environ["CCACC_NO_UPDATE_CHECK"] = "1"

TOKEN = "outgoing-login-token"
RESET = 1893668400  # 2030-01-03T11:00:00Z
USAGE = json.dumps({"seven_day": {"resets_at": "2030-01-03T11:00:00Z"}})
# One process, like the real curl: it logs its PID, arguments and stdin, then
# answers after CURL_DELAY seconds with CURL_BODY and exit status CURL_STATUS.
CURL = r'''#!/usr/bin/perl
open(my $log, ">", "$ENV{CURL_LOG}.part"); print $log join("\n", $$, @ARGV), "\n"; close $log;
open(my $in, ">", "$ENV{CURL_LOG}.stdin"); print $in <STDIN>; close $in;
rename "$ENV{CURL_LOG}.part", $ENV{CURL_LOG};
select(undef, undef, undef, $ENV{CURL_DELAY});
open(my $done, ">", "$ENV{CURL_LOG}.done"); close $done;
print $ENV{CURL_BODY};
exit $ENV{CURL_STATUS};
'''


class WeeklyResetLookupTests(unittest.TestCase):
    snapshot = confirmation.UseConfirmationTests.snapshot
    operations = confirmation.UseConfirmationTests.operations
    run_body = confirmation.UseConfirmationTests.run_body

    def setUp(self):
        confirmation.UseConfirmationTests.setUp(self)
        self.credentials.write_text(json.dumps({"claudeAiOauth": {
            "accessToken": TOKEN, "expiresAt": int((time.time() + 3600) * 1000)}}))
        # The builtin kill stops the lookup; only Claude's processes are off limits.
        self.fixture.executable("curl", CURL)
        self.curl_log = self.fixture.fixture / "curl.log"
        self.done = Path(str(self.curl_log) + ".done")
        self.fixture.env.pop("CCACC_NO_WEEKLY_RESET", None)
        self.curl(delay=0)

    def curl(self, delay, body=USAGE, status=0):
        self.fixture.env.update(CURL_LOG=str(self.curl_log), CURL_DELAY=str(delay),
                                CURL_BODY=body, CURL_STATUS=str(status))

    def weekly(self, name):
        path = self.accounts / (name + ".weekly")
        return path.read_text() if path.exists() else None

    def assert_stopped(self):
        """The lookup was started, then stopped before it could answer."""
        pid = int(self.curl_log.read_text().split()[0])
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.01)
        else:
            self.fail("the lookup is still running")
        self.assertFalse(self.done.exists())

    def run_pty(self, command, steps, pause=0):
        """Answer each (marker, bytes or signal) in turn; returns status, output,
        and the seconds from the last answer to the exit."""
        pid, master = pty.fork()
        if pid == 0:
            os.execve("/bin/bash", ["bash", "--noprofile", "--norc", "-c",
                                    self.mocks + "\nmain " + command], self.fixture.env)
        data, status, steps, answered = b"", None, list(steps), time.monotonic()
        try:
            deadline = time.monotonic() + 15
            while status is None and time.monotonic() < deadline:
                if select.select([master], [], [], 0.02)[0]:
                    try:
                        data += os.read(master, 65536)
                    except OSError:
                        pass
                if steps and steps[0][0] in data and self.curl_log.exists():
                    # The question is on screen while the lookup still runs.
                    self.assertFalse(self.done.exists(), data)
                    answer = steps.pop(0)[1]
                    time.sleep(pause)
                    if isinstance(answer, bytes):
                        os.write(master, answer)
                    else:
                        os.killpg(pid, answer)
                    answered = time.monotonic()
                done, result = os.waitpid(pid, os.WNOHANG)
                if done:
                    status = os.waitstatus_to_exitcode(result)
            elapsed = time.monotonic() - answered
            self.assertIsNotNone(status, data)
            while select.select([master], [], [], 0)[0]:
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    break
                if not chunk:
                    break
                data += chunk
        finally:
            if status is None:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
            os.close(master)
        self.assertEqual(steps, [])
        self.assertFalse(self.fixture.forbidden.exists())
        return status, data.decode(errors="replace"), elapsed

    def test_cancel_at_picker_or_prompt_stops_the_lookup_at_once(self):
        self.curl(delay=10)
        picker, yolo = b"Profiles ", b"YOLO? (y/N) "
        for command, marker, answer, expected in (
                ("use", picker, b"q", 1), ("use", picker, b"\x03", 130),
                ("use tokyo", yolo, b"\x03", 130),
                ("use tokyo", yolo, signal.SIGTERM, None), ("use tokyo", yolo, signal.SIGHUP, None)):
            with self.subTest(command=command, answer=answer):
                self.curl_log.unlink(missing_ok=True)
                before = self.snapshot()
                status, output, elapsed = self.run_pty(command, [(marker, answer)])
                if expected is None:
                    self.assertNotEqual(status, 0)
                else:
                    self.assertEqual(status, expected, output)
                self.assertLess(elapsed, 3)
                self.assert_stopped()
                self.assertNotIn("Terminated", output)
                self.assertNotIn("Killed", output)
                self.assertEqual(self.snapshot(), before)

    def test_picker_and_prompt_come_first_and_a_late_answer_is_recorded_for_the_outgoing_profile(self):
        self.curl(delay=3)
        status, output, _ = self.run_pty("use", [(b"Profiles ", b"j\r"), (b"YOLO? (y/N) ", b"n\n")])
        self.assertEqual(status, 0, output)
        self.assertIn("Switched to tokyo", output)
        self.assertTrue(self.done.exists())
        self.assertEqual(self.weekly("sydney"), f"{RESET}\n")
        self.assertIsNone(self.weekly("tokyo"))
        self.assertEqual(Path(str(self.curl_log) + ".stdin").read_text(), f"Authorization: Bearer {TOKEN}\n")
        self.assertNotIn(TOKEN, self.curl_log.read_text())

    def test_already_active_records_a_late_answer(self):
        self.curl(delay=1)
        result = self.run_body("main use sydney --no-yolo")
        self.assertIn("already active", result.stdout)
        self.assertEqual(self.weekly("sydney"), f"{RESET}\n")

    def test_ctrl_c_while_waiting_for_the_answer_changes_nothing_when_already_active(self):
        self.curl(delay=10)
        mode = (self.accounts / ".launch-mode").read_bytes()
        # Printed just before the wait, which has no message of its own; the pause
        # lets the wait itself begin.
        self.mocks += '\neval "$(declare -f record_weekly_reset | sed "1s/record/original_record/")"\n'
        self.mocks += 'record_weekly_reset() { echo waiting; original_record_weekly_reset "$@"; }\n'
        status, output, elapsed = self.run_pty("use sydney --yolo", [(b"waiting", b"\x03")], pause=0.3)
        self.assertEqual(status, 130, output)
        self.assertLess(elapsed, 3)
        self.assert_stopped()
        self.assertEqual((self.accounts / ".launch-mode").read_bytes(), mode)
        self.assertEqual(list(self.accounts.glob(".launch-mode.*")), [])
        self.assertIsNone(self.weekly("sydney"))

    def test_failed_and_timed_out_lookups_keep_the_earlier_record(self):
        for delay, body, status in ((0, "", 22), (0.5, "", 28), (0.5, USAGE[:20], 28)):
            with self.subTest(body=body, status=status):
                (self.accounts / "sydney.weekly").write_text("1000000000\n")
                self.curl(delay, body, status)
                result = self.run_body("main use tokyo --no-yolo")
                self.assertIn("Switched to tokyo", result.stdout)
                self.assertEqual(self.weekly("sydney"), "1000000000\n")
                self.run_body("CCACC_NO_WEEKLY_RESET=1 main use sydney --no-yolo")

    def test_failed_use_with_captured_output_does_not_wait_for_the_lookup(self):
        self.curl(delay=10)
        # The failing step waits until the lookup has really started.
        self.mocks += 'check_ready() { until [ -s "$CURL_LOG" ]; do sleep 0.05; done; return 1; }\n'
        started = time.monotonic()
        # Reads stdout and stderr to their end, as a capturing caller does.
        result = self.run_body("main use tokyo --no-yolo", success=False)
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(result.stderr, "")
        self.assert_stopped()

    def test_disabled_lookup_reads_no_login_and_starts_nothing(self):
        self.fixture.env["CCACC_NO_WEEKLY_RESET"] = "1"
        self.run_body("start_weekly_reset; record_weekly_reset sydney")
        self.assertEqual(self.operations(), [])
        self.assertFalse(self.curl_log.exists())
        self.assertIsNone(self.weekly("sydney"))


class StopClaudeTests(unittest.TestCase):
    setUp = confirmation.UseConfirmationTests.setUp

    def stop(self, body, success=True):
        return self.fixture.run_process(
            ["/bin/bash", "-c", 'source "$FIXTURE_CORE" help >/dev/null\n' + body], success=success)

    def test_a_quick_exit_is_noticed_well_under_a_second(self):
        # The stand-in for Claude ends about 0.1 s after TERM.
        body = r'''
claude_process_ids() { [ -e "$HOME/gone" ] || echo 4242; }
kill() { { sleep 0.1; : > "$HOME/gone"; } & }
SECONDS_BEFORE=$(perl -MTime::HiRes=time -e 'print time')
stop_claude
perl -MTime::HiRes=time -e 'printf "took %.3f\n", time - $ARGV[0]' "$SECONDS_BEFORE"
'''
        took = float(self.stop(body).stdout.split("took ")[1])
        self.assertLess(took, 0.8)

    def test_kill_follows_only_after_about_five_seconds(self):
        # A fake clock: every sleep advances it, every process listing takes 0.06 s.
        body = r'''
clock() { printf '%s\n' "$1" >> "$HOME/clock"; }
claude_process_ids() { clock 0.06; echo 4242; }
sleep() { clock "$1"; }
kill() { clock "kill $*"; }
stop_claude
'''
        result = self.stop(body, success=False)
        self.assertIn("Claude Code is still running; account not switched", result.stdout)
        now, signals = 0.0, []
        for line in (self.home / "clock").read_text().splitlines():
            if line.startswith("kill "):
                signals.append((line, now))
            else:
                now += float(line)
        self.assertEqual([line for line, _ in signals], ["kill -TERM 4242", "kill -KILL 4242"])
        self.assertTrue(4.5 <= signals[1][1] - signals[0][1] <= 6, signals)
        self.assertTrue(4.5 <= now - signals[1][1] <= 6, now)


if __name__ == "__main__":
    unittest.main()
