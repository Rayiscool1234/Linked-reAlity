#!/usr/bin/env bash
# Updates the VM from GitHub: pulls, copies the new files where the services run them,
# and restarts only the services whose files changed.
#
#   bash ~/linked-reality/Deploy/update.sh             pull, copy, restart what changed
#   bash ~/linked-reality/Deploy/update.sh --yes       don't ask before restarting the world
#   bash ~/linked-reality/Deploy/update.sh --no-pull   copy what's here already, no git pull
#
# Run it from the VM's git copy of the game (it finds the game folder from where it is).
# It asks for sudo when it needs it.
#
# What it does, in order:
#   1. git pull (fast-forward only: it stops if the VM's copy has changes of its own)
#   2. checks every .py file for typos, so a half-finished push is never copied
#   3. copies master.py, relay.py, netproto.py, ed25519.py and library.py to
#      /opt/linked-reality, and restarts the master and relay if they changed
#   4. if the world server is set up (/opt/linked-reality/game exists), copies the game
#      there and restarts it, asking first because that disconnects everyone on it
#   5. shows the log of any service that didn't come back up
#
# It never touches services.json, the world's data folder (staff, rules, bans, progress)
# or the .service files in /etc/systemd/system, so your settings and owner ID stay put.

main() {
    set -euo pipefail

    local opt="${LR_OPT:-/opt/linked-reality}"
    local user="linkedreality"
    local repo
    repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

    local pull=1 yes=0 arg
    for arg in "$@"; do
        case "$arg" in
            --no-pull) pull=0 ;;
            --yes|-y) yes=1 ;;
            -h|--help) sed -n '2,22p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; return 0 ;;
            *) die "I don't know \"$arg\". Try --help." ;;
        esac
    done

    [ -f "$repo/master.py" ] && [ -f "$repo/server.py" ] \
        || die "$repo doesn't look like the game folder (no master.py or server.py)."
    [ -d "$opt" ] || die "There's no $opt yet. Set it up first (Deploy/SETUP.md)."
    id "$user" >/dev/null 2>&1 || die "There's no \"$user\" user yet. Set it up first (Deploy/SETUP.md)."
    command -v python3 >/dev/null || die "python3 isn't installed (sudo apt install python3)."

    # --- 1. Pull ---
    local is_git=0 before="" after="" base=""
    git -C "$repo" rev-parse --git-dir >/dev/null 2>&1 && is_git=1
    if [ "$is_git" = 1 ]; then
        # Where the last full update left off, so Deploy/ changes since then are listed
        # even if a run in between stopped early
        base="$(git -C "$repo" rev-parse -q --verify "$DEPLOYED" || true)"
    elif [ "$pull" = 1 ]; then
        die "$repo isn't a git copy, so it can't pull. Copy the files there yourself and use --no-pull."
    fi
    if [ "$pull" = 1 ]; then
        before="$(git -C "$repo" rev-parse HEAD)"
        echo "Pulling from GitHub..."
        git -C "$repo" pull --ff-only \
            || die "git pull didn't work (see above), so nothing was copied. \`git -C $repo status\` shows what's in the way."
        after="$(git -C "$repo" rev-parse HEAD)"
        if [ "$before" = "$after" ]; then
            echo "Nothing new on GitHub. Checking the copies anyway."
        fi
    fi

    local version old_version=""
    version="$(version_of "$repo/versions.py")"
    [ -f "$opt/game/versions.py" ] && old_version="$(version_of "$opt/game/versions.py")"
    if [ -n "$old_version" ] && [ "$old_version" != "$version" ]; then
        echo "Version: $old_version -> $version"
    else
        echo "Version: ${version:-?}"
    fi

    # --- 2. Check the code ---
    echo "Checking the code..."
    local problem
    if ! problem="$(cd "$repo" && python3 -I -c '
import ast, glob, sys
for name in sorted(glob.glob("*.py")):
    try:
        with open(name, "rb") as f:
            ast.parse(f.read(), name)
    except SyntaxError as err:
        print(f"{name}, line {err.lineno}: {err.msg}")
        sys.exit(1)
