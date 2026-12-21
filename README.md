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
ccacc new                                   # Back up/confirm, choose optional TZ, log out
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
ccacc export work --with-history -o work.acc # Copy profiles to one archive (plaintext logins!)
ccacc import work.acc                       # Add an archive's profiles here; does not switch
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
Europe/London, America/New_York, America/Los_Angeles, or a custom IANA timezone. Blank or EOF means default: `TZ` is genuinely unset in the Claude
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

On every hooked `claude` launch, the hook reads the current zone and forces
`BROWSER=false`. Only the child environment changes; the caller's `TZ` and
`BROWSER` stay unchanged. The hook calls the native `claude` executable on PATH,
bypassing aliases/functions and copying no old wrappers or fixed flags. It
forwards caller arguments and exit status, without prompting or reading stdin.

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
```

On a terminal, use asks `YOLO? (y/N)` unless `--yolo` or `--no-yolo` is explicit
(or `alwaysYOLO` is set, see below). No/blank/EOF chooses normal permissions;
Ctrl-C cancels before account changes. Noninteractive use defaults to normal
permissions. The old `--yes` option has been removed and is rejected as an unknown
option. YOLO adds `--dangerously-skip-permissions` to hooked Claude
launches while that profile is active; caller-supplied flags are still forwarded.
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

YOLO means hooked Claude launches skip permission prompts, so enable this only if
you accept that for every account you switch to. `use` reads the file before any
picker, backup migration, process stop or account change. If the file exists but
cannot be read, is not valid JSON, is not an object, or `alwaysYOLO` is not a
boolean, `use` fails with an error naming the file and changes nothing.

## Weekly reset

`save`, `new` and `use` read the live login's weekly limit reset time once, first
thing (for `use`, the outgoing account's), from the same endpoint Claude Code's
`/usage` reads, and record it as `~/.claude/accounts/<name>.weekly`. `list`, the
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
| `use <name>` | Updates the outgoing login/config backup, moves its account directories into `~/.claude/accounts/<outgoing>/`, and restores the target's saved login/config and directory stash. Saved timezone and Surge choices stay unchanged. |
| `export` | Reads saved profiles into an `.acc` archive. Only the active profile's own backup is refreshed first (like `use` does for the outgoing account); nothing is moved. |
| `import` | Writes only the imported profiles' files under `~/.claude/accounts`; never the Keychain, `~/.claude.json`, `.active` or live paths. |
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

When switching to a different saved profile (including from a logged-out session)
or running `new`, ccacc also [turns off skill sync](https://code.claude.com/docs/en/skills#turn-off-skill-sync)
and plugin sync by setting the top-level `syncClaudeAiSkills` and
`syncClaudeAiPlugins` to `false` in `~/.claude/settings.json`.
It preserves other settings, creates the file if missing and skips writing if
both flags are already false. A symlink or invalid JSON object blocks the operation.
Selecting the active profile again leaves this setting unchanged.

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
keys are outside the account backup. New keeps the current Surge route; when
Surge is available, save can record policies and use applies saved choices
(also when the account is already active, undoing manual changes in Surge).
`ccacc surge <name>` re-picks an account's policies, with its saved choices
pre-selected, and applies them at once when that account is active. Picking needs
Surge running; `ccacc help` lists the command whenever Surge is installed.

## Export and import

`ccacc export` copies saved profiles into one `.acc` file, for example to move them
to another Mac; `ccacc import` adds them there.

```bash
ccacc export                                # Tick profiles in a picker (Space, a = all, Return)
ccacc export work personal                  # Named profiles, without history
ccacc export work --with-history -o ~/work.acc
ccacc import ~/work.acc                     # Asks rename / skip / overwrite on a name clash
ccacc import ~/work.acc --rename work=office # Non-interactive: import 'work' as 'office'
```

The archive is **not encrypted**: it holds each profile's plaintext Claude login
tokens. It is written with mode 600, never over an existing file
(default name `./ccacc-YYYYMMDD-HHMMSS.acc`); keep it private and delete it once
imported. Each profile carries its login, account-bound config, timezone, weekly
reset and Surge choices. History (the archive paths listed above) is left out
unless you pass `--with-history`; symlinks in it are skipped. When the active
profile is exported, its backup is first refreshed from the Keychain and
`~/.claude.json`, exactly as `use` does when switching away, and its history is
copied from the live `~/.claude` paths. Claude Code may keep running: nothing is
moved and `~/.claude.json` is not changed.

On a terminal, after the archive is written, export asks `Remove <names> from this
Mac? (y/N)`. Only `y` deletes the exported profiles, like `ccacc rm` without its own
prompt; anything else keeps them. Without `--with-history` it first warns that their
history is not in the archive. Removing the active profile only stops saving it:
its current login and history stay in place. Without a terminal export never asks.

Import never switches accounts. It leaves the Keychain, `~/.claude.json`, the
active profile, the YOLO choice and live `~/.claude` paths alone; imported
history goes into the profile's stash, and `ccacc use <name>` switches to it.
When a name already exists here, a terminal asks per profile whether to rename,
skip or overwrite it; overwriting the active profile is refused. Without a
terminal, every clash needs a matching `--rename old=new`, or the import stops
before writing anything. Overwriting replaces the login, config and weekly reset
together; the timezone, Surge choices and history are replaced only when the
archive carries them, so a profile's existing history survives an archive
without one. Each profile lands as a whole: what it replaces is kept aside until
the new files are in place and put back if anything fails.

The archive is treated as untrusted: entries that are links, devices, absolute
paths or `..` paths, unknown items, invalid names, logins, timezones or a
manifest from a newer format are refused before anything is written. Only the
account-bound `~/.claude.json` keys of a profile are imported. Those still
include per-project settings (such as allowed tools and project MCP servers), so
only import archives you made yourself.

Using the same login on two computers may make one side's token stop working
after the other refreshes it; log in again there if that happens.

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
