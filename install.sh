#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
  cat <<'EOF'
./install.sh [--codex | --claude | --cli-only] [--keybind]

Install the CLI and the local Codex plugin when Codex is available.
If only Claude Code is available, install its plugin.

  --codex       require Codex and install its plugin
  --claude      require Claude Code and install its plugin
  --cli-only    install the CLI without any agent plugin
  --no-claude   skip Claude Code in automatic mode
  --keybind     bind Super+Ctrl+Alt+P to pause and resume input
EOF
}

keybind=0
client=auto
allow_claude=1
for arg in "$@"; do
  case "$arg" in
    --codex) client=codex ;;
    --claude) client=claude ;;
    --cli-only) client=cli ;;
    --no-claude) allow_claude=0 ;;
    --keybind) keybind=1 ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'unknown option %s\n' "$arg" >&2; exit 2 ;;
  esac
done

if [[ $client == auto ]]; then
  client=cli
  if command -v codex >/dev/null; then
    client=codex
  elif ((allow_claude)) && command -v claude >/dev/null; then
    client=claude
  fi
fi

if [[ $client != cli ]] && ! command -v "$client" >/dev/null; then
  printf 'The %s command is required. Use --cli-only to install just omarchy-cu.\n' "$client" >&2
  exit 1
fi

say() { printf '\033[1m==>\033[0m %s\n' "$*"; }

# 1. dependencies (all in Arch repos; most ship with Omarchy)
need=()
for pair in grim:grim wtype:wtype wl-copy:wl-clipboard tesseract:tesseract hyprctl:hyprland \
            cc:base-devel wayland-scanner:wayland pkg-config:pkgconf python3:python; do
  command -v "${pair%%:*}" >/dev/null || need+=("${pair#*:}")
done
# OCR languages: eng + rus by default; override with OMARCHY_CU_OCR_INSTALL="eng deu ..."
for l in ${OMARCHY_CU_OCR_INSTALL:-eng rus}; do
  [[ -e /usr/share/tessdata/$l.traineddata ]] || need+=("tesseract-data-$l")
done
if ((${#need[@]})); then
  say "installing: ${need[*]}"
  sudo pacman -S --needed --noconfirm "${need[@]}"
fi

# Prepare the CLI link on its destination filesystem before enabling the plugin.
cli_dir="$HOME/.local/bin"
cli_link="$cli_dir/omarchy-cu"
mkdir -p -- "$cli_dir"
if [[ -d $cli_link && ! -L $cli_link ]]; then
  printf 'Cannot install the CLI at %s because it is a directory.\n' "$cli_link" >&2
  exit 1
fi
staged_cli="$(mktemp -d -- "$cli_dir/.omarchy-cu-install.XXXXXXXX")"
trap 'rm -rf -- "$staged_cli"' EXIT
ln -s -- "$here/bin/omarchy-cu" "$staged_cli/omarchy-cu"

# Reject a conflicting Codex marketplace before replacing the shared helper or CLI.
if [[ $client == codex ]]; then
  say "installing Codex plugin"
  codex plugin marketplace add "$here"
fi

# 2. pointer helper
say "building pointer helper"
"$here/helper/build.sh" >/dev/null

# 3. Local plugin for the selected agent
if [[ $client == codex ]]; then
  codex plugin add omarchy-computer-use@omarchy-computer-use
elif [[ $client == claude ]]; then
  say "installing Claude Code plugin"
  mp=omarchy-computer-use; id="omarchy-computer-use@$mp"
  # a marketplace registered from another checkout would keep serving the old copy: re-point it
  cur="$(claude plugin marketplace list --json 2>/dev/null | python3 -c '
import json, sys
try:
    for m in json.load(sys.stdin):
        if m.get("name") == sys.argv[1]:
            print(m.get("path") or (m.get("source") or {}).get("path") or "")
except Exception:
    pass' "$mp" || true)"
  if [[ -n $cur && $(readlink -f "$cur") != "$here" ]]; then
    say "marketplace $mp pointed at $cur; re-registering from $here"
    claude plugin marketplace remove "$mp" >/dev/null 2>&1 || true
  fi
  claude plugin marketplace add "$here" >/dev/null 2>&1 || claude plugin marketplace update "$mp" >/dev/null 2>&1 || true
  # `install` is a no-op when already installed: `update` picks up a newer version on re-runs
  claude plugin install "$id" >/dev/null 2>&1 || true
  claude plugin update "$id" >/dev/null 2>&1 || true
fi

# 4. CLI
mv -fT -- "$staged_cli/omarchy-cu" "$cli_link"
say "cli: ~/.local/bin/omarchy-cu"
"$here/bin/omarchy-cu" doctor || true

# 5. kill-switch keybinding
if ((keybind)); then
  lua="$HOME/.config/hypr/bindings.lua" conf="$HOME/.config/hypr/bindings.conf"
  cmd="$HOME/.local/bin/omarchy-cu toggle"
  if grep -qs "omarchy-cu toggle" "$lua" "$conf"; then
    say "kill switch already bound"
  elif [[ -f $lua ]]; then
    cp "$lua" "$lua.bak.omarchy-cu"
    printf '\n-- Pause / resume agent computer use (omarchy-cu kill switch).\no.bind("SUPER + CTRL + ALT + P", "Pause agent computer use", "%s")\n' "$cmd" >> "$lua"
    hyprctl reload >/dev/null || true
    say "kill switch: SUPER+CTRL+ALT+P"
  elif [[ -f $conf ]]; then
    cp "$conf" "$conf.bak.omarchy-cu"
    printf '\n# Pause / resume agent computer use (omarchy-cu kill switch).\nbindd = SUPER CTRL ALT, P, Pause agent computer use, exec, %s\n' "$cmd" >> "$conf"
    hyprctl reload >/dev/null || true
    say "kill switch: SUPER+CTRL+ALT+P"
  else
    echo "warning: no ~/.config/hypr/bindings.lua or bindings.conf; bind \`$cmd\` to a key yourself" >&2
  fi
fi

case "$client" in
  codex) say "restart Codex and start a local session to load the omarchy-cu tools" ;;
  claude) say "restart Claude Code (or use /mcp reconnect) to load the computer tools" ;;
  cli) say "run omarchy-cu --help to see the CLI commands" ;;
esac
