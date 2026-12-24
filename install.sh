#!/bin/bash
# Public bootstrap: curl https://raw.githubusercontent.com/geminiwen/ccacc/main/install.sh | bash
# macOS only. --prefix names the bin directory itself, not its parent. No sudo/package installs.

ccacc_install_main() (
    set -eu
    umask 077

    fail() { printf 'ccacc installer: %s\n' "$*" >&2; exit 1; }
    usage() {
        printf '%s\n' 'Usage: bash install.sh [--prefix /absolute/bin/directory]' \
            'Default: $HOME/.local/bin' \
            'Installs the latest GitHub Release by default.' \
            'Source overrides: CCACC_INSTALL_REPO=owner/repo CCACC_INSTALL_REF=branch-tag-or-commit' \
            '(CCACC_INSTALL_REF=main installs the development branch)'
    }

    prefix="${HOME:-}/.local/bin"
    prefix_seen=
    while [ "$#" -gt 0 ]; do
        case "$1" in
            --prefix)
                [ "$#" -ge 2 ] && [ -n "$2" ] && [ -z "$prefix_seen" ] \
                    || fail '--prefix requires one directory and may appear only once'
                prefix=$2; prefix_seen=yes; shift 2 ;;
            -h|--help) usage; exit 0 ;;
            *) usage >&2; fail 'unknown argument' ;;
        esac
    done
    # ccacc stores logins in the macOS keychain; refuse other platforms before
    # touching the filesystem or the network.
    platform=$(uname -s 2>/dev/null) || platform=
    [ "$platform" = Darwin ] || fail "ccacc supports macOS only (uname -s reported '${platform:-unknown}'); nothing was installed"
    [ -n "${HOME:-}" ] || fail 'HOME must name an absolute directory'

    # Reject ambiguous paths rather than resolving through symlinks. This matches
    # the shell hook installer and prevents writes outside the requested tree.
    valid_path() {
        case "$1" in
            /*) ;;
            *) return 1 ;;
        esac
        case "$1/" in
            *//*|*/./*|*/../*|*$'\n'*|*$'\r'*) return 1 ;;
        esac
    }
    # A single trailing slash is harmless and common for a bin directory.
    prefix=${prefix%/}
    valid_path "$prefix" || fail 'prefix must be absolute, without dot components or repeated slashes'
    valid_path "$HOME" || fail 'HOME must be absolute, without dot components or repeated slashes'

    repo=${CCACC_INSTALL_REPO:-geminiwen/ccacc}
    # No explicit ref: install the latest GitHub Release, resolved below.
    # An explicit ref (branch, tag or commit) skips the Release lookup.
    ref=${CCACC_INSTALL_REF:-}
    latest_release=
    [ -n "$ref" ] || latest_release=yes
    case "$repo" in
        */*) owner=${repo%%/*}; name=${repo#*/} ;;
        *) fail 'CCACC_INSTALL_REPO must be owner/repo' ;;
    esac
    for component in "$owner" "$name"; do
        case "$component" in
            ''|.|*[!A-Za-z0-9_.-]*|*..*) fail 'invalid CCACC_INSTALL_REPO' ;;
        esac
    done
    if [ -z "$latest_release" ]; then
        case "$ref" in
            /*|*/|*//*|*..*|./*|*/./*|*/.|.|*[!A-Za-z0-9_./-]*) fail 'invalid CCACC_INSTALL_REF' ;;
        esac
    fi

    for tool in bash curl jq mkdir mktemp chmod cp mv rm ln; do
        command -v "$tool" >/dev/null 2>&1 \
            || fail "missing prerequisite: $tool; install it and rerun this installer"
    done

    # Walk one component at a time, checking before mkdir so existing symlinks
    # (including dangling ones) and non-directory ancestors fail closed.
    ensure_directory() {
        local rest=${1#/} current= part
        while [ -n "$rest" ]; do
            part=${rest%%/*}
            if [ "$rest" = "$part" ]; then rest=; else rest=${rest#*/}; fi
            current=$current/$part
            [ ! -L "$current" ] || fail "symlink directory is not supported: $current"
            if [ -e "$current" ]; then
                [ -d "$current" ] || fail "not a directory: $current"
            else
                mkdir -m 700 -- "$current" || fail "cannot create directory: $current"
            fi
        done
    }
    check_targets() {
        local file
        for file in ccacc ccacc_shell.sh; do
            [ ! -L "$prefix/$file" ] || fail "refusing symlink target: $prefix/$file"
            if [ -e "$prefix/$file" ]; then
                [ -f "$prefix/$file" ] && [ -r "$prefix/$file" ] \
                    || fail "target is not a readable regular file: $prefix/$file"
            fi
        done
    }
    ensure_directory "$prefix"
    [ -w "$prefix" ] || fail "directory is not writable: $prefix"
    check_targets
    stage=$(mktemp -d "$prefix/.ccacc-install.XXXXXXXX") || fail 'cannot create private staging directory'
    retain_stage=
    cleanup() { [ -n "$retain_stage" ] || rm -rf -- "$stage"; }
    trap cleanup EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    chmod 700 "$stage" || fail 'cannot secure staging directory'

    # Lookups ask the GitHub API first and fall back to github.com, because the API
    # refuses anonymous requests once a shared address has used up its rate limit.
    # Both print the HTTP status (000: no answer at all); only it is read on failure.
    lookup() {
        curl --disable --fail --silent --location --proto '=https' --proto-redir '=https' \
            --connect-timeout 5 --max-time 20 --write-out '%{http_code}' --output "$1" "$2" || :
    }
    # $1 is the API status, $2 the github.com status, $3 the reason if GitHub answered.
    lookup_failure() {
        case "$1" in
            403|429) printf '%s' "GitHub's API rate limit was hit for your network address, and the github.com fallback did not work either"; return ;;
        esac
        if [ "$2" = 000 ]; then
            printf '%s' 'GitHub could not be reached; check your network connection'
        else
            printf '%s' "$3"
        fi
    }
    # Print the commit of branch or tag $2 from the git ref advertisement in $1.
    # Lines are "<4 hex length><sha> <ref>"; the first ref line also carries a flush
    # marker (0000) in front and a NUL plus the capabilities behind. A branch wins
    # over a tag of the same name, as in the commits API. For an annotated tag the
    # "^{}" line names the commit; the plain line is only the tag object.
    commit_from_refs() {
        local line='' branch='' tag='' peeled='' sha
        while IFS= read -r line; do
            case "$line" in
                *" refs/heads/$2") branch=${line%% *} ;;
                *" refs/tags/$2") tag=${line%% *} ;;
                *" refs/tags/$2^{}") peeled=${line%% *} ;;
            esac
        done < <({
            # read -d '' stops at the NUL; the rest of that line is capabilities.
            IFS= read -r -d '' line || exit 0
            printf '%s\n' "$line"
            IFS= read -r line
            while IFS= read -r line; do printf '%s\n' "$line"; done
        } <"$1")
        sha=${branch:-${peeled:-$tag}}
        [[ "$sha" =~ ^(0000)?[0-9a-f]{4}[0-9a-f]{40}$ ]] || return 1
        printf '%s\n' "${sha:${#sha}-40}"
    }
    if [ -n "$latest_release" ]; then
        api_status=$(lookup "$stage/release.json" "https://api.github.com/repos/$repo/releases/latest")
        # Only a single object whose tag_name is vX.Y.Z is accepted; the tag
        # then goes through the same commit lookup as any other ref.
        ref=$(jq --slurp --exit-status --raw-output '
            if length == 1 and (.[0] | type == "object") then
                .[0].tag_name | select(type == "string")
                | select(test("^v[0-9]+\\.[0-9]+\\.[0-9]+\\z"))
            else empty end
        ' "$stage/release.json" 2>/dev/null) || ref=
        if ! [[ "$ref" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
            # No --location: the redirect target is the answer and is never requested.
            # Without any release it is .../releases, which the prefix check rejects.
            response=$(curl --disable --fail --silent --proto '=https' --connect-timeout 5 --max-time 20 \
                --output /dev/null --write-out '%{http_code} %{redirect_url}' \
                "https://github.com/$repo/releases/latest") || :
            web_status=${response%% *} redirect=${response#* }
            ref=${redirect#"https://github.com/$repo/releases/tag/"}
            [ "$ref" != "$redirect" ] && [[ "$ref" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] \
                || fail "latest release lookup failed: $(lookup_failure "$api_status" "$web_status" \
                    'GitHub did not return a usable vX.Y.Z release'); existing installation was not changed; rerun the installer later, or set CCACC_INSTALL_REF=main to install the development branch"
        fi
        printf 'Installing the latest ccacc release, %s\n' "$ref"
    fi
    # Resolve mutable names once so a branch update cannot mix file revisions.
    # Full commit IDs already identify immutable content and need no API call.
    commit=$ref
    if ! [[ "$commit" =~ ^[0-9a-fA-F]{40}$ ]]; then
        encoded_ref=$(jq --null-input --raw-output --arg ref "$ref" '$ref | @uri') \
            || fail 'cannot encode CCACC_INSTALL_REF; existing installation was not changed'
        api_status=$(lookup "$stage/commit.json" "https://api.github.com/repos/$repo/commits/$encoded_ref")
        # Slurp rejects multiple JSON responses. Validate before command
        # substitution so a SHA containing a trailing newline cannot pass.
        commit=$(jq --slurp --exit-status --raw-output '
            if length == 1 and (.[0] | type == "object") then
                .[0].sha | select(type == "string")
                | select(length == 40 and test("^[0-9a-fA-F]+$"))
            else empty end
        ' "$stage/commit.json" 2>/dev/null) || commit=
        if [ -z "$commit" ]; then
            web_status=$(lookup "$stage/refs" "https://github.com/$repo/info/refs?service=git-upload-pack")
            commit=$(commit_from_refs "$stage/refs" "$ref" 2>/dev/null) \
                || fail "commit lookup failed: $(lookup_failure "$api_status" "$web_status" \
                    "GitHub did not return a commit for $ref"); existing installation was not changed; rerun the installer later"
        fi
    fi
    base=https://raw.githubusercontent.com/$repo/$commit
    for file in ccacc ccacc_shell.sh; do
        # Both the original URL and every redirect must stay on HTTPS.
        curl --disable --fail --silent --show-error --location --proto '=https' \
            --proto-redir '=https' --output "$stage/$file" "$base/$file" \
            || fail "download failed for $file; existing installation was not changed; rerun the installer"
        [ -f "$stage/$file" ] && [ ! -L "$stage/$file" ] \
            && [ -r "$stage/$file" ] && [ -s "$stage/$file" ] \
            || fail "empty or unreadable download: $file; existing installation was not changed"
        bash -n "$stage/$file" \
            || fail "invalid Bash download: $file; existing installation was not changed"
    done
    chmod 700 "$stage/ccacc" && chmod 600 "$stage/ccacc_shell.sh" \
        || fail 'cannot set downloaded file permissions; existing installation was not changed'

    # Snapshot the old pair before either rename. Replacing via rename also
    # avoids modifying any other name hard-linked to an old executable.
    check_targets
    for file in ccacc ccacc_shell.sh; do
        if [ -e "$prefix/$file" ]; then
            cp -p -- "$prefix/$file" "$stage/old-$file" \
                || fail 'cannot back up existing installation; existing installation was not changed'
        fi
    done
    rollback() {
        local file failed=
        for file in ccacc ccacc_shell.sh; do
            if [ -f "$stage/old-$file" ]; then
                mv -f -- "$stage/old-$file" "$prefix/$file" || failed=yes
            else
                rm -f -- "$prefix/$file" || failed=yes
            fi
        done
        if [ -n "$failed" ]; then
            retain_stage=yes
            printf 'ccacc installer: rollback failed; the installed pair may be incomplete; backups retained in %s; rerun the installer\n' \
                "$stage" >&2
        fi
    }
    if ! mv -f -- "$stage/ccacc_shell.sh" "$prefix/ccacc_shell.sh" \
        || ! mv -f -- "$stage/ccacc" "$prefix/ccacc"; then
        rollback
        fail 'deployment failed; rerun the installer after fixing the directory permissions'
    fi

    printf 'Installed ccacc and ccacc_shell.sh in %s\n' "$prefix"
    # Never run from staging: the hook records this permanent absolute path.
    # Redirecting stdin also makes curl | bash safe from setup prompts/reads.
    # Ask once about alwaysYOLO, only when ~/.ccacc/settings.json does not exist.
    # curl | bash feeds this script on stdin, so the question uses /dev/tty; with
    # no terminal nothing is written. Failures here never undo the installation.
    settings_file=$HOME/.ccacc/settings.json
    configure_settings() {
        local answer value tmp
        if [ -e "$settings_file" ] || [ -L "$settings_file" ]; then
            printf 'Keeping existing settings in %s\n' "$settings_file"
            return 0
        fi
        if ! ( : </dev/tty >/dev/tty ) 2>/dev/null; then
            printf 'No terminal to ask about YOLO; to always enable it when switching accounts, create %s with {"alwaysYOLO": true}\n' \
                "$settings_file"
            return 0
        fi
        printf '%s' 'Always turn on YOLO (skip Claude permission prompts) when switching accounts? (y/N) ' >/dev/tty
        IFS= read -r answer </dev/tty || answer=
        case "$answer" in
            [yY]|[yY][eE][sS]) value=true ;;
            *) value=false ;;
        esac
        if ! ( ensure_directory "${settings_file%/*}" ); then
            printf 'ccacc installer: settings were not saved; create %s with {"alwaysYOLO": %s} to keep this choice\n' \
                "$settings_file" "$value" >&2
            return 0
        fi
        # Publish with a hard link so a file created meanwhile is never overwritten.
        if tmp=$(mktemp "${settings_file%/*}/.settings.XXXXXXXX") \
            && printf '{\n  "alwaysYOLO": %s\n}\n' "$value" >"$tmp" \
            && chmod 600 "$tmp" && ln -- "$tmp" "$settings_file" 2>/dev/null; then
            rm -f -- "$tmp"
            printf 'Saved alwaysYOLO=%s in %s; edit that file to change it later\n' "$value" "$settings_file"
        else
            [ -z "${tmp:-}" ] || rm -f -- "$tmp"
            printf 'ccacc installer: settings were not saved; create %s with {"alwaysYOLO": %s} to keep this choice\n' \
                "$settings_file" "$value" >&2
        fi
    }
    if ! bash "$prefix/ccacc" configure-shell </dev/null; then
        printf 'ccacc installer: files are installed, but shell setup failed. Fix the error and run:\n  bash %q configure-shell\n' \
            "$prefix/ccacc" >&2
        printf '%s\n' 'Or rerun this installer to reinstall both files and retry setup.' >&2
        exit 1
    fi
    configure_settings
    printf 'Setup complete. To update this shell, run:\n  source %q\nOr open a new terminal.\n' "$HOME/.ccacc-shell/hook.sh"
    case "$prefix" in
        *:*)
            # Colons separate PATH entries; this directory cannot be one entry.
            printf 'To run ccacc by its absolute path:\n  bash %q\n' "$prefix/ccacc" ;;
        *)
            case ":${PATH:-}:" in
                *:"$prefix":*) ;;
                *) printf 'To add ccacc to this shell PATH, run:\n  export PATH=%q:"$PATH"\n' "$prefix" ;;
            esac ;;
    esac
)

ccacc_install_main "$@"
