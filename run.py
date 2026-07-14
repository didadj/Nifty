from __future__ import annotations

import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

HOST = "127.0.0.1"


def find_free_port(start: int = 8000, end: int = 8010) -> int:
    for port in range(start, end + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((HOST, port))
                return port
            except OSError:
                continue
    raise RuntimeError(
        "Kein freier Port zwischen 8000 und 8010. "
        "Schließe alte NIFTY- oder Python-Fenster und versuche es erneut."
    )


def open_browser(port: int) -> None:
    time.sleep(2.5)
    webbrowser.open(f"http://{HOST}:{port}")


def main() -> int:
    port = find_free_port()
    url = f"http://{HOST}:{port}"
    print("=" * 52)
    print("NIFTY V11.1 startet")
    print(f"Adresse: {url}")
    print("Dieses Fenster muss geöffnet bleiben.")
    print("=" * 52)

    Path("data").mkdir(exist_ok=True)
    Path("data/last_port.txt").write_text(str(port), encoding="utf-8")
    threading.Thread(target=open_browser, args=(port,), daemon=True).start()

    command = [
        sys.executable,
        "-m",
        "uvicorn",
        "backend.app.main:app",
        "--host",
        HOST,
        "--port",
        str(port),
    ]
    return subprocess.call(command)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"\nSTARTFEHLER: {exc}")
        input("Enter zum Schließen...")
        raise