' 2>&1)"; then
        die "There's a mistake in the code, so nothing was copied: $problem"
    fi

    # --- 3. The master and relay ---
    local server_files=(master.py relay.py netproto.py ed25519.py library.py)
    local master_needs=(master.py relay.py netproto.py ed25519.py library.py)
    local relay_needs=(relay.py netproto.py)
    local changed=() f
    for f in "${server_files[@]}"; do
        [ -f "$repo/$f" ] || die "$f is missing from $repo, so nothing was copied."
        if ! as_root cmp -s "$repo/$f" "$opt/$f"; then
            changed+=("$f")
        fi
    done

    local restart=() failed=()
    if [ "${#changed[@]}" -gt 0 ]; then
        echo "Copying ${changed[*]} to $opt"
        for f in "${changed[@]}"; do
            as_root cp "$repo/$f" "$opt/$f"
            as_root chown "$user:" "$opt/$f"
        done
        if any_in changed "${master_needs[@]}"; then add_if_running restart linked-reality-master; fi
        if any_in changed "${relay_needs[@]}"; then add_if_running restart linked-reality-relay; fi
    else
        echo "The master and relay files haven't changed."
    fi
    restart_all "${restart[@]+"${restart[@]}"}"

    # --- 4. The world server ---
    local world_note=""
    if [ -d "$opt/game" ]; then
        local excludes=(--exclude .git --exclude .github --exclude .idea --exclude .venv
                        --exclude UserData --exclude __pycache__)
        command -v rsync >/dev/null || die "rsync isn't installed (sudo apt install rsync)."
        local itemized game_changes
        itemized="$(as_root rsync -rlpt --dry-run --itemize-changes "${excludes[@]}" "$repo/" "$opt/game/")" \
            || die "rsync couldn't compare the game files (see above), so the game wasn't copied."
        game_changes="$(printf '%s\n' "$itemized" | grep -c '^>f' || true)"
        if [ "$game_changes" = 0 ]; then
            echo "The world server's game files haven't changed."
        else
            local go=1
            if running linked-reality-world && [ "$yes" = 0 ]; then
                echo "$game_changes game file(s) changed for the world server."
                if [ -t 0 ]; then
                    local answer=""
                    read -r -p "Restart the world server now? Everyone on it is disconnected. [y/N] " answer || answer=""
                    case "$answer" in [yY]*) ;; *) go=0 ;; esac
                else
                    go=0
                fi
            fi
            if [ "$go" = 1 ]; then
                echo "Copying the game to $opt/game"
                as_root rsync -rlpt "${excludes[@]}" "$repo/" "$opt/game/"
                as_root chown -R "$user:" "$opt/game"
                local world=()
                add_if_running world linked-reality-world
                restart_all "${world[@]+"${world[@]}"}"
            else
                world_note="The world server wasn't touched. Run this again when it's quiet, or with --yes."
                echo "$world_note"
            fi
        fi
    else
        echo "No world server here ($opt/game doesn't exist), so the game wasn't copied."
    fi

    # --- What's left to do by hand ---
    local head=""
    if [ "$is_git" = 1 ]; then
        head="$(git -C "$repo" rev-parse HEAD)"
        base="${base:-$before}"
    fi
    if [ -n "$base" ] && [ "$base" != "$head" ]; then
        local deploy
        deploy="$(git -C "$repo" diff --name-only "$base" "$head" -- Deploy/ | grep -v '^Deploy/update\.sh$' || true)"
        if [ -n "$deploy" ]; then
            echo
            echo "These changed in Deploy/. This script doesn't copy them, so check Deploy/SETUP.md"
            echo "for anything to do by hand (services.json and the .service files are yours to edit):"
            echo "$deploy" | sed 's/^/  /'
        fi
    fi

    if [ "$is_git" = 1 ] && [ "${#failed[@]}" = 0 ] && [ -z "$world_note" ]; then
        git -C "$repo" update-ref "$DEPLOYED" "$head" || true
    fi

    echo
    if [ "${#failed[@]}" -gt 0 ]; then
        echo "Done, but ${failed[*]} didn't start. Its log is above."
        return 1
    fi
    echo "Done."
    [ -z "$world_note" ] || echo "($world_note)"
}

DEPLOYED=refs/linked-reality/deployed   # the commit the last full update copied

die() {
    echo "update.sh: $*" >&2
    exit 1
}

as_root() {
    if [ "$(id -u)" -eq 0 ]; then "$@"; else sudo "$@"; fi
}

version_of() {
    [ -f "$1" ] || return 0
    tr -d '\r' < "$1" | sed -n 's/^VERSION = "\(.*\)"$/\1/p' | head -n 1
}

# any_in ARRAY_NAME item...: true if any item is in the array
any_in() {
    local -n list="$1"
    shift
    local a b
    for a in "$@"; do
        for b in "${list[@]}"; do
            [ "$a" = "$b" ] && return 0
        done
    done
    return 1
}

installed() {
    [ -n "$(systemctl list-unit-files "$1.service" --no-legend 2>/dev/null)" ]
}

running() {
    systemctl is-active --quiet "$1" 2>/dev/null
}

# add_if_running ARRAY_NAME service: adds the service if it's running or meant to be
# (enabled, even if it crashed). One you stopped and disabled stays stopped.
add_if_running() {
    local -n into="$1"
    if installed "$2"; then
        if running "$2" || systemctl is-enabled --quiet "$2" 2>/dev/null; then
            into+=("$2")
        else
            echo "$2 is stopped, so it's left stopped. It runs the new files when you start it."
        fi
    fi
}

# restart_all service...: restarts them and checks they came back (failed is main's array)
restart_all() {
    [ "$#" -gt 0 ] || return 0
    echo "Restarting $*"
    as_root systemctl restart "$@" || true
    sleep 3
    local s
    for s in "$@"; do
        if running "$s"; then
            echo "  $s: running"
        else
            echo "  $s: NOT running. Its last lines:"
            as_root journalctl -u "$s" -n 15 --no-pager || true
            failed+=("$s")
        fi
    done
}

# Everything is read before anything runs, so a git pull that changes this file
# can't confuse the copy that's running.
main "$@"
exit
