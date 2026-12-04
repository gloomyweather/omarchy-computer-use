import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


INSTALL = Path(__file__).resolve().parents[1] / "install.sh"


class CodexInstallTest(unittest.TestCase):
    def test_conflicting_marketplace_keeps_the_existing_cli(self):
        state = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="omarchy-cu-install-")))
        tools = state / "path"
        tools.mkdir()
        home = state / "home"
        home.mkdir()
        registration = state / "marketplace"
        codex = tools / "codex"
        codex.write_text("""#!/usr/bin/python3
import os, sys
from pathlib import Path

registration = Path(os.environ["TEST_MARKETPLACE"])
match sys.argv[1:]:
    case ["plugin", "marketplace", "add", source]:
        if registration.exists() and registration.read_text() != source:
            print("marketplace exists from a different source", file=sys.stderr)
            sys.exit(1)
        registration.write_text(source)
    case ["plugin", "add", "omarchy-computer-use@omarchy-computer-use"]:
        registration.with_name("installed").touch()
    case _:
        sys.exit("unexpected Codex arguments")
""")
        codex.chmod(0o755)
        sudo = tools / "sudo"
        sudo.write_text("#!/bin/sh\nexit 0\n")
        sudo.chmod(0o755)
        env = {"HOME": str(home), "PATH": f"{tools}:/usr/bin:/bin", "TEST_MARKETPLACE": str(registration)}
        first, second = state / "first checkout", state / "second checkout"
        for checkout in (first, second):
            checkout.mkdir()
            shutil.copy2(INSTALL, checkout / "install.sh")
            for name, script in (
                ("bin/omarchy-cu", "#!/bin/sh\nexit 0\n"),
                ("helper/build.sh", '#!/bin/sh\ntouch "$(dirname "$0")/built"\n'),
            ):
                executable = checkout / name
                executable.parent.mkdir()
                executable.write_text(script)
                executable.chmod(0o755)

        link = home / ".local/bin/omarchy-cu"
        for checkout in (first, first, second):
            result = subprocess.run(["bash", checkout / "install.sh", "--codex"], env=env,
                                    capture_output=True, text=True, timeout=10)
            if checkout == first:
                self.assertEqual(result.returncode, 0, result.stderr)
            else:
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("different source", result.stderr)
            self.assertEqual(Path(os.readlink(link)), first / "bin/omarchy-cu")
            self.assertEqual(registration.read_text(), str(first))
        self.assertTrue((first / "helper/built").exists())
        self.assertFalse((second / "helper/built").exists())

        plugin_install = registration.with_name("installed")
        plugin_install.unlink()
        ln = tools / "ln"
        ln.write_text("#!/bin/sh\nexit 1\n")
        ln.chmod(0o755)
        result = subprocess.run(["bash", first / "install.sh", "--codex"], env=env,
                                capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(plugin_install.exists())
        self.assertEqual(Path(os.readlink(link)), first / "bin/omarchy-cu")
