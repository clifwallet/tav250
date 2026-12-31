#!/usr/bin/env bash
# Install M.O.E.'S Tav250 for this user. Never uses sudo and changes nothing outside your home folder.
#   - llama.cpp with Vulkan: uses yours if it sees the GPU, otherwise downloads llama.cpp's official Vulkan build
#     (checksum-checked) into ~/.local/share/tav250/llama.cpp. That's the Bazzite route: no rpm-ostree layering.
#   - the tav250 command in ~/.local/bin, and two app-menu entries (cartoon window, terminal)
#   - PreonStar (a faster engine made for the BC-250) with its 24 GB model, the 10 GB backup model for llama.cpp, and
#     the offline Linux library, each only if you say yes
#   - two more models, each only if you say yes: a small one for mini mode (with its own menu entry), and the dynamic
#     Qwen4, a big one to swap to by hand
#   - Moonshine, a second 24 GB model that refuses far less, only if you say yes
#   - "BC-250 Profile": two buttons, Game and AI, for the GPU's clock range (needs cyan-skillfish-governor-smu)
# Then it runs the offline tests. Run it again any time; it skips what's already done.
# Usage: ./install.sh          Undo: ./install.sh --uninstall (keeps the model in ~/models)
#        ./install.sh --download-llama   use the pinned official build even if you have a llama-server
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
REPO=$PWD
# Pinned: the same commit as CachyOS's package. Moonshine needs b12971 or newer. Both llama.cpp models were run on this
# official build on the BC-250 (docs/results.md). Re-run them before bumping; change both lines.
LLAMA_TAG=b13368
LLAMA_SHA=cf3808175fe69d93f2b5283a9585638603cb61a7b4e6bb7e03fc2f8994ebddd5
LLAMA_MIN=12971
LD=$HOME/.local/share/tav250/llama.cpp
BIN=$HOME/.local/bin
APPS=$HOME/.local/share/applications
MODEL_REPO=unsloth/Qwen3.6-35B-A3B-GGUF
MODEL=Qwen3.6-35B-A3B-UD-IQ1_M.gguf

say() { printf '\n== %s\n' "$*"; }
ask() {  # question, name: the setup wizard asks in the user's language and passes the answers in TAV250_GET
  [ -n "${TAV250_GET:-}" ] && { [[ " $TAV250_GET " == *" $2 "* ]]; return; }
  local a; read -rp "$1 [y/N] " a; [[ $a == [yY]* ]]
}

if [ "${1:-}" = --uninstall ]; then
  rm -f "$BIN/tav250" "$BIN/bc250-profile" "$APPS/bc250-profile.desktop" "$APPS/bc250-agent.desktop" "$APPS/tav250-terminal.desktop" "$APPS/tav250-mini.desktop" "$HOME/.config/tav250/model" "$HOME/.config/tav250/server-key"
  rm -rf "$HOME/.local/share/tav250"
  echo "Removed the tav250 command, the menu entries, the downloaded engines and the library. The models in ~/models are kept."
  exit 0
fi

DL=0; [ "${1:-}" = --download-llama ] && DL=1

OS_ID=$(. /etc/os-release 2>/dev/null; echo "${ID:-unknown}" )
OS_LIKE=$( . /etc/os-release 2>/dev/null; echo "${ID_LIKE:-}" )
echo "System: $OS_ID${OS_LIKE:+ (like $OS_LIKE)}"

