#!/usr/bin/env bash
# Gets M.O.E.'S Tav250 and starts its setup. Paste this in a terminal:
#   curl -fsSL https://clifwallet.github.io/tav250/get.sh | bash
# 1. downloads Tav250 (under 1 MB)   2. checks that it arrived unchanged   3. unpacks it into ~/tav250   4. starts the setup
# It doesn't use admin rights. The setup shows every change first and asks. Run it again any time, also to update.
set -euo pipefail
main() {
  local site=${TAV250_SITE:-https://clifwallet.github.io/tav250} sha=b2cc41401318c688cbe4af507ef2e98fe3e87b02b652957c5a42cfc8d356eb2d dir=$HOME/tav250 c
  stop() { printf '\n%s\n' "$*" >&2; exit 1; }
  [ "$(id -u)" != 0 ] || stop "Please run this as your normal user, without sudo."
  [ "$(uname -sm)" = "Linux x86_64" ] || stop "Tav250 needs Linux on a normal PC (x86_64). This is $(uname -sm)."
  for c in curl tar gzip sha256sum python3; do command -v "$c" >/dev/null || stop "This needs '$c', which isn't installed."; done
  [ ! -e "$dir/.git" ] || stop "$dir is a git copy, so I leave it alone. Update it with git."
  [ ! -L "$dir" ] || stop "$dir is a link to another place, so I leave it alone."
  if [ -z "${TAV250_UPDATE:-}" ] && pgrep -u "$(id -u)" -f "$dir/(agent|gui)/" >/dev/null 2>&1; then stop "Tav is open. Close him first, then paste the line again."; fi
  tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
  echo "Getting Tav250..."
  curl -fsSL --retry 3 -o "$tmp/tav250.tar.gz" "$site/tav250-alpha.tar.gz" || stop "The download didn't work. Check your internet and paste the line again."
  echo "$sha  $tmp/tav250.tar.gz" | sha256sum -c --quiet >/dev/null 2>&1 ||
    stop "The download isn't the file I expected, so I didn't open it. If a new version just came out, try again in 10 minutes."
  tar xzf "$tmp/tav250.tar.gz" -C "$tmp"
  mkdir -p "$dir"; cp -a --remove-destination "$tmp/tav250/." "$dir/"  # new files, so a running copy keeps its old ones until it closes
  echo "Tav250 $(cat "$dir/VERSION") is in $dir"
  rm -rf "$tmp"; trap - EXIT
  if [ -n "${TAV250_UPDATE:-}" ]; then  # from the Help box: no questions, only what this PC already has
    local get="" m=$HOME/models
    [ -f "$m/qwen4-preonstar/bcq.json" ] && get="preon"
    [ -f "$m/Qwen3.6-35B-A3B-UD-IQ1_M.gguf" ] && get="$get backup"
    compgen -G "$m/qwen4-heretic-v3/*-00002-of-00002.gguf" >/dev/null && get="$get moonshine"
    [ -f "$HOME/.local/share/tav250/library/library.db" ] && get="$get library"
    TAV250_GET=${get:-none} "$dir/install.sh" </dev/null; return
  fi
  # The setup asks questions, so it needs the keyboard: this script itself comes in through the pipe.
  if { : </dev/tty; } 2>/dev/null; then "$dir/setup/wizard.py" "$@" </dev/tty
  else echo "Now run: $dir/setup/wizard.py"; fi
}
main "$@"  # the last line, so a download that was cut off does nothing
