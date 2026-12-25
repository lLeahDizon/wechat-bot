import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest


class Release(unittest.TestCase):
    def test_switch(self):
        source = Path(__file__).resolve().parents[1]
        for mode in ("missing", "busy", "ok", "failure", "slow", "timeout"):
            with self.subTest(mode=mode), TemporaryDirectory() as tmp:
                root = Path(tmp)
                live = root / "homework-bot"
                live.mkdir()
                rev = "a" * 40
                new = root / "homework-releases" / rev
                new.mkdir(parents=True)
                for folder in (live, new):
                    (folder / "bridge.py").touch()
                    (folder / "SHA256SUMS").touch()
                    (folder / "service.sh").write_text("exit 0")
                (new / "REVISION").write_text(rev)
                (new / "bridge.py").write_text("# relay change")
                if mode != "missing":
                    (root / "inbox").mkdir()
                    (root / "out").mkdir()
                if mode == "busy":
                    (root / "inbox/task.json").touch()
                script = (source / "deploy/switch.sh").read_text()
                for prefix in ("/opt/", "/run/", "/var/lib/homework-bot/"):
                    script = script.replace(prefix, tmp + "/")
                runner = root / "simulate.sh"
                runner.write_text(script)
                commands = dict(flock=":", sha256sum=":", sleep=":", docker=
                    'if [[ $MODE == slow && ! -e "$ROOT/waited" ]]; then touch "$ROOT/waited"; exit 1; fi\n'
                    'if [[ $MODE == timeout && -e "$ROOT/homework-bot/REVISION" ]]; then exit 1; fi', systemctl=
                    'echo "$1" >> "$ROOT/events"\n'
                    'if [[ $MODE == failure && $1 == start && -f "$ROOT/homework-bot/REVISION" ]]; then exit 1; fi')
                for name, body in commands.items():
                    tool = root / name
                    tool.write_text("#!/bin/bash\n" + body + "\n")
                    tool.chmod(0o755)
                result = subprocess.run(["bash", runner, rev], capture_output=True,
                    env=dict(os.environ, PATH=tmp+":"+os.environ["PATH"], ROOT=tmp, MODE=mode))
                self.assertEqual(result.returncode == 0, mode in ("ok", "slow"), result.stderr)
                self.assertEqual((live / "REVISION").exists(), mode in ("ok", "slow"))
                self.assertEqual((root / "events").exists(), mode in ("ok", "failure", "slow", "timeout"))
                if mode in ("failure", "timeout"):
                    self.assertIn(b"restored previous version", result.stderr)