say "Basic tools"
missing=()
for c in python3 curl sha256sum tar; do command -v "$c" >/dev/null || missing+=("$c"); done
if [ ${#missing[@]} -gt 0 ]; then
  echo "Missing: ${missing[*]}. Install them with your system's package manager, then run this again."
  exit 1
fi
echo "python3, curl, sha256sum, tar: ok"

say "llama.cpp (Vulkan)"
has_gpu() { "$1" --list-devices 2>/dev/null | grep -q 'Vulkan'; }
build_of() { "$1" --version 2>&1 | grep -oE 'build [0-9]+|version: [0-9]{4,}' | grep -oE '[0-9]+' | head -1 || true; }
new_enough() { local b; b=$(build_of "$1"); [ "${b:-0}" -ge "$LLAMA_MIN" ]; }
LS=""
OLD=$(readlink "$LD/current" 2>/dev/null || true); [ "$OLD" = "llama-$LLAMA_TAG" ] && OLD=""   # an older copy is replaced
if [ -z "$OLD" ] && [ -x "$LD/current/llama-server" ] && has_gpu "$LD/current/llama-server"; then
  LS=$LD/current/llama-server; echo "Using the copy downloaded earlier: $LS"
elif [ -z "$OLD" ] && [ "$DL" = 0 ] && command -v llama-server >/dev/null && has_gpu "$(command -v llama-server)" && new_enough "$(command -v llama-server)"; then
  LS=$(command -v llama-server); echo "Using your llama-server: $LS"
else
  [ "$DL" = 0 ] && [ -n "$(command -v llama-server || true)" ] && [ -z "$OLD" ] && echo "Your llama-server is too old or doesn't list a Vulkan GPU, so Tav gets his own copy."
  echo "Downloading llama.cpp $LLAMA_TAG (official Vulkan build, about 29 MB) to $LD"
  mkdir -p "$LD"; T=$(mktemp -d)
  trap 'rm -rf "$T"' EXIT
  curl -fL --progress-bar --retry 3 -o "$T/l.tgz" \
    "https://github.com/ggml-org/llama.cpp/releases/download/$LLAMA_TAG/llama-$LLAMA_TAG-bin-ubuntu-vulkan-x64.tar.gz"
  echo "$LLAMA_SHA  $T/l.tgz" | sha256sum -c --quiet || { echo "BAD checksum, nothing installed."; exit 1; }
  rm -rf "$LD/llama-$LLAMA_TAG"; tar xzf "$T/l.tgz" -C "$LD"
  ln -sfn "llama-$LLAMA_TAG" "$LD/current"
  LS=$LD/current/llama-server
  if ldd "$LS" | grep -q 'not found'; then
    echo "llama-server is missing system libraries:"; ldd "$LS" | grep 'not found'; exit 1
  fi
  has_gpu "$LS" || { echo "llama-server runs but sees no Vulkan GPU. Check that Mesa's RADV driver is installed."; exit 1; }
  [[ "$OLD" == llama-b* ]] && rm -rf "${LD:?}/$OLD"
fi
"$LS" --list-devices 2>/dev/null | grep Vulkan

say "Optional tools"
opt() {  # name, why, Bazzite/Fedora hint, Arch hint
  if command -v "$1" >/dev/null; then echo "$1: ok"
  else
    case "$OS_ID $OS_LIKE" in
      *bazzite*|*fedora*) echo "$1: missing ($2). Get it with: $3" ;;
      *arch*|*cachyos*)   echo "$1: missing ($2). Get it with: $4" ;;
      *)                  echo "$1: missing ($2)." ;;
    esac
  fi
}
opt rg "fast search tool; the agent falls back to grep" "brew install ripgrep" "sudo pacman -S ripgrep"
opt bwrap "sandbox for the model's Python; without it Python is not offered" "nothing simple: Flatpak needs it, so it should be there" "sudo pacman -S bubblewrap"
if command -v firefox >/dev/null || { command -v flatpak >/dev/null && flatpak info org.mozilla.firefox >/dev/null 2>&1; }; then
  echo "firefox: ok"
else
  opt firefox "only for the cartoon window" "flatpak install flathub org.mozilla.firefox" "sudo pacman -S firefox"
fi

say "tav250 command and menu entries"
mkdir -p "$BIN" "$APPS"
ln -sfn "$REPO/agent/bc250-agent" "$BIN/tav250"
echo "$BIN/tav250 -> $REPO/agent/bc250-agent"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: $BIN is not on your PATH. Use the menu entries, or add it to PATH.";; esac
entry() {  # file, name, comment, args, terminal; an entry you already have (maybe edited) is left alone
  if [ -f "$APPS/$1" ]; then echo "Keeping your menu entry $APPS/$1"; return; fi
  printf '[Desktop Entry]\nType=Application\nName=%s\nComment=%s\nExec=%s\nIcon=%s\nTerminal=%s\nCategories=Utility;Development;\n' \
    "$2" "$3" "$BIN/tav250$4" "$REPO/agent/icon.svg" "$5" >"$APPS/$1"
  echo "Added menu entry $APPS/$1"
}
entry bc250-agent.desktop "M.O.E.'S Tav250" "Local AI agent on the BC-250 (cartoon window)" " --gui" false
entry tav250-terminal.desktop "M.O.E.'S Tav250 (terminal)" "Local AI agent on the BC-250" "" true
ln -sfn "$REPO/profiles/bc250-profile" "$BIN/bc250-profile"
if "$BIN/bc250-profile" status >/dev/null 2>&1; then
  if [ ! -f "$APPS/bc250-profile.desktop" ]; then
    printf '[Desktop Entry]\nType=Application\nName=BC-250 Profile\nComment=Swap the GPU between Game and AI settings\nExec=%s\nIcon=%s\nCategories=System;Settings;\n' \
      "$BIN/bc250-profile" "$REPO/profiles/icon.svg" >"$APPS/bc250-profile.desktop"
    echo "Added menu entry $APPS/bc250-profile.desktop"
  fi
else
  [ -n "${TAV250_GET:-}" ] || echo "BC-250 Profile (Game/AI clocks) left out of the menu: it needs cyan-skillfish-governor-smu running with [dbus] enabled = true."
