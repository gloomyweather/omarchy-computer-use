# omarchy-computer-use

computer use for ai agents on [omarchy](https://omarchy.org) and hyprland.

use Codex to take screenshots, find on-screen text with OCR, read the accessibility tree, send keyboard and pointer input, manage windows, and run Omarchy commands. the same tools are available from the shell or through MCP in clients such as [Claude Code](https://claude.com/claude-code) and OpenCode.

the desktop tools run with your normal user permissions on a stock Omarchy install.

![claude filling a libreoffice sheet through omarchy-cu, with the orange "claude is using your computer" frame around the screen](.github/screenshot.png)

## features

* **sees the screen**: screenshots of a monitor, all monitors or one window, with the cursor drawn in and a text summary of every visible window. `zoom` reads small text.
* **finds things by name, not by pixels**: `click_text "Save"` runs ocr and clicks the label. `ui_tree` reads the accessibility tree of gtk, qt and chromium apps and clicks buttons by id, without even moving the mouse.
* **mouse and keyboard that just work on wayland**: a native virtual pointer (a tiny c helper, built on first use), `wtype` for unicode typing on any layout, real key combos and sequences.
* **knows hyprland**: windows, workspaces, float / tile / fullscreen / move / resize / pin, launching apps by name like the launcher does. supports the new lua dispatch syntax (hyprland 0.55+, current omarchy) and the old one.
* **knows omarchy**: ~400 system commands (themes, audio, display, wifi, toggles, …) are searchable and runnable, plus native popups to ask you a question and desktop notifications.
* **one coordinate space** — actions use the scaled Hyprland layout. screenshot results give the image origin for mapping crops and secondary monitors to that layout.
* **on-screen indicator** — the frame and pill show which agent is using the desktop. they hide during screenshots and OCR.
* **a kill switch** — click the indicator or run `omarchy-cu pause`. install with `--keybind` to also use `Super+Ctrl+Alt+P`.
* **it won't hit its own terminal**: keystrokes into the agent's own window are refused, so a stray `escape` can't interrupt the agent itself.
* **reads russian too**: ocr in english and russian out of the box, more languages with one package.

## requirements

* [omarchy](https://omarchy.org), or arch linux with hyprland. other wlroots compositors are not supported (window control talks to the hyprland socket).
* python 3 with `python-gobject`. the cli and mcp server use only the standard library, gobject is needed for the accessibility tree and the indicator.
* a local Codex installation with `codex plugin` for the bundled plugin. the CLI and standalone MCP server can also be used independently.

### dependencies

the packages are available from the official Arch repositories. `install.sh` installs missing capture, input, OCR, and build dependencies. on a minimal Hyprland install, also install the accessibility and indicator packages below to use those features.

| package | what for |
|---|---|
| `grim` | screenshots |
| `wtype` | keyboard |
| `wl-clipboard` | clipboard, long pastes |
| `tesseract`, `tesseract-data-eng`, `tesseract-data-rus` | ocr (`find_text`, `click_text`, `wait_for`) |
| `base-devel`, `wayland`, `pkgconf` | to build the virtual pointer helper (once) |
| `python-gobject`, `at-spi2-core` | accessibility tree (`ui_tree`, `ui_action`) |
| `gtk4`, `gtk4-layer-shell` | the on-screen indicator |
| `imagemagick` *(optional)* | sharper ocr on dark themes |

## install

on the Omarchy or Hyprland computer you want to control, clone the repo and run the installer.

```sh
git clone https://github.com/gloomyweather/omarchy-computer-use.git ~/.local/share/omarchy-computer-use
cd ~/.local/share/omarchy-computer-use
./install.sh --codex
```

the installer sets up dependencies, builds the pointer helper, links the CLI to `~/.local/bin/omarchy-cu`, and installs the Codex plugin from the local marketplace. restart Codex and open a local session to load the `omarchy-cu` MCP server and the `computer-use` skill. in the Codex TUI, `/mcp` lists the server.

without a client flag, the installer selects Codex when available, then Claude Code, then the CLI alone.

| flag | |
|---|---|
| `--codex` | require Codex and install its plugin |
| `--claude` | require Claude Code and install its plugin |
| `--cli-only` | install just the CLI |
| `--no-claude` | skip Claude Code in automatic mode |
| `--keybind` | back up Hyprland's bindings file and bind `Super+Ctrl+Alt+P` to pause or resume input |

other ocr languages: `OMARCHY_CU_OCR_INSTALL="eng rus deu" ./install.sh`.

### install the Codex plugin manually

run these commands from the checkout, after installing the CLI and its dependencies with `./install.sh --cli-only`.

```sh
codex plugin marketplace add "$PWD"
codex plugin add omarchy-computer-use@omarchy-computer-use
```

if you previously registered this utility as a standalone server named `computer`, use `codex mcp get computer` to check its command. after moving to the plugin, remove that legacy registration with `codex mcp remove computer` if it points to this utility.

to upgrade an existing installation, run `git pull --ff-only` and `./install.sh --codex` from the registered checkout, then restart Codex. use `codex plugin marketplace list` to find the registered checkout if you have more than one.

## usage

### with Codex

ask for a desktop task or invoke `$omarchy-computer-use:computer-use` directly.

```
open files and make a folder called "drafts" in documents
switch to the mono theme and show me how it looks
what's on my second monitor?
launch my app and check that the settings dialog opens without errors
put firefox on workspace 2 and the terminal next to it
```

a few things worth knowing:

* Codex uses the local desktop session associated with Hyprland. you can pause input via the indicator or with `omarchy-cu pause`.
* use a connected browser for page content. the desktop tool can handle system dialogs and other native windows.

### as a standalone MCP server

for Codex without the bundled plugin, add a stdio server in `~/.codex/config.toml`. use the absolute path to this checkout. `env_vars` forwards values from the local Codex process, and the longer tool timeout allows the popup's default five-minute wait.

```toml
[mcp_servers.omarchy-cu]
command = "/absolute/path/to/checkout/bin/omarchy-cu"
args = ["mcp"]
env_vars = [
  "XDG_RUNTIME_DIR", "WAYLAND_DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE",
  "DBUS_SESSION_BUS_ADDRESS", "XDG_CACHE_HOME", "XDG_DATA_DIRS",
]
tool_timeout_sec = 315

[mcp_servers.omarchy-cu.env]
OMARCHY_CU_AGENT_NAME = "Codex"
```

for Claude Code, run `./install.sh --claude`. for other MCP clients, use the same command and `["mcp"]` arguments.

```jsonc
// opencode.json
{ "mcp": { "computer": { "type": "local", "command": ["/absolute/path/to/checkout/bin/omarchy-cu", "mcp"] } } }
```

`skills/computer-use/SKILL.md` doubles as an `AGENTS.md` snippet for agents without skills.

### from the shell

everything is also a cli command, handy for scripts and for agents that only have a shell. they can read the saved png files.

```sh
omarchy-cu screenshot                 # saves a png, prints its path + monitors and windows
omarchy-cu find "Sign in"             # ocr: center coordinates and boxes
omarchy-cu click-text "Sign in"
omarchy-cu click 640 360 --double
omarchy-cu type "привет, world"; omarchy-cu key ctrl+Return
omarchy-cu ui --window Files          # accessibility tree and element IDs
omarchy-cu ui-do '<element-id>'       # use an ID printed by the preceding command
omarchy-cu launch "chromium https://example.com"
omarchy-cu workspace 3
omarchy-cu ask "deploy now?" yes no   # native popup, prints the answer
omarchy-cu pause                      # kill switch; use resume or toggle as needed
omarchy-cu doctor                     # checks every dependency
omarchy-cu --help
```

## mcp tools

| tool | what it does |
|---|---|
| `screenshot` | focused monitor, all of them or one window, with the cursor and a summary of the windows |
| `zoom` | magnified crop for small text and icons |
| `find_text`, `click_text` | ocr: exact coordinates of on-screen text, or click it |
| `ui_tree`, `ui_action` | accessibility tree, then click / focus / set text by element id |
| `click`, `move_mouse`, `drag`, `scroll`, `mouse_button` | pointer: any button, double / triple click, modifier-click |
| `type_text`, `key` | unicode typing on any layout, key combos and sequences |
| `windows`, `focus_window`, `close_window`, `workspace` | hyprland windows and workspaces |
| `window` | float, tile, fullscreen, maximize, move to workspace, move, resize, swap, pin |
| `apps`, `launch` | installed apps by name, or any command, and wait for the window |
| `omarchy`, `omarchy_commands` | search and run the omarchy command center |
| `ask_user`, `notify` | a native popup (pick a choice or type an answer), a notification |
| `wait_for` | wait until text or a window appears or disappears |
| `keybindings`, `clipboard`, `wait`, `hyprctl` | the small stuff |

action tools return a fresh screenshot by default, pass `screenshot: false` to skip it.

use the IDs from the latest `ui_tree` response in your cache. A new snapshot invalidates previous IDs, even when it shows the same window. For manual debugging, `ui_action` and `omarchy-cu ui-do` also accept a raw child-index path like `0.2.1` with an explicit window selector. Raw paths can change when the UI changes.

## safety

* nothing runs as root. there is no `uinput` device: the pointer and keyboard are ordinary wayland clients, like any app on your desktop.
* the indicator is on whenever the agent was active in the last 20 seconds. it turns red while paused.
* pause blocks new input and clipboard writes until you resume (`omarchy-cu resume`, the pill, or the key). You can still read the clipboard and release a held mouse button.
* the CLI, MCP server and indicators share `~/.cache/omarchy-cu/paused` across cache settings. each Hyprland session has its own indicator. when a process sees an older pause marker in its custom `XDG_CACHE_HOME`, it transfers the pause to the shared location. after upgrading, restart MCP sessions and close any indicator still running the older version.
* keystrokes into the agent's own terminal are refused. compositor binds like `super + 2` still work there.
* the CLI saves PNG files in `/tmp/omarchy-cu` by default. MCP sends screenshot images to the connected client as part of the tool result.

## config

these variables configure the shell CLI. to pass custom values to a standalone Codex MCP server, put them in `[mcp_servers.omarchy-cu.env]` or add their names to `env_vars`.

| var | default | |
|---|---|---|
| `OMARCHY_CU_MAX_EDGE` | `1280` | long edge of the screen space and of screenshots |
| `OMARCHY_CU_AUTO_SCREENSHOT` | `1` | screenshot after actions |
| `OMARCHY_CU_SETTLE` | `0.35` | seconds to wait before that screenshot |
| `OMARCHY_CU_OCR_LANGS` | auto | every installed one of eng / rus / ukr / deu / fra / spa, or e.g. `eng+rus` |
| `OMARCHY_CU_INDICATOR` | `1` | the on-screen indicator |
| `OMARCHY_CU_IDLE` | `20` | seconds of inactivity before the indicator hides |
| `OMARCHY_CU_AGENT_NAME` | auto | name in the indicator, desktop notifications, and popups. the Codex plugin sets it to `Codex` |
| `OMARCHY_CU_MCP_ASK_MAX_SECONDS` | unset | optional limit on how long an MCP popup waits for a reply. the Codex plugin sets it to `45` |
| `OMARCHY_CU_COLOR` | theme accent | indicator color |
| `OMARCHY_CU_ALLOW_SELF` | `0` | allow keyboard input into the agent's own terminal |
| `OMARCHY_CU_OWN_WINDOW` | auto | address of the agent's own window, for terminals that run many windows in one process |
| `OMARCHY_CU_PYTHON` | `/usr/bin/python3` | interpreter for the cli and the mcp server (needs python-gobject) |
| `OMARCHY_CU_PASTE_WAIT` | `0.6` | seconds before `via_clipboard` restores your clipboard |

## troubleshooting

* **start with `omarchy-cu doctor`**. it checks every dependency and says what to install.
* **`ui_tree` is empty**: the app doesn't expose accessibility. gtk apps do. qt apps need `QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1`, chromium and electron apps need `--force-renderer-accessibility`. ocr works everywhere else.
* **ocr can't read cyrillic** (or another script): install the language, e.g. `sudo pacman -S tesseract-data-rus`. no restart needed.
* **a `super + shift + …` bind doesn't fire**: binds with several modifiers often ignore virtual keyboards. use the native tools instead (`launch`, `window`, `workspace`, `omarchy`).
* **Codex doesn't list `omarchy-cu`** — restart Codex and open a local session. run `./install.sh --codex` again to see any plugin installation error.
* **Codex reports multiple Hyprland sessions** — the launcher uses the session selected by the systemd user manager or the single matching instance. to select one explicitly, use the standalone MCP configuration and provide `HYPRLAND_INSTANCE_SIGNATURE` and `WAYLAND_DISPLAY` in the server's environment.

## how it works

```
.claude-plugin/   plugin.json (with the `computer` mcp server), marketplace.json
plugin.json       portable Codex plugin manifest
mcp.json          Codex stdio launcher for the `omarchy-cu` server
skills/           the computer-use skill: when and how the agent should use the desktop
bin/omarchy-cu    launcher: cli + `mcp` stdio server
src/omarchy_cu/   core.py     capture, input, ocr, hyprland, omarchy
                  a11y.py     accessibility tree (at-spi)
                  overlay.py  the indicator (gtk4 layer shell)
                  pause.py    shared kill switch
                  server.py   mcp server
                  session.py  Wayland session discovery for MCP launchers
                  cli.py      cli
helper/           hypr-pointer.c: zwlr_virtual_pointer_v1 client, built on first use
```

screenshots come from `grim`, scaled down to one "screen space" so the model always sees the same size. clicks are mapped back to real pixels per monitor. with imagemagick installed, ocr runs tesseract twice in parallel (as is, and upscaled, binarised and inverted for dark themes) and merges the words.

## uninstall

for the Codex plugin, run

```sh
codex plugin remove omarchy-computer-use@omarchy-computer-use
codex plugin marketplace remove omarchy-computer-use
```

if you used the standalone Codex configuration, remove the `omarchy-cu` server with `codex mcp remove omarchy-cu`.

for Claude Code, run

```sh
claude plugin uninstall omarchy-computer-use@omarchy-computer-use
claude plugin marketplace remove omarchy-computer-use
```

to remove the CLI link, run

```sh
rm ~/.local/bin/omarchy-cu
```

if you used `--keybind`, remove the "pause agent computer use" lines from `~/.config/hypr/bindings.lua` (or `bindings.conf`).

## license

[mit](LICENSE)

may your agent always click the right button (⌐■_■)
