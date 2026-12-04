import json
import os
import shlex
import socket
import stat
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


BIN = Path(__file__).resolve().parents[1] / "bin" / "omarchy-cu"


class McpSessionTest(unittest.TestCase):
    def setUp(self):
        state = tempfile.TemporaryDirectory(prefix="omarchy-cu-test-")
        self.addCleanup(state.cleanup)
        self.root = Path(state.name)
        self.runtime = self.root / "runtime"
        self.runtime.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.trace = self.root / "notification.json"
        self.env = {
            "HOME": str(self.root),
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "XDG_RUNTIME_DIR": str(self.runtime),
            "OMARCHY_CU_TEST_TRACE": str(self.trace),
            "OMARCHY_CU_INDICATOR": "0",
            "OMARCHY_CU_ALLOW_SELF": "1",
            "CODEX_THREAD_ID": "test-thread",
        }
        self.fake_program("omarchy-notification-send", """
import json, os, sys
from pathlib import Path
keys = ("HYPRLAND_INSTANCE_SIGNATURE", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS",
        "XDG_CACHE_HOME", "UNRELATED_TEST_VALUE")
Path(os.environ["OMARCHY_CU_TEST_TRACE"]).write_text(json.dumps({
    "label": sys.argv[sys.argv.index("--app-name") + 1],
    "env": {key: os.getenv(key) for key in keys},
}))
""")
        # A socket inode is enough for session discovery and keeps the test independent of a compositor.
        os.mknod(self.runtime / "bus", stat.S_IFSOCK | 0o600)
        self.fake_program("systemctl", "raise SystemExit(1)\n")
        self.fake_program("notify-send", "raise SystemExit(0)\n")

    def fake_program(self, name, source):
        program = self.bin / name
        program.write_text("#!/usr/bin/python3\n" + source)
        program.chmod(0o755)

    def instance(self, signature, display, *, pid=None, listening=True):
        instance = self.runtime / "hypr" / signature
        instance.mkdir(parents=True)
        (instance / "hyprland.lock").write_text(f"{pid or os.getpid()}\n{display}\n")
        os.mknod(self.runtime / display, stat.S_IFSOCK | 0o600)
        ipc = instance / ".socket.sock"
        listener = self.enterContext(socket.socket(socket.AF_UNIX))
        try:
            listener.bind(str(ipc))
        except PermissionError:
            # Some test sandboxes prohibit bind(2). Substitute only the connect at the IPC boundary.
            os.mknod(ipc, stat.S_IFSOCK | 0o600)
            if listening:
                ipc.with_name("test-listening").touch()
            self.fake_program("fixture-python", """
import socket
import sys
from pathlib import Path

connect = socket.socket.connect
def connect_fixture(sock, address):
    if isinstance(address, str) and Path(address).name == ".socket.sock":
        if Path(address).with_name("test-listening").exists():
            return
        raise ConnectionRefusedError(address)
    return connect(sock, address)

socket.socket.connect = connect_fixture
code, *args = sys.argv[3:]
sys.argv = ["-c", *args]
exec(code)
""")
            self.env["OMARCHY_CU_PYTHON"] = str(self.bin / "fixture-python")
            return
        if listening:
            listener.listen()
        else:
            listener.close()

    def run_cli(self, *args, **env):
        return subprocess.run([BIN, *args], env=dict(self.env, **env),
                              capture_output=True, text=True, timeout=10)

    @unittest.skipIf(os.geteuid() == 0, "root can remove a file in a 0555 directory")
    def test_resume_works_with_an_unwritable_legacy_cache(self):
        cache = self.root / "legacy"
        marker = cache / "omarchy-cu" / "paused"
        marker.parent.mkdir(parents=True)
        marker.touch()
        marker.parent.chmod(0o555)
        self.addCleanup(marker.parent.chmod, 0o755)
        self.env["XDG_CACHE_HOME"] = str(cache)
        paused = self.call("type_text", {"text": "test", "screenshot": False})
        self.assertTrue(paused["isError"])
        self.assertIn("PAUSED", paused["content"][0]["text"])
        self.assertEqual(self.run_cli("resume").stdout.strip(), "resumed")
        self.fake_program("wtype", "raise SystemExit(0)\n")
        resumed = self.call("type_text", {"text": "test", "screenshot": False})
        self.assertFalse(resumed["isError"], resumed)

    def run_mcp(self, name, arguments):
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                        "clientInfo": {"name": "test", "version": "1"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": name, "arguments": arguments}},
        ]
        return subprocess.run(
            [BIN, "mcp"], env=self.env, input="\n".join(map(json.dumps, messages)) + "\n",
            capture_output=True, text=True, timeout=10,
        )

    def call(self, name, arguments):
        result = self.run_mcp(name, arguments)
        self.assertEqual(result.returncode, 0, result.stderr)
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        return next(item for item in replies if item["id"] == 2)["result"]

    def notify(self):
        reply = self.call("notify", {"title": "test"})
        self.assertFalse(reply["isError"], reply)
        return json.loads(self.trace.read_text())

    def test_discovers_the_hyprland_wayland_pair_without_session_variables(self):
        self.instance("primary-hyprland", "wayland-7")
        result = self.notify()
        self.assertEqual(result["label"], "Codex")
        self.assertEqual(result["env"]["HYPRLAND_INSTANCE_SIGNATURE"], "primary-hyprland")
        self.assertEqual(result["env"]["WAYLAND_DISPLAY"], "wayland-7")
        self.assertEqual(result["env"]["DBUS_SESSION_BUS_ADDRESS"], f"unix:path={self.runtime / 'bus'}")

    def test_uses_the_user_manager_to_disambiguate_and_share_the_cli_cache(self):
        self.instance("primary-hyprland", "wayland-7")
        self.instance("nested-hyprland", "wayland-8")
        cache = self.root / "custom cache"
        entries = [
            "HYPRLAND_INSTANCE_SIGNATURE=primary-hyprland",
            "WAYLAND_DISPLAY=wayland-7",
            f"XDG_CACHE_HOME={shlex.quote(str(cache))}",
            "UNRELATED_TEST_VALUE=private",
        ]
        self.fake_program("systemctl", f"print({chr(10).join(entries)!r})\n")
        env = self.notify()["env"]
        self.assertEqual(env["HYPRLAND_INSTANCE_SIGNATURE"], "primary-hyprland")
        self.assertEqual(env["WAYLAND_DISPLAY"], "wayland-7")
        self.assertEqual(env["XDG_CACHE_HOME"], str(cache))
        self.assertIsNone(env["UNRELATED_TEST_VALUE"])
        state = cache / "omarchy-cu"
        state.mkdir(parents=True)
        (state / "paused").touch()
        reply = self.call("type_text", {"text": "blocked", "screenshot": False})
        self.assertTrue(reply["isError"])
        self.assertIn("PAUSED", reply["content"][0]["text"])

    def test_uses_an_explicit_display_to_match_a_nested_instance(self):
        self.instance("primary-hyprland", "wayland-7")
        self.instance("nested-hyprland", "wayland-8")
        display = str(self.runtime / "wayland-8")
        self.env.update(WAYLAND_DISPLAY=display, OMARCHY_CU_AGENT_NAME="Custom")
        result = self.notify()
        self.assertEqual(result["label"], "Custom")
        self.assertEqual(result["env"]["HYPRLAND_INSTANCE_SIGNATURE"], "nested-hyprland")
        self.assertEqual(result["env"]["WAYLAND_DISPLAY"], display)

    def test_refuses_to_start_when_both_sessions_are_possible(self):
        self.instance("primary-hyprland", "wayland-7")
        self.instance("nested-hyprland", "wayland-8")
        result = self.run_mcp("notify", {"title": "test"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("HYPRLAND_INSTANCE_SIGNATURE and WAYLAND_DISPLAY", result.stderr)
        self.assertFalse(self.trace.exists())

    def test_ignores_stale_ipc_even_if_the_user_manager_prefers_it(self):
        old = subprocess.Popen(["/usr/bin/true"])
        old.wait(timeout=5)
        self.instance("stale", "wayland-7", pid=old.pid, listening=False)
        # A listener can be visible even when its recorded PID is hidden in this namespace.
        self.instance("current", "wayland-8", pid=old.pid)
        for manager in ("", "HYPRLAND_INSTANCE_SIGNATURE=stale\nWAYLAND_DISPLAY=wayland-7"):
            with self.subTest(manager=manager):
                self.fake_program("systemctl", f"print({manager!r})\n")
                env = self.notify()["env"]
                self.assertEqual(env["HYPRLAND_INSTANCE_SIGNATURE"], "current")
                self.assertEqual(env["WAYLAND_DISPLAY"], "wayland-8")

    def test_cli_pause_in_custom_cache_blocks_mcp_with_filtered_environment(self):
        typed = self.root / "typed"
        self.fake_program("wtype", f"open({str(typed)!r}, 'w').close()\n")
        self.assertEqual(self.run_cli("pause", XDG_CACHE_HOME=str(self.root / "custom cache")).stdout, "paused\n")
        reply = self.call("type_text", {"text": "test", "screenshot": False})
        self.assertTrue(reply["isError"], reply)
        self.assertIn("PAUSED", reply["content"][0]["text"])
        self.assertFalse(typed.exists())
        self.assertEqual(self.run_cli("toggle").stdout, "resumed\n")
        reply = self.call("type_text", {"text": "test", "screenshot": False})
        self.assertFalse(reply["isError"], reply)
        self.assertTrue(typed.exists())

    def test_legacy_marker_discovered_by_mcp_can_be_resumed_from_another_cache(self):
        custom = self.root / "legacy cache"
        legacy = custom / "omarchy-cu/paused"
        legacy.parent.mkdir(parents=True)
        legacy.touch()
        self.fake_program("systemctl", f"print({('XDG_CACHE_HOME=' + shlex.quote(str(custom)))!r})\n")
        reply = self.call("type_text", {"text": "test", "screenshot": False})
        self.assertTrue(reply["isError"], reply)
        self.assertIn("PAUSED", reply["content"][0]["text"])
        self.fake_program("systemctl", "raise SystemExit(1)\n")
        self.assertEqual(self.run_cli("toggle").stdout, "resumed\n")
        self.fake_program("systemctl", f"print({('XDG_CACHE_HOME=' + shlex.quote(str(custom)))!r})\n")
        self.fake_program("wtype", "raise SystemExit(0)\n")
        reply = self.call("type_text", {"text": "test", "screenshot": False})
        self.assertFalse(reply["isError"], reply)
        self.assertFalse(legacy.exists())

    def test_two_concurrent_toggles_share_one_marker(self):
        caches = [self.root / "cache-a", self.root / "cache-b"]
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(lambda cache: self.run_cli("toggle", XDG_CACHE_HOME=str(cache)), caches))
        self.assertEqual([item.returncode for item in results], [0, 0])
        self.assertCountEqual([item.stdout for item in results], ["paused\n", "resumed\n"])

    def test_clipboard_writes_obey_pause_in_cli_and_mcp(self):
        copied = self.root / "copied"
        self.fake_program("wl-copy", f"import sys\nopen({str(copied)!r}, 'w').write(sys.stdin.read())\n")
        self.assertEqual(self.run_cli("pause").returncode, 0)
        cli = self.run_cli("clipboard", "cli text")
        self.assertNotEqual(cli.returncode, 0)
        self.assertIn("PAUSED", cli.stderr)
        reply = self.call("clipboard", {"text": "mcp text"})
        self.assertTrue(reply["isError"], reply)
        self.assertIn("PAUSED", reply["content"][0]["text"])
        self.assertFalse(copied.exists())
        self.assertEqual(self.run_cli("resume").stdout, "resumed\n")
        self.assertEqual(self.run_cli("clipboard", "cli text").returncode, 0)
        self.assertEqual(copied.read_text(), "cli text")
        reply = self.call("clipboard", {"text": ""})
        self.assertFalse(reply["isError"], reply)
        self.assertEqual(copied.read_text(), "")

    def test_clipboard_read_and_button_release_work_while_paused(self):
        self.fake_program("wl-paste", "import sys\nprint('text/plain' if '-l' in sys.argv else 'original', end='')\n")
        released = self.root / "released"
        helper = self.root / ".cache/omarchy-cu/bin/hypr-pointer"
        helper.parent.mkdir(parents=True)
        helper.write_text(f"#!/usr/bin/python3\nimport sys\nopen({str(released)!r}, 'w').write(' '.join(sys.argv[1:]))\n")
        helper.chmod(0o755)
        self.assertEqual(self.run_cli("pause").returncode, 0)
        self.assertEqual(self.run_cli("clipboard").stdout, "original")
        reply = self.call("clipboard", {})
        self.assertFalse(reply["isError"], reply)
        self.assertEqual(reply["content"][0]["text"], "original")
        reply = self.call("mouse_button", {"action": "up", "screenshot": False})
        self.assertFalse(reply["isError"], reply)
        self.assertEqual(released.read_text(), "up left")

    def test_interrupted_paste_restores_clipboard_while_paused(self):
        copied = self.root / "copied"
        self.fake_program("wl-paste", "import sys\nprint('text/plain' if '-l' in sys.argv else 'original', end='')\n")
        self.fake_program("wl-copy", f"""
import subprocess, sys
with open({str(copied)!r}, 'a') as out:
    out.write(sys.stdin.read() + '\\n')
if '--sensitive' in sys.argv:
    subprocess.run([{str(BIN)!r}, 'pause'], check=True)
""")
        reply = self.call("type_text", {"text": "temporary", "via_clipboard": True, "screenshot": False})
        self.assertTrue(reply["isError"], reply)
        self.assertIn("PAUSED", reply["content"][0]["text"])
        self.assertEqual(copied.read_text().splitlines(), ["temporary", "original"])

    def test_pause_while_reading_clipboard_prevents_staging_a_new_paste(self):
        copied = self.root / "copied"
        self.fake_program("wl-paste", f"""
import subprocess, sys
if "-l" in sys.argv:
    print("text/plain")
else:
    subprocess.run([{str(BIN)!r}, "pause"], check=True, stdout=subprocess.DEVNULL)
    print("original")
""")
        self.fake_program("wl-copy", f"open({str(copied)!r}, 'w').close()\n")
        reply = self.call("type_text", {"text": "temporary", "via_clipboard": True, "screenshot": False})
        self.assertTrue(reply["isError"], reply)
        self.assertIn("PAUSED", reply["content"][0]["text"])
        self.assertFalse(copied.exists())

    def test_limits_the_native_popup_wait_when_codex_has_a_shorter_tool_timeout(self):
        self.env["OMARCHY_CU_MCP_ASK_MAX_SECONDS"] = "0.1"
        self.fake_program("omarchy-menu-input", "import time\ntime.sleep(0.7)\nprint('too late')\n")
        self.fake_program("omarchy-shell", "raise SystemExit(0)\n")
        reply = self.call("ask_user", {"question": "test", "timeout_seconds": 2})
        self.assertFalse(reply["isError"], reply)
        self.assertIsNone(json.loads(reply["content"][0]["text"])["answer"])


if __name__ == "__main__":
    unittest.main()
