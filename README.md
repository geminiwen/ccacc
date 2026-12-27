# ccacc

Switch official Claude Code accounts on macOS, keeping each account's
login, account-bound configuration, history and session files together.

## Requirements

- macOS only. Claude logins are read from and written to the macOS keychain
  with `/usr/bin/security`; the installer and every command except `help` and
  `--version` refuse other platforms.
- Bash (the system Bash 3.2 works), `curl` and `jq`. `openssl` is needed only
  once, to convert encrypted login backups made by older versions.
- Bash or Zsh as the interactive shell for the launch hook.

## Installation

Install or reinstall with:

```bash
curl -fsSL https://raw.githubusercontent.com/geminiwen/ccacc/main/install.sh | bash
source "$HOME/.ccacc-shell/hook.sh"
```

The installer deploys `ccacc` and its required `ccacc_shell.sh` companion together
from the latest [GitHub Release](https://github.com/geminiwen/ccacc/releases/latest),
resolved once to a single commit, into `~/.local/bin` by default. If the latest
Release cannot be looked up, it stops and leaves any existing installation unchanged. It configures the hook
without requiring a saved account, passwords or Claude credentials. Source the
printed hook path once to activate it in the current shell, or open a new
interactive terminal. The hook adds the installed directory to PATH. Keep both
files together; moving them or changing shell startup files can require a reinstall.

For zsh, the hook goes at the end of `.zshrc`, `.zlogin` and `.zshenv`. `.zshenv`
covers zsh scripts and `zsh -c`, which read nothing else. It is managed in your home
directory and, if you move `ZDOTDIR`, there too, because zsh reads one or the other
depending on whether `ZDOTDIR` was already set. For Bash, it goes in `.bashrc` and
your login file; Bash has no file like `.zshenv`, so Bash scripts and `bash -c` do
not load the hook.

To choose another absolute **bin directory**:

```bash
curl -fsSL https://raw.githubusercontent.com/geminiwen/ccacc/main/install.sh | bash -s -- --prefix /absolute/path/to/bin
```

To install something other than the latest Release, set `CCACC_INSTALL_REF` to a
branch, tag or full commit; it skips the Release lookup. `CCACC_INSTALL_REF=main`
installs the development branch:

```bash
curl -fsSL https://raw.githubusercontent.com/geminiwen/ccacc/main/install.sh | CCACC_INSTALL_REF=main bash
```

Installation rejects symlinked targets or path components. It does not install
packages or require `sudo`. If deployment succeeds but shell setup fails, follow
the printed repair command or rerun the installer after resolving the error.

## Updates

```bash
ccacc update          # Install the latest Release over this ccacc
ccacc update --force  # Reinstall even when already on the latest Release
```

`update` asks GitHub for the latest Release and, when it is newer than the running
version, runs the installer from `main` with `--prefix` set to the directory of the
running `ccacc`. The installer keeps `~/.ccacc/settings.json` and redoes the shell
setup. When already on the latest Release it says so and changes nothing, unless
`--force` is given.

The update check and the installer ask the GitHub API first. When it refuses or
fails (for example because a shared address has used up its anonymous rate limit),
they read the same answer from github.com instead. If that fails too, nothing is
changed and `update` and the installer say why.

At most once a day, `list`, `current` and `use` look up the latest Release in the
background (they never wait for it) and cache the answer in
`~/.ccacc/update-check.json`. When the cached Release is newer, they print one line
to standard error, e.g. `ccacc 1.2.0 is available (you have 1.1.0); run 'ccacc update'`;
for `use` it comes after the switch, never inside the picker. Other commands never
check. Failures are silent. Set `CCACC_NO_UPDATE_CHECK=1` to turn off both the
lookup and the line.

## Account workflow

```bash
ccacc save personal --timezone Asia/Tokyo    # Save the current login and name it
ccacc new                                   # Back up/confirm, choose optional TZ and Surge policies, log out
claude /login                               # Login in the unnamed session
ccacc save work                              # Choose work's saved timezone independently
ccacc use personal                          # Auto-back up outgoing account, choose YOLO, switch
ccacc use                                   # Pick a saved profile in the terminal
ccacc list                                  # List profiles; ls is an alias
ccacc list --json                           # The same profiles as one JSON document, for programs
ccacc current                               # Show current email, saved name, weekly reset and login expiry
ccacc timezone                              # Read the current session timezone
ccacc timezone work                         # Read a saved profile's timezone
ccacc rename work office                    # Rename a profile; login, history and YOLO choice follow
ccacc rm work                               # Confirm deletion of that profile and stash
ccacc usage daily                           # ccusage over the current and all saved accounts
ccacc help
```

`save <name>` creates a new profile or refreshes the **active** one under its own
name. If `<name>` already exists (its profile JSON, login backup, saved timezone
or history stash) and is not the active profile, save fails before any prompt or
change:

```text
Error: Account 'work' already exists and is not active; choose another name, or run 'ccacc use work' / 'ccacc rm work' first
```

Save and use need no password: login backups are plain files (see below). Save leaves
history and session directories in place while that account is active.
Deleting an active profile leaves its current login/history in place but removes
its saved identity, backup, timezone, policy choices and stored stash.

## Timezones and launches

After the backup step, `new` offers UTC, Asia/Tokyo, Asia/Jakarta, Australia/Sydney,
Asia/Singapore, America/New_York, America/Los_Angeles, or a custom IANA timezone. Blank or EOF means default: `TZ` is genuinely unset in the Claude
child process. `q` cancels; invalid input fails before process shutdown or account
changes. The command accepts no arguments and never infers a zone from aliases,
account names, host settings or the calling shell's `TZ`.

A selected zone applies immediately to the unnamed session, before login or save.
It does **not** choose the timezone for a later save. Save's priority is:

1. Explicit `ccacc save <name> --timezone <ZONE>`.
2. When re-saving the active profile, its existing timezone.
3. Its own required preset/custom picker, with no blank/default choice.

A successful save or use clears unnamed-session metadata; failed saves retain it.
Repeated `new` with a blank/default choice clears any previous selection. Saved
zones live in `~/.claude/accounts/.timezones/<name>`; an explicit unnamed selection
uses the private validated `.unnamed-session` record. Legacy raw
`.pending-timezone` is never trusted. The read-only `timezone` getter prints one
validated zone with status `0`, or returns empty output and status `3` for an
unnamed default. Invalid active metadata returns status `1` and blocks hooked launch.

`use`, `new`, `save` and `rm` of the active profile also write that zone to `env.TZ` in
`~/.claude/settings.json`, so Claude started without the hook gets it too. A default
session has no zone, so `env.TZ` is removed. Other `env` variables are kept. Claude Code
prefers this value over the shell's `TZ`; do not edit it by hand, the next `use` resets it.
Save and rm only warn if they cannot update it.

On every hooked `claude` launch, the hook reads the current zone and forces
`BROWSER=false`. Only the child environment changes; the caller's `TZ` and
`BROWSER` stay unchanged. The hook calls the native `claude` executable on PATH,
bypassing aliases/functions and copying no old wrappers or fixed flags. It
forwards caller arguments and exit status, without prompting or reading stdin.
In zsh scripts and `zsh -c` the hook sets only the zone and `BROWSER`: it never
turns YOLO on and leaves PATH alone.

Only `use` requires a verified installed hook, including when choosing the active
profile. Save/new do not install, repair or require it, but still require the
companion's path-safety helpers. Without an activated hook, its launch environment
guarantees do not apply. Reinstall when the installed pair or managed hook is stale;
inspect modified/orphaned hook files before following repair instructions.

## Switching and permissions

No-name `use` opens a terminal picker: Up/Down or `j`/`k` moves, Return selects,
and `q`, Esc, Ctrl-C or EOF cancels. It requires terminal stdin and stderr.
Each row shows the profile name, its Claude plan, email and timezone, in colour
unless `NO_COLOR` is set; `list` shows the plan in brackets too. The plan comes
from the saved account metadata only: Claude's own plan name (such as Ultra) when
it is recorded, otherwise the organization type (Team, Enterprise, Pro or Max).

Switching between saved accounts automatically saves the latest outgoing login
and account configuration, then archives its history/session/cache paths,
including `~/.claude/sessions`. After saving and archival succeed, it prints one
summary line on stderr, without printing any contents:

```text
✓ Backed up personal: login, config, 9 history items → ~/.claude/accounts/personal
✓ Switched to work (work@example.com)
```

`-v`/`--verbose` also lists the login backup, configuration snapshot and every
archived path. Named noninteractive switches need no backup confirmation:

```bash
ccacc use work --no-yolo
ccacc use work --yolo
ccacc use work --no-yolo --verbose
ccacc use work --no-yolo --allow-handoff
```

`--allow-handoff` is opt-in and off by default. When switching from the active
saved account to a different one, it hands the active account's sessions to the
target: transcripts under `~/.claude/projects` whose `session-owner` record
belongs to the outgoing account are rewritten to the target's account and
organization IDs (including `credential_org` attachments and
`preCompactOrganizations` compaction records, and `*.jsonl` files inside each
session's sibling folder such as subagent transcripts), then moved out of the
outgoing stash so the target can resume them. This is the last step of the switch:
a session that cannot move stays with the outgoing account, with a warning, and
Ctrl-C has no effect until the switch is complete. Each session's
file history (used by rewind), tasks, todos and plans move with it. Sessions
owned by an environment token, another account or with no owner record, and
project `memory/` folders, stay with the outgoing account. The switch refuses,
changing nothing, when the outgoing login or the target profile has no saved
account identity, when no saved account is active, when the selected account is
already active, or when a target session path already exists or is unsafe (such
as a symlink). Handed-off conversations become part of the target account's
history: that organization's admins may be able to read them. Because ownership is
rewritten, Claude Code no longer asks before continuing them under another account;
ccacc says how many sessions move and to which organization, and on a terminal asks
`Hand them off? (y/N)` first. No/blank/EOF cancels the switch. `--close-claude` and
noninteractive use print the notice without asking.

On a terminal, use asks `YOLO? (y/N)` unless `--yolo` or `--no-yolo` is explicit
(or `alwaysYOLO` is set, see below). No/blank/EOF chooses normal permissions;
Ctrl-C cancels before account changes. Noninteractive use defaults to normal
permissions. The old `--yes` option has been removed and is rejected as an unknown
option. YOLO adds `--dangerously-skip-permissions` to hooked Claude
launches while that profile is active; caller-supplied flags are still forwarded.
Zsh scripts and `zsh -c` always keep normal permissions; login or interactive shells
(including `zsh -lc`) use YOLO.
The choice belongs to the current selection, not the profile backup. Successful
save/new clear it; until the next `use`, hooked launches (including the unnamed
session after `new`) follow `alwaysYOLO`, and use normal permissions without it.

Choosing the already-active profile changes its launch mode without reloading an
older backup. A clean logged-out unnamed session can use a saved profile directly;
unsaved login or unowned history/session files must be saved first. An otherwise clean unnamed session may retain an empty sessions registry
directory; any entries, including hidden files or links, still require saving.
If the unnamed session is not logged in (for example Claude Code was launched after
`new` and quit at its login screen), `use` lists the files it left behind and asks
once whether to discard the listed files and switch; only `y`
continues. Without a terminal it refuses and suggests `ccacc new`, then `ccacc use <name>`.
If Claude Code is running, `save`, switching `use` and `new` first ask
`Claude Code is running. Close it now? (y/N)`. Only `y` closes it and continues;
any other answer cancels with nothing changed. Without a terminal they refuse
instead of asking, and they never close the Claude Code session that runs ccacc.

A program that has already asked its user can pass `--close-claude` to a named
`use`: it closes a running Claude Code without asking and works without a
terminal. It still never closes the Claude Code session that runs ccacc (or any
other parent process), and every other check stays. `use --close-claude` never
reads the terminal or stdin. Where `use` would otherwise ask something, it
refuses with nothing changed: without a name (no picker), when the logged-out
session left files behind (run `ccacc new` first), and when login backups from an
older ccacc are still encrypted (run `ccacc use <name>` in a terminal once).
Without `--yolo` or `--no-yolo` it follows `alwaysYOLO`, else normal permissions,
as for any noninteractive `use`:

```bash
ccacc use work --close-claude --no-yolo
```
Switching stops Claude Code processes owned by the current user, including
those using other config directories; it leaves those other directories' credentials
and files unchanged. Fully quit Claude.app and its browser-extension helpers
before cleanup; ccacc warns and refuses cleanup while those owners remain live.
Claude Code and Claude.app running under another macOS user are never closed and
do not block cleanup; each macOS user installs ccacc and keeps accounts separately.

## Settings

ccacc optionally reads `~/.ccacc/settings.json`; the `ccacc` command never
creates or edits it. When the file does not exist, the installer asks once on the
terminal `Always turn on YOLO (skip Claude permission prompts) when switching
accounts? (y/N)` and saves the answer as `alwaysYOLO` (blank means No). It never
asks or writes when the file already exists or no terminal is available, so
reinstalling keeps your choice. The file must contain one JSON object; unknown
keys are ignored.

```json
{
  "alwaysYOLO": true
}
```

| Key | Type | Effect |
| --- | --- | --- |
| `alwaysYOLO` | boolean | When `true`, every `ccacc use` without `--yolo` or `--no-yolo` turns YOLO on without asking, on a terminal or not, and says so on stderr. `--no-yolo` still wins. It also applies when no choice is recorded: after `new` (the unnamed session, including `claude /login`) and after `save`. Missing or `false` keeps the `YOLO? (y/N)` behaviour. |
| `hooks.PostUse` | array | Commands to run after `ccacc use` has switched to another account; see [PostUse hooks](#postuse-hooks). Missing means no hooks. |

YOLO means hooked Claude launches skip permission prompts, so enable this only if
you accept that for every account you switch to. `use` reads the file before any
picker, backup migration, process stop or account change. If the file exists but
cannot be read, is not valid JSON, is not an object, or `alwaysYOLO` is not a
boolean, `use` fails with an error naming the file and changes nothing.

### PostUse hooks

`hooks.PostUse` runs your own commands after a switch, in the same shape as
[Claude Code's hooks](https://code.claude.com/docs/en/hooks):

```json
{
  "hooks": {
    "PostUse": [
      {
        "matcher": "work|client",
        "hooks": [
          { "type": "command", "command": "~/bin/after-switch.sh", "timeout": 30 }
        ]
      }
    ]
  }
}
```

Each entry of `PostUse` is a group with an optional `matcher` and a `hooks` list.
A `matcher` that is missing, `""` or `"*"` matches every account; otherwise it is
split on `|` and each part is compared with the new account's name exactly (no
regular expressions or wildcards). Each handler needs `"type": "command"` and a
non-empty `command`; `timeout` is optional, in whole seconds, and defaults to 600.

When they run: only after a switch to a different account has fully succeeded,
right after the `✓ Switched to <name> (<email>)` line, including
`use <name> --close-claude`. They do not run when the chosen account is already
active, when `use` fails or is cancelled, or for any other command.

Every matching handler runs at the same time as the others, through
`sh -c "<command>"` in the directory and environment you ran `ccacc use` from, and
`use` waits for all of them before it exits. Each one gets a single JSON object on
stdin (no extra environment variables):

| Field | Value |
| --- | --- |
| `hook_event_name` | Always `"PostUse"` |
| `account` | The account just switched to |
| `previous_account` | The account switched away from, or `null` after `new` (the unnamed session) |
| `email` | The new account's email, or `null` when unknown |
| `timezone` | The new account's saved timezone, e.g. `"Asia/Tokyo"` |
| `yolo` | `true` or `false`: the launch mode chosen for this switch |
| `cwd` | The directory you ran `ccacc use` from |

Hook output (stdout and stderr) goes to ccacc's stderr, so `use`'s own stdout is
unchanged. A hook that runs past its timeout is stopped together with the
processes it started (TERM, then KILL after 2 seconds). A non-zero exit, a timeout
or a command that cannot start only prints a warning naming the command and the
exit code or timeout; `use` still exits 0, because the account did switch. Exit
code 2 means nothing special. Interrupting `use` (Ctrl-C) while hooks run stops them.

Hooks must not be interactive. Each hook runs in its own process group, so a hook
that reads the terminal (reading `/dev/tty`, a full-screen program, a password
prompt) is stopped by the system and only ends at its timeout (600 seconds by
default).

A hook that starts a long-running background process must redirect that
process's output, e.g. `my-daemon >/dev/null 2>&1 &`. Otherwise a caller that
reads ccacc's stderr through a pipe (a script, Orca) keeps waiting until that
background process exits. In a terminal this does not block.

`use` checks this setting before any picker or change: if `hooks` has any other
shape (an event other than `PostUse`, a handler type other than `command`, an
unknown key, a wrong type or a timeout that is not a positive whole number), it
fails with an error and leaves the account unchanged. Other commands ignore
`hooks`.

## Weekly reset

`save`, `new` and `use` read the live login's weekly limit reset time once, first
thing (for `use`, the outgoing account's), from the same endpoint Claude Code's
`/usage` reads, and record it as `~/.claude/accounts/<name>.weekly`. `use` looks
it up in the background while you choose. `list`, the
`use` picker and `current` then show how long until the next reset, rolled
forward a week at a time and rounded down (`4d 7h`, `7h`, `35m`), without going
online again; `current` adds the time itself in this computer's timezone. A profile with no
recorded reset shows none. The lookup uses only an unexpired access token from the
Keychain (never refreshes it) and passes it to `curl` on standard input; when it
fails, an earlier record stays. Set `CCACC_NO_WEEKLY_RESET=1` to turn it off.

## Login expiry

`list` (the LOGIN column) and `current` show when each saved login stops
renewing itself: the time its refresh token expires. After that the profile
needs a fresh `/login`. The time turns yellow with less than 7 days left and
reads `expired` in red once past. The active profile reads the live Keychain
login, which Claude Code may have renewed since the last save; other profiles
read their login backup. Only the timestamp is read; tokens are never shown or
sent anywhere.

`list` prints one line per profile under a header. When that table is wider
than the terminal, each profile takes two lines instead: name, email and plan,
then the weekly reset, login expiry and Surge policies underneath.

## Listing for programs

`ccacc list --json` (or `ls --json`) prints exactly one JSON document on stdout,
without colour; notes and errors go to stderr, and an error exits non-zero. The
profiles come in the same order as the table:

```json
{
  "version": 1,
  "active": "work",
  "accounts": [
    {
      "name": "work",
      "email": "work@example.com",
      "plan": "Max",
      "weeklyResetAt": 1797000000,
      "loginExpiresAt": 1798000000,
      "surge": {"Claude": "JP1"},
      "timezone": "Asia/Tokyo",
      "active": true
    }
  ]
}
```

`active` is the active saved profile, or `null` for an unnamed session or while
recovery is pending. `plan` is the label the table shows. `weeklyResetAt` is the
next weekly reset and `loginExpiresAt` the login expiry, both in Unix seconds and
read the same way as for the table. `surge` holds the saved Surge choices and
`timezone` the saved zone. Any value ccacc does not know is `null`. With no saved
profiles the list is empty: `{"version":1,"active":null,"accounts":[]}`.

## Backup boundaries

| Operation | Saved or moved data |
| --- | --- |
| `save <name>` | Creates a new profile or refreshes the active one; other existing names are refused. Only `claudeAiOauth` goes into `<name>.credentials`; account-bound `~/.claude.json` fields go into `<name>.json`. Save also records the independently chosen timezone and optional Surge policies. Live directories stay in place. |
| `use <name>` | Updates the outgoing login/config backup, moves its account directories into `~/.claude/accounts/<outgoing>/`, and restores the target's saved login/config and directory stash. Saved timezone and Surge choices stay unchanged. With `--allow-handoff`, sessions owned by the outgoing account move to the target instead, with their ownership IDs rewritten. |
| `new` | Never creates a named profile. If the current login matches the active profile, it first refreshes that profile's login/config backup (like `use` does for the outgoing account) without asking. If nobody is logged in and no profile is active, it cleans without asking. Otherwise (logged out while a profile is active, a login that does not match the active profile, or a login with no active profile) it asks for confirmation first and never updates any saved profile. It then logs out and resets account state. Archive paths move into the matching active profile's stash; unmatched/unnamed paths are cleared. |

ccacc writes the `Claude Code-credentials` keychain item the same way Claude Code
does: through `/usr/bin/security` with hex data on `security -i`'s standard input,
so the secret never appears in process arguments. The item keeps the access
settings Claude Code expects, so switching does not cause extra "security wants to
use your confidential information" prompts. Only a large item (roughly 1,900 bytes
or more, which no longer fits one `security -i` command line) is passed as an
argument instead, as Claude Code also does, with a warning.

Nothing ccacc saves is encrypted. The login backup `~/.claude/accounts/<name>.credentials`
is plain JSON holding only `claudeAiOauth` (the Claude access and refresh tokens),
written with mode 600 inside the private `accounts` folder. Anyone who can read
your home folder, or a copy of it such as a Time Machine backup, can use that
login. Profile JSON and stashed files, including session JSON and `.key` bytes,
are stored the same way. Session archival preserves those bytes; it does not
restart stopped processes or recreate running sessions.

Older versions encrypted login backups as `<name>.credentials.enc` with a master
password. The first `save` or `use` that finds such files asks for that password
once, converts every backup to a plain file, and only then removes the encrypted
files and `.check.enc`. A converted backup keeps its original fields: one written
before logins became login-only can still carry `mcpOAuth`, which restore writes
back. A wrong or missing password, or any failure, leaves the encrypted backups
untouched and changes nothing else. `rm` deletes either form without a password.

The archive includes these `~/.claude` paths:

```text
backups/  debug/  file-history/  feedback/drafts/  paste-cache/  plans/
projects/  sessions/  session-env/  shell-snapshots/  statsig/  tasks/
telemetry/  todos/  stats-cache.json  history.jsonl  gh-pr-status-cache.json
```

It also includes `~/Library/Caches/claude-cli-nodejs`. `feedback/drafts` is stored
under the stash label `feedback-drafts`; the external CLI cache uses
`cli-nodejs-cache`. `new` additionally clears bounded `daemon`, `jobs`,
remote/policy cache files, plugin directory/catalog caches and recognized
timestamped cleaner recovery copies. Those extra runtime paths are not part of
the account archive.

Every successful `use` (including selecting the active profile again) and `new`
deletes `~/.claude/skills/.trash`, `~/.claude/skills/synced`, `~/.claude/plugins/synced`
and their copies under `~/.claude/accounts/.switch-data` (`skills/synced`,
`plugins/synced`). ccacc never saves or restores synced skills or synced plugins:
Claude Code downloads both again from claude.ai for the logged-in account.
Cancelling leaves these directories untouched. Local skills and plugins
(including `plugins/.trash`) stay in place.

Every successful `use` (including selecting the active profile again) and `new`
also turn off artifacts, [skill sync](https://code.claude.com/docs/en/skills#turn-off-skill-sync),
plugin sync and [claude.ai connectors](https://code.claude.com/docs/en/mcp#disable-claude-ai-connectors)
(Gmail, Slack and so on) by setting the top-level `enableArtifact`, `syncClaudeAiSkills`
and `syncClaudeAiPlugins` to `false` and `disableClaudeAiConnectors` to `true` in
`~/.claude/settings.json`. MCP servers you added yourself keep working.
ccacc preserves other settings, creates the file if missing and skips writing if
nothing changes. A symlink or invalid JSON object blocks the operation.
The same file's `env.TZ` follows the session timezone, see [below](#timezones-and-launches).

Every successful `use` (including selecting the active profile again) also sets
`hasTrustDialogAccepted` to `true` for your home folder under `projects` in
`~/.claude.json`, because Claude Code does not record the answer of its own trust dialog
there. Claude Code then treats the folders below your home as trusted too, so it no
longer asks before opening one of them. Everything else in the file is kept; if it
cannot be updated, `use` only warns. `new` does not do this.

Every actual `use` switch clears `policy-limits.json`, its `.stamp.json` and
`.signature.json` files, `remote-settings.json`, its `.signature.json` and
`.synced-at` files, `cache/model-catalog`, `cache/my-closed-issues.json` and
`mcp-needs-auth-cache.json`. Claude Code can rebuild these.

For data that can contain several accounts at once, `use` keeps a private store
under `~/.claude/accounts/.switch-data`. It restores only entries matching the
selected profile's saved identifiers, even on the first switch:

- In `cc-plugin-buddy/buddies.json`, entries keyed by the account UUID in the
  `accounts` and `hints` maps.
- In `state/lower-auto-showings-<16 hex digits>.json`, the file whose suffix
  matches the first 16 hex digits of SHA-256 of the account UUID.

Unmatched data stays in the store. Profiles with the same account UUID share
those entries. Local skills and plugins, other state files and unrelated settings stay
in place. Cancelling or choosing the active profile leaves these paths alone.

A logged-out `use` keeps this separation even when you confirm discarding
other leftovers. Explicit `new` clears the live Buddy file,
matching 16-digit state files and caches above. It preserves everything else in the private store.

`new` deletes `sonnet46PickMoveDone` from the live configuration. Like
`fable51OrgPickMoveDone`, it follows the profile on save and switch because
the migration flag may depend on the account.

Some `~/.claude.json` keys hold one entry per account or organization Claude Code
has seen on this computer, linking the accounts to each other: `knownAccounts`
(every logged-in email), `metricsStatusCacheByPrincipal`, `privacyCheckupCache`,
`privacyCheckupShown`, `passesLastSeenByOrg` and the `lowerAutoWindow*` lists.
These are never backed up: `save`, a switching `use` and `new` delete them, and
Claude Code records only the account that is logged in afterwards. Choosing the
already-active profile leaves them alone. `trainingConsentSettledAt` is backed up
with the account, but only the logged-in account's own entries are kept, in the
backup and in `~/.claude.json`.

[`docs/claude-json-keys.csv`](docs/claude-json-keys.csv) lists every known
`~/.claude.json` key: whether it follows the account (`account`), is deleted on a
switch (`dropped`) or stays shared (`shared`), what the value itself belongs to
(`bound_to`: the `account`, this `device`, `none` for preferences and habits, or
`unknown`), what `new` does to it, and what it means (`meaning_basis` says whether
that was checked against a real value or only read from the name). A key bound to
the account, or not yet known, is never shared. After a Claude Code update, run
`uv run --no-project python scripts/check_claude_json_keys.py` from this folder: it
checks the table against ccacc and lists any key in your `~/.claude.json` the table
does not cover yet. It prints key names only, never values.

MCP OAuth stays shared: new login backups hold only `claudeAiOauth`, and unrelated
credential fields are never restored from them. A backup written by an older ccacc
that still carries `mcpOAuth` writes those entries back on restore, replacing live
entries for the same server while keeping live entries the backup does not know
about. Shared device keys, shared MCP configuration, unrelated settings, local skills,
installed plugins, knowledge, shell hooks and Claude Desktop data remain in place.
Meaningful project MCP definitions/selections survive `new`, including explicit
`false`. Suffixed Keychain items, other Claude config directories and Cowork device
keys are outside the account backup. When Surge is running, `new` asks after the
timezone which policies the unnamed session should use and switches to them once
cleanup has succeeded; Enter keeps the current Surge route. These picks are not
saved, so `save` asks separately: it can record policies for the account, and
`use` applies saved choices (also when the account is already active, undoing
manual changes in Surge).
Surge is shared by every macOS user on the computer. When another macOS user is
running Claude Code or Claude.app and the switch would change a Surge policy, ccacc
shows the change and asks first, `(y/N)`; otherwise it does not ask. For `use` and
`new`, No cancels with nothing changed; for `save` and `surge`, No keeps the saved
choices but leaves Surge as it is. Without a terminal, or with `use --close-claude`,
No is assumed.
`ccacc surge <name>` re-picks an account's policies, with its saved choices
pre-selected, and applies them at once when that account is active. Picking needs
Surge running; `ccacc help` lists the command whenever Surge is installed.

## Usage across accounts

`ccacc usage [ccusage arguments]` runs the installed `ccusage` with
`CLAUDE_CONFIG_DIR` set to `~/.claude` plus every saved profile folder that holds
archived history (`~/.claude/accounts/<name>/projects`), so the current and all
saved accounts are counted. Arguments are passed through unchanged, for example
`ccacc usage daily` or `ccacc usage monthly --json`. It only reads; nothing is
moved or written. Install ccusage first if it is missing.

## Failures and recovery

New checks paths, writability, credentials, stash conflicts and live/unverifiable
runtime owners before cleanup. Symlinks or malformed metadata fail closed.
Cancellation leaves existing account data unchanged. Cleanup stages bounded paths
and snapshots config/session metadata, then restores them where possible if a
later step fails. Save/delete also stage their bounded profile metadata for rollback.

If recovery is incomplete, the error identifies either
`~/.claude/accounts/.cleanup-recovery` or a `.profile-transaction.*` directory.
These guards block further account changes and hooked launches. Inspect its
`manifest.json` and retained config/metadata copies; restore the recorded paths
without overwriting existing data before removing the guard. A failed credential
restore may require a saved profile or a fresh login. Keychain snapshots
stay in memory; cleanup does not create plaintext Keychain recovery files.

Whenever `use --close-claude` would need to ask a question (see Switching and
permissions), it refuses before closing Claude Code or changing anything: the
reason goes to stderr and the exit status is non-zero. A failure after Claude Code
was closed is handled like any other `use` failure below.

A late `use` failure can leave some target state applied. Read the error and inspect
the current account before retrying; the command does not claim a completed switch.
An earlier outgoing-backup report describes the saved backup only; it does not
mean that the target restore or switch completed.

## Releasing

The installer and the update check read GitHub Releases, so a tag alone is not
enough:

1. Bump `VERSION=` near the top of `ccacc` and commit.
2. `git tag -a vX.Y.Z -m "ccacc X.Y.Z"` and `git push origin vX.Y.Z`.
3. `gh release create vX.Y.Z --title "ccacc X.Y.Z" --notes "..."`.

Tags must be `vX.Y.Z`; the installer and update check ignore anything else.

## Development checks

Run from the repository root with temporary/cache paths under `.orca`:

```bash
mkdir -p .orca/uv-cache .orca/tmp .orca/test-home
HOME="$PWD/.orca/test-home" UV_CACHE_DIR="$PWD/.orca/uv-cache" TMPDIR="$PWD/.orca/tmp" uv run --no-project python -m unittest discover -s tests
HOME="$PWD/.orca/test-home" UV_CACHE_DIR="$PWD/.orca/uv-cache" TMPDIR="$PWD/.orca/tmp" uv run --no-project python tests/test_mcp_preservation.py
```

Tests use isolated homes, synthetic credentials/session keys, fake Claude launches
and mocked process/Keychain/Surge/network boundaries. They do not prove a live
Claude login or a production account switch.
