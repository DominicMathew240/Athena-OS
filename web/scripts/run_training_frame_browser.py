#!/usr/bin/env python3
"""Run the real training-frame browser flow with disposable local data.

Requires ffmpeg, ffprobe, Node, Playwright and the console Python dependencies.
ATHENA_SMOKE_PYTHON selects Python; PLAYWRIGHT_NODE_MODULES selects node_modules.
"""
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

web = Path(__file__).resolve().parent.parent
python = os.environ.get("ATHENA_SMOKE_PYTHON", sys.executable)
for command in ("node", "ffmpeg", "ffprobe"):
    if not shutil.which(command):
        sys.exit(f"Required tool not found: {command}")
env = os.environ.copy()
env.pop("PYTHONPATH", None)
with tempfile.TemporaryDirectory(prefix="athena-training-frame-") as temp:
    env.update(ATHENA_DATA_HOME=str(Path(temp) / "data"), DJANGO_DEBUG="1", ATHENA_SECURE_SSL="0", ATHENA_SMOKE_PASSWORD=secrets.token_urlsafe(24))
    for key in ("ATHENA_DB_PATH", "ATHENA_MEDIA_ROOT", "DJANGO_SECRET_KEY"):
        env.pop(key, None)
    Path(env["ATHENA_DATA_HOME"]).mkdir()
    seed = subprocess.run([python, "scripts/seed_training_frame_browser.py"], cwd=web, env=env, text=True, capture_output=True)
    if seed.returncode:
        sys.exit(seed.stderr or "Seeding failed")
    env["SEED_JSON"] = seed.stdout.strip().splitlines()[-1]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env["BASE"] = f"http://127.0.0.1:{port}"
    log_path = Path(temp) / "server.log"
    with log_path.open("w+") as log:
        server = subprocess.Popen([python, "manage.py", "runserver", f"127.0.0.1:{port}", "--noreload"], cwd=web, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(100):
                try:
                    with urllib.request.urlopen(env["BASE"] + "/login/", timeout=1):
                        break
                except OSError:
                    if server.poll() is not None:
                        raise RuntimeError("server stopped during startup")
                    time.sleep(0.2)
            else:
                raise RuntimeError("server startup timeout")
            result = subprocess.run(["node", "scripts/test_training_frame_browser.cjs"], cwd=web, env=env, timeout=240)
            if result.returncode:
                log.flush()
                print(log_path.read_text()[-4000:], file=sys.stderr)
            sys.exit(result.returncode)
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()