fi

say "PreonStar and Qwen4 (recommended: faster and scored higher here; 24 GB download)"
if [ -x "$HOME/.local/share/tav250/preonstar/p36-server" ] && [ -f "$HOME/models/qwen4-preonstar/bcq.json" ]; then
  echo "Have both already."
  agent/get-preonstar eyes || echo "He works without them. Later: $REPO/agent/get-preonstar eyes"
elif [[ " ${TAV250_GET:-} " == *" other "* ]]; then
  echo "Left out: this one is made for the BC-250."
elif ask "Download them now, checksum-checked?" preon; then
  agent/get-preonstar all || echo "That didn't finish. Later: $REPO/agent/get-preonstar all   (it resumes)"
else
  echo "Skipped. Later: $REPO/agent/get-preonstar all"
fi

say "Backup model for llama.cpp (used if PreonStar isn't installed or won't start)"
if [ -f "$HOME/models/$MODEL" ]; then
  echo "Have ~/models/$MODEL"
elif ask "Download $MODEL (10 GB, checksum-checked) to ~/models now?" backup; then
  bench/fetch.sh "$MODEL_REPO" "$MODEL"
else
  echo "Skipped. Later: $REPO/bench/fetch.sh $MODEL_REPO $MODEL"
fi

extra() {  # name, file it needs
  if [ -f "$HOME/models/$2" ]; then
    agent/get-model "$1" || echo "That didn't finish. Later: $REPO/agent/get-model $1   (it resumes)"
  elif [[ " ${TAV250_GET:-} " == *" other "* ]]; then
    echo "Left out: only tested on the BC-250."
  elif ask "Download it now, checksum-checked?" "$1"; then
    agent/get-model "$1" || echo "That didn't finish. Later: $REPO/agent/get-model $1   (it resumes)"
  else
    echo "Skipped. Later: $REPO/agent/get-model $1"
  fi
}
if [ -f "$HOME/models/$MODEL" ] && [[ " ${TAV250_GET:-} " != *" other "* ]]; then  # what the backup sees pictures with, 0.6 GB
  agent/get-model eyes || echo "He works without them. Later: $REPO/agent/get-model eyes"
fi

say "Mini mode's small model (leaves memory free for other programs; about 6 GB)"
extra mini "mini/Ornith-1.5-9B-Q4_K_M.gguf"
if [ -f "$HOME/models/mini/Ornith-1.5-9B-Q4_K_M.gguf" ]; then
  entry tav250-mini.desktop "M.O.E.'S Tav250 (mini)" "The small model, so you can use the PC for other things too" " --gui --mini" false
fi

say "Dynamic Qwen4 (another big model, picked by hand with the Model button; 24 GB more)"
extra dynamic "qwen4-dynamic/Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf"

say "Moonshine (a changed Qwen4 that refuses far less; 24 GB more; he still asks before he changes anything)"
if [ -f "$HOME/models/qwen4-heretic-v3/Qwen4-35B-A3B-Uncensored-Heretic-v3-GSQ-RCO-IQ2_S-00002-of-00002.gguf" ]; then
  agent/get-moonshine || echo "That didn't finish. Later: $REPO/agent/get-moonshine   (it resumes)"
elif [[ " ${TAV250_GET:-} " == *" other "* ]]; then
  echo "Left out: this one is made for the BC-250."
elif ask "Download it now, checksum-checked?" moonshine; then
  agent/get-moonshine || echo "That didn't finish. Later: $REPO/agent/get-moonshine   (it resumes)"
else
  echo "Skipped. Later: $REPO/agent/get-moonshine"
fi

say "Linux library (CachyOS, Bazzite, Arch and BC-250 docs, about 25 MB, kept on this PC)"
if [ -f "$HOME/.local/share/tav250/library/library.db" ]; then
  echo "Have it already. Refresh any time: agent/library.py build"
elif ask "Download it now, so he can look things up without internet?" library; then
  python3 agent/library.py build || echo "That didn't work. Later: $REPO/agent/library.py build"
else
  echo "Skipped. Later: $REPO/agent/library.py build"
fi

say "Offline tests"
for t in "agent:tools" "agent:safety" "agent:plain" "agent:revive" "agent:launch" "agent:modes" "gui:window" "profiles:profile" "setup:setup"; do
  f=${t%%:*}/test_${t##*:}.py; [ "$t" = agent:tools ] && f=agent/test_agent.py
  printf '%s: %s\n' "${t##*:}" "$(python3 "$f" 2>/dev/null | tail -1)"
done
[ -n "${TAV250_GET:-}" ] && exit 0   # the wizard has its own ending
echo
echo "Done. Start it from the app menu, or run: tav250 --gui   (plain: tav250)"
echo "The GPU needs more than 10 GiB of the board's memory for these models."
