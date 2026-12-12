"""Bootstrap and run the local single-user company workspace."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.request import urlopen
import venv
import time

ROOT = Path(__file__).resolve().parents[1]


def main():
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    ollama = shutil.which("ollama")
    if not npm or not ollama:
        sys.exit("Install Node.js 20+ and Ollama, then rerun this command.")
    python = ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if not python.exists():
        venv.create(ROOT / ".venv", with_pip=True)
    subprocess.run([python, "-m", "pip", "install", "-r", "requirements.txt"], cwd=ROOT / "backend", check=True)
    subprocess.run([npm, "ci", "--no-audit"], cwd=ROOT / "frontend", check=True)
    subprocess.run([ollama, "list"], check=True)
    try:
        with urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as response:
            models = json.load(response)["models"]
    except OSError:
        sys.exit("Start Ollama with ollama serve and rerun this command.")
    if not any("qwen" in model["name"].lower() for model in models):
        subprocess.run([ollama, "pull", "qwen2.5:1.5b"], check=True)
    servers = []
    try:
        servers.append(subprocess.Popen([python, "-m", "uvicorn", "app.main:app"], cwd=ROOT / "backend"))
        servers.append(subprocess.Popen([shutil.which("node"), "node_modules/vite/bin/vite.js", "--strictPort"], cwd=ROOT / "frontend"))
        while all(server.poll() is None for server in servers):
            time.sleep(0.5)
        sys.exit("A server exited. Check its output above.")
    except KeyboardInterrupt:
        pass
    finally:
        for server in servers:
            if server.poll() is None:
                server.terminate()
        for server in servers:
            server.wait()


if __name__ == "__main__":
    main()
