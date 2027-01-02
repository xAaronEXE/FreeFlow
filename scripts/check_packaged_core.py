"""Exercise the frozen executable without a model download or real global input."""
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import tempfile


def main():
    root = Path(__file__).resolve().parents[1]
    exe = root / "dist-core" / "freeflow-core" / ("freeflow-core.exe" if os.name == "nt" else "freeflow-core")
    with tempfile.TemporaryDirectory() as home:
        with subprocess.Popen([str(exe), "--no-hotkeys", "--no-preload"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True, encoding="utf-8",
                              env={**os.environ, "FREEFLOW_HOME": home, "PYTHONUTF8": "1"}) as proc:
            messages = queue.Queue()
            def read():
                for line in proc.stdout:
                    messages.put(json.loads(line))
            threading.Thread(target=read, daemon=True).start()
            def until(predicate):
                while True:
                    msg = messages.get(timeout=60)
                    if predicate(msg):
                        return msg
            try:
                until(lambda m: m.get("event") == "ready")
                proc.stdin.write('{"id":1,"cmd":"status"}\n'); proc.stdin.flush()
                result = until(lambda m: m.get("id") == 1)
                assert result["ok"] and result["result"]["config"]
                proc.stdin.write('{"id":2,"cmd":"shutdown"}\n'); proc.stdin.flush()
                proc.wait(timeout=30)
                assert proc.returncode == 0
            finally:
                if proc.poll() is None:
                    proc.kill()
    print("Packaged backend protocol smoke passed")


if __name__ == "__main__":
    main()
