"""Actualizaciones de BotSC desde las Releases de GitHub.

Al abrir el panel se consulta la última Release de REPO. Si su versión es mayor
que la instalada y trae un BotSC.exe, se ofrece descargarla. Como un .exe no puede
sustituirse a sí mismo mientras se ejecuta, se descarga como BotSC.new.exe y un
pequeño script espera a que se cierre la aplicación, cambia el archivo y la vuelve a abrir.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

REPO = "perezbalseiro/BotSC"
ASSET_NAME = "BotSC.exe"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_URL = f"https://github.com/{REPO}/releases"
_HEADERS = {"User-Agent": "BotSC-updater", "Accept": "application/vnd.github+json"}


class UpdateError(Exception):
    pass


def parse_version(text: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", text or "")
    return tuple(int(n) for n in nums[:3]) or (0,)


def latest_release(timeout: float = 8) -> dict | None:
    """Devuelve {"version", "notes", "url", "size"} de la última Release con BotSC.exe, o None."""
    req = urllib.request.Request(API_URL, headers=_HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:  # sin Releases (o repositorio privado)
            return None
        raise UpdateError(f"GitHub respondió {e.code}") from e
    except (OSError, ValueError) as e:
        raise UpdateError(str(e)) from e
    asset = next((a for a in data.get("assets", []) if a.get("name") == ASSET_NAME), None)
    if not asset:
        return None
    return {
        "version": data.get("tag_name", "").lstrip("vV"),
        "notes": (data.get("body") or "").strip(),
        "url": asset["browser_download_url"],
        "size": asset.get("size", 0),
    }


def is_newer(remote: str, local: str) -> bool:
    return parse_version(remote) > parse_version(local)


def download(url: str, dest: str, progress=None) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "BotSC-updater"})
    tmp = dest + ".part"
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while chunk := r.read(256 * 1024):
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except OSError as e:
        raise UpdateError(f"No se pudo descargar: {e}") from e
    with open(tmp, "rb") as f:
        if f.read(2) != b"MZ" or os.path.getsize(tmp) < 1_000_000:
            os.remove(tmp)
            raise UpdateError("El archivo descargado no parece un ejecutable válido.")
    os.replace(tmp, dest)


def install_and_restart(new_exe: str) -> None:
    """Lanza el script que sustituye BotSC.exe por new_exe en cuanto se cierre la aplicación."""
    exe = os.path.abspath(sys.executable)
    script = os.path.join(tempfile.gettempdir(), "botsc_update.cmd")
    with open(script, "w", encoding="utf-8") as f:
        f.write(
            "@echo off\r\n"
            "chcp 65001 >nul\r\n"
            f"set PID={os.getpid()}\r\n"
            ":wait\r\n"
            'tasklist /FI "PID eq %PID%" 2>nul | find "%PID%" >nul && (ping -n 2 127.0.0.1 >nul & goto wait)\r\n'
            "set N=0\r\n"
            ":move\r\n"
            f'move /y "{new_exe}" "{exe}" >nul 2>nul || (set /a N+=1 & ping -n 2 127.0.0.1 >nul & if %N% lss 30 goto move)\r\n'
            f'start "" "{exe}"\r\n'
            'del "%~f0"\r\n'
        )
    flags = 0x08000000  # CREATE_NO_WINDOW
    subprocess.Popen(["cmd", "/c", script], creationflags=flags, close_fds=True)
