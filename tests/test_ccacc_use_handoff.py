"""use --allow-handoff: opt-in session ownership transfer between accounts.

Fixture HOME with fake credentials and process control (see
test_ccacc_use_confirmation); stash/unstash and transcript rewriting are real.
"""
import json
import shutil
import unittest

import test_ccacc_use_confirmation as confirmation

OLD_ACCOUNT = "11111111-1111-4111-8111-111111111111"
OLD_ORG = "22222222-2222-4222-8222-222222222222"
NEW_ACCOUNT = "33333333-3333-4333-8333-333333333333"
NEW_ORG = "44444444-4444-4444-8444-444444444444"
OTHER_ACCOUNT = "55555555-5555-4555-8555-555555555555"
SLUG = "-Users-geminiwen-Code-demo"
OTHER_SLUG = "-Users-geminiwen-Code-other"
SESSION_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


def compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def borrow(source, names):
    def decorate(cls):
        for name in names:
            setattr(cls, name, source.__dict__[name])
        return cls
    return decorate


@borrow(confirmation.UseConfirmationTests, ("snapshot", "operations", "run_body", "run_pty"))
class HandoffTests(unittest.TestCase):
    def setUp(self):
        confirmation.UseConfirmationTests.setUp(self)
        self.config = self.home / ".claude.json"
        self.config.write_text(json.dumps({
            "userID": "outgoing-id",
            "oauthAccount": {"accountUuid": OLD_ACCOUNT, "organizationUuid": OLD_ORG,
                             "emailAddress": "old@example.com"},
            "mcpServers": {"shared": {"url": "shared-url-secret"}},
        }))
        self.credentials.write_text(json.dumps({
            "claudeAiOauth": {"accessToken": "latest-login-secret",
                              "accountUuid": OLD_ACCOUNT, "organizationUuid": OLD_ORG},
            "mcpOAuth": {"shared": "shared-secret"},
        }))
        self.write_profile("sydney", OLD_ACCOUNT, OLD_ORG, "old@example.com", "old-secret")
        self.write_profile("tokyo", NEW_ACCOUNT, NEW_ORG, "new@example.com", "target-secret")
        (self.accounts / ".timezones/sydney").write_text("Australia/Sydney\n")
        (self.accounts / ".timezones/tokyo").write_text("Asia/Tokyo\n")

        self.projects = self.home / ".claude/projects"
        demo = self.projects / SLUG
        demo.mkdir(parents=True)
        (demo / "memory").mkdir()
        (demo / "memory/note.md").write_text("project memory\n")

        # Eligible: owned by the outgoing account, with nested subagent transcript.
        self.main_lines = [
            compact({"type": "session-owner", "accountUuid": OLD_ACCOUNT, "organizationUuid": OLD_ORG,
                     "via": "login", "sessionId": SESSION_A, "note": "keep"}),
            compact({"type": "attachment", "uuid": "u1",
                     "attachment": {"type": "credential_org", "organizationUuid": OLD_ORG}}),
            compact({"type": "system", "subtype": "compact_boundary",
                     "compactMetadata": {"preCompactOrganizations": [OLD_ORG, NEW_ORG, "other-org"],
                                         "preTokens": 5}}),
            compact({"type": "user", "message": {"role": "user",
                     "content": "raw " + OLD_ACCOUNT + " " + OLD_ORG + " kept"}}),
        ]
        (demo / (SESSION_A + ".jsonl")).write_text("\n".join(self.main_lines) + "\n")
        agent_dir = demo / SESSION_A / "subagents"
        agent_dir.mkdir(parents=True)
        self.agent_lines = [
            compact({"type": "session-owner", "accountUuid": OLD_ACCOUNT,
                     "organizationUuid": OLD_ORG, "via": "login", "sessionId": SESSION_A}),
            compact({"type": "user", "message": {"role": "user",
                     "content": "subagent text " + OLD_ACCOUNT}}),
        ]
        (agent_dir / "agent-1.jsonl").write_text("\n".join(self.agent_lines) + "\n")
        (agent_dir / "agent-1.meta.json").write_text('{"agent":"meta"}\n')
        results_dir = demo / SESSION_A / "tool-results"
        results_dir.mkdir()
        (results_dir / "result.txt").write_text("tool output\n")

        # Not owned by the outgoing account: must stay with the outgoing stash.
        self.token_line = compact({"type": "session-owner", "accountUuid": "ANTHROPIC_AUTH_TOKEN",
                                   "sessionId": "token-session"})
        (demo / "token-session.jsonl").write_text(self.token_line + "\n")
        self.other_line = compact({"type": "session-owner", "accountUuid": OTHER_ACCOUNT,
                                   "organizationUuid": OLD_ORG, "via": "login",
                                   "sessionId": "other-account"})
        (demo / "other-account.jsonl").write_text(self.other_line + "\n")
        self.no_owner_line = compact({"type": "user", "message": {"role": "user", "content": "no owner"}})
        (demo / "no-owner.jsonl").write_text(self.no_owner_line + "\n")

        # Target's own archived sessions to merge with the handed-off ones.
        target_demo = self.accounts / "tokyo/projects" / SLUG
        target_demo.mkdir(parents=True)
        self.target_line = compact({"type": "session-owner", "accountUuid": NEW_ACCOUNT,
                                    "organizationUuid": NEW_ORG, "via": "login",
                                    "sessionId": "existing-tokyo"})
        (target_demo / "existing-tokyo.jsonl").write_text(self.target_line + "\n")
        target_other = self.accounts / "tokyo/projects" / OTHER_SLUG
        target_other.mkdir(parents=True)
        (target_other / "other.jsonl").write_text(self.target_line + "\n")

    def write_profile(self, name, account, org, email, token):
        (self.accounts / (name + ".json")).write_text(json.dumps({
            "userID": name + "-id",
            "oauthAccount": {"accountUuid": account, "organizationUuid": org, "emailAddress": email,
                             "organizationName": name.title() + " Org"},
        }))
        (self.accounts / (name + ".credentials")).write_text(json.dumps({
            "claudeAiOauth": {"accessToken": token, "accountUuid": account, "organizationUuid": org},
        }))

    def switch(self, args="tokyo --no-yolo --allow-handoff", success=True):
        return self.run_body("main use " + args, success=success)

    def assert_refused_unchanged(self, result, message):
        self.assertIn(message, result.stderr)
        self.assertIn("account unchanged", result.stderr)
        self.assertNotIn("Switched", result.stdout)
        self.assertEqual(self.operations(), [])
        self.assertEqual((self.accounts / ".active").read_text(), "sydney\n")

    def test_handoff_moves_and_rewrites_owned_sessions(self):
        result = self.switch()
        self.assertIn("Switched to tokyo", result.stdout)
        self.assertIn("Handed off 1 session to tokyo", result.stderr)
        self.assertEqual((self.accounts / ".active").read_text(), "tokyo\n")

        live_demo = self.projects / SLUG
        handed = (live_demo / (SESSION_A + ".jsonl")).read_text().splitlines()
        self.assertEqual(len(handed), len(self.main_lines))
        owner = json.loads(handed[0])
        self.assertEqual(owner["accountUuid"], NEW_ACCOUNT)
        self.assertEqual(owner["organizationUuid"], NEW_ORG)
        self.assertEqual(owner["via"], "login")
        self.assertEqual(owner["note"], "keep")
        self.assertEqual(owner["sessionId"], SESSION_A)
        self.assertEqual(json.loads(handed[1])["attachment"]["organizationUuid"], NEW_ORG)
        self.assertEqual(json.loads(handed[2])["compactMetadata"]["preCompactOrganizations"],
                         [NEW_ORG, "other-org"])
        # User content mentioning the old identifiers is not rewritten.
        self.assertEqual(handed[3], self.main_lines[3])

        nested = (live_demo / SESSION_A / "subagents/agent-1.jsonl").read_text().splitlines()
        nested_owner = json.loads(nested[0])
        self.assertEqual(nested_owner["accountUuid"], NEW_ACCOUNT)
        self.assertEqual(nested_owner["organizationUuid"], NEW_ORG)
        self.assertEqual(nested[1], self.agent_lines[1])
        self.assertEqual((live_demo / SESSION_A / "subagents/agent-1.meta.json").read_text(),
                         '{"agent":"meta"}\n')
        self.assertEqual((live_demo / SESSION_A / "tool-results/result.txt").read_text(),
                         "tool output\n")
        # Project memory is not a session and stays with the outgoing account.
        self.assertFalse((live_demo / "memory/note.md").exists())
        self.assertEqual((self.accounts / "sydney/projects" / SLUG / "memory/note.md").read_text(),
                         "project memory\n")

        # Target's own sessions survive the merge.
        self.assertEqual((live_demo / "existing-tokyo.jsonl").read_text(), self.target_line + "\n")
        self.assertEqual((self.projects / OTHER_SLUG / "other.jsonl").read_text(),
                         self.target_line + "\n")
        self.assertFalse((self.accounts / "tokyo/projects").exists())

        # Sessions not owned by the outgoing account stay behind untouched.
        for name, line in (("token-session.jsonl", self.token_line),
                           ("other-account.jsonl", self.other_line),
                           ("no-owner.jsonl", self.no_owner_line)):
            self.assertFalse((live_demo / name).exists())
            self.assertEqual((self.accounts / "sydney/projects" / SLUG / name).read_text(), line + "\n")
        self.assertFalse((self.accounts / "sydney/projects" / SLUG / (SESSION_A + ".jsonl")).exists())
        self.assertFalse((self.accounts / "sydney/projects" / SLUG / SESSION_A).exists())

    def test_default_use_does_not_hand_off_or_rewrite(self):
        result = self.switch("tokyo --no-yolo")
        self.assertIn("Switched to tokyo", result.stdout)
        self.assertNotIn("Handed off", result.stderr)
        live_demo = self.projects / SLUG
        self.assertFalse((live_demo / SESSION_A).exists())
        self.assertFalse((live_demo / (SESSION_A + ".jsonl")).exists())
        self.assertEqual((live_demo / "existing-tokyo.jsonl").read_text(), self.target_line + "\n")
        original = "\n".join(self.main_lines) + "\n"
        self.assertEqual((self.accounts / "sydney/projects" / SLUG / (SESSION_A + ".jsonl")).read_text(),
                         original)
        self.assertEqual((self.accounts / "sydney/projects" / SLUG / SESSION_A / "subagents/agent-1.jsonl").read_text(),
                         "\n".join(self.agent_lines) + "\n")

    def write_extras(self):
        """Per-session data outside projects/: SESSION_A's (moves) and another session's (stays)."""
        transcript = self.projects / SLUG / (SESSION_A + ".jsonl")
        with transcript.open("a") as stream:
            stream.write(compact({"type": "user", "slug": "calm-blue-fox"}) + "\n")
        mine = [f"file-history/{SESSION_A}/abc@v2", f"tasks/{SESSION_A}/1.json",
                f"todos/{SESSION_A}-agent-{SESSION_A}.json", "plans/calm-blue-fox.md",
                "plans/calm-blue-fox-agent-1.md"]
        # A longer slug that only starts the same belongs to another session.
        others = ["file-history/other-account/abc@v1", "tasks/other-account/1.json",
                  "todos/other-account.json", "plans/calm-blue-fox-of-other.md"]
        plans = self.home / ".claude/plans"
        if plans.is_symlink():
            plans.unlink()  # the shared fixture's dangling link
        for name in mine + others:
            path = self.home / ".claude" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("sydney " + name)
        return mine, others

    def test_handoff_moves_session_extras(self):
        mine, others = self.write_extras()
        # Left in the target by an earlier handoff: merged, the incoming copy wins.
        stale = self.accounts / "tokyo/file-history" / SESSION_A
        stale.mkdir(parents=True)
        (stale / "abc@v1").write_text("earlier")
        (stale / "abc@v2").write_text("stale")
        result = self.switch()
        self.assertNotIn("Could not hand off", result.stderr)
        for name in mine:
            self.assertEqual((self.home / ".claude" / name).read_text(), "sydney " + name)
            self.assertFalse((self.accounts / "sydney" / name).exists(), name)
        self.assertEqual((self.home / ".claude/file-history" / SESSION_A / "abc@v1").read_text(), "earlier")
        for name in others:
            self.assertFalse((self.home / ".claude" / name).exists(), name)
            self.assertEqual((self.accounts / "sydney" / name).read_text(), "sydney " + name)

    def test_session_extras_stay_without_handoff(self):
        mine, others = self.write_extras()
        self.switch("tokyo --no-yolo")
        for name in mine + others:
            self.assertFalse((self.home / ".claude" / name).exists(), name)
            self.assertEqual((self.accounts / "sydney" / name).read_text(), "sydney " + name)

    def test_terminal_asks_before_handing_off(self):
        args, prompt = ["tokyo", "--no-yolo", "--allow-handoff"], b"Hand them off? (y/N) "
        before = self.snapshot()
        for answer in (b"\n", b"n\n"):
            status, stderr, _ = self.run_pty(args, yolo_answer=answer, prompt=prompt)
            self.assertEqual(status, 1, stderr)
            self.assertIn("Cancelled; nothing changed", stderr)
            self.assertEqual(self.snapshot(), before)
            self.assertEqual(self.operations(), [])
        status, stderr, _ = self.run_pty(args, yolo_answer=b"y\n", prompt=prompt)
        self.assertEqual(status, 0, stderr)
        self.assertIn("1 session will move to 'tokyo' and be marked as owned by Tokyo Org", stderr)
        self.assertEqual((self.accounts / ".active").read_text(), "tokyo\n")

    def test_interrupt_while_moving_loses_nothing(self):
        mine, _ = self.write_extras()
        # Ctrl-C reaches ccacc while the first transcript is being rewritten.
        self.mocks += """
eval "$(declare -f handoff_filter | sed '1s/handoff_filter/real_filter/')"
handoff_filter() { /bin/bash -c 'kill -INT "$PPID"; kill -INT '"$$"; real_filter "$1"; }
"""
        result = self.switch()
        self.assertIn("Handed off 1 session", result.stderr)
        self.assertEqual((self.accounts / ".active").read_text(), "tokyo\n")
        self.assertTrue((self.projects / SLUG / (SESSION_A + ".jsonl")).exists())
        self.assertEqual((self.home / ".claude" / mine[0]).read_text(), "sydney " + mine[0])
        self.assertIn("old@example.com", (self.accounts / "sydney.json").read_text())

    def test_session_that_cannot_move_stays_and_the_switch_completes(self):
        self.mocks += "\nhandoff_filter() { return 1; }\n"
        result = self.switch()
        self.assertIn(f"Could not hand off session {SESSION_A}; it stays with 'sydney'", result.stderr)
        self.assertNotIn("Handed off", result.stderr)
        self.assertEqual((self.accounts / ".active").read_text(), "tokyo\n")
        stash = self.accounts / "sydney/projects" / SLUG
        self.assertEqual((stash / (SESSION_A + ".jsonl")).read_text(), "\n".join(self.main_lines) + "\n")
        self.assertEqual(list(self.home.rglob(".ccacc-handoff.*")), [])

    def test_session_opened_before_claude_closes_moves_too(self):
        late = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
        folder = self.projects / SLUG
        self.mocks += f"""
eval "$(declare -f stop_claude | sed '1s/stop_claude/real_stop/')"
stop_claude() {{ cp "{folder}/{SESSION_A}.jsonl" "{folder}/{late}.jsonl"; real_stop "$@"; }}
"""
        result = self.switch()
        self.assertIn("Handed off 2 sessions", result.stderr)
        self.assertTrue((folder / (late + ".jsonl")).exists())

    def test_no_question_without_a_terminal_or_with_close_claude(self):
        result = self.switch("tokyo --close-claude --allow-handoff")
        self.assertIn("owned by Tokyo Org", result.stderr)
        self.assertNotIn("Hand them off?", result.stderr)

    def test_refuses_without_target_identity(self):
        (self.accounts / "tokyo.json").write_text('{"userID":"target-id"}')
        before = self.snapshot()
        result = self.switch(success=False)
        self.assert_refused_unchanged(result, "Account 'tokyo' has no account identity")
        self.assertEqual(self.snapshot(), before)

    def test_refuses_without_current_identity(self):
        self.config.write_text('{"userID":"outgoing-id"}')
        before = self.snapshot()
        result = self.switch(success=False)
        self.assert_refused_unchanged(result, "Current login has no account identity")
        self.assertEqual(self.snapshot(), before)

    def test_refuses_same_account(self):
        before = self.snapshot()
        result = self.switch("sydney --no-yolo --allow-handoff", success=False)
        self.assert_refused_unchanged(result, "needs a different saved account")
        self.assertEqual(self.snapshot(), before)

    def test_refuses_logged_out_session(self):
        (self.accounts / ".active").unlink()
        result = self.switch(success=False)
        self.assertIn("needs an active saved account", result.stderr)
        self.assertIn("account unchanged", result.stderr)
        self.assertEqual(self.operations(), [])
        self.assertFalse((self.accounts / ".active").exists())

    def test_refuses_target_collision(self):
        collision = self.accounts / "tokyo/projects" / SLUG / (SESSION_A + ".jsonl")
        collision.write_text(self.target_line + "\n")
        before = self.snapshot()
        result = self.switch(success=False)
        self.assert_refused_unchanged(result, "--allow-handoff target already exists")
        self.assertEqual(self.snapshot(), before)

    def test_refuses_unsafe_session_folder(self):
        demo = self.projects / SLUG
        outside = self.fixture.fixture / "outside-folder"
        outside.mkdir()
        (outside / "secret.txt").write_text("do not move\n")
        shutil.rmtree(demo / SESSION_A)
        (demo / SESSION_A).symlink_to(outside)
        before = self.snapshot()
        result = self.switch(success=False)
        self.assert_refused_unchanged(result, "Unsafe session folder")
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
