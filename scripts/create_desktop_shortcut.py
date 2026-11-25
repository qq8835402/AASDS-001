"""Create the current user's local desktop shortcut without third-party modules."""
from __future__ import annotations

import base64
import ctypes
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def create_shortcut() -> Path:
    if os.name != "nt":
        raise RuntimeError("桌面快捷方式仅支持 Windows")
    pythonw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    script = ROOT / "scripts" / "web_commander.py"
    if not pythonw.is_file() or not script.is_file():
        raise FileNotFoundError("项目虚拟环境或网页控制台不存在")
    desktop = ctypes.create_unicode_buffer(32768)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0, None, 0, desktop) != 0:
        raise OSError("无法获取当前用户桌面路径")
    shortcut = Path(desktop.value) / "AASDS内容出版指挥官.lnk"
    if shortcut.exists():
        raise FileExistsError(f"快捷方式已存在，不会覆盖：{shortcut}")
    def ps_literal(value: str) -> str:
        return "'" + value.replace("'", "''") + "'"
    command = (
        "$ErrorActionPreference='Stop'; "
        f"$path={ps_literal(str(shortcut))}; "
        "if (Test-Path -LiteralPath $path) { throw 'Shortcut already exists' }; "
        "$shell=New-Object -ComObject WScript.Shell; $link=$shell.CreateShortcut($path); "
        f"$link.TargetPath={ps_literal(str(pythonw))}; "
        f"$link.Arguments={ps_literal(chr(34) + str(script) + chr(34))}; "
        f"$link.WorkingDirectory={ps_literal(str(ROOT))}; "
        "$link.Description='AASDS local publishing console'; $link.Save()"
    )
    encoded = base64.b64encode(command.encode("utf-16le")).decode("ascii")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                            capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode or not shortcut.is_file():
        raise RuntimeError("创建快捷方式失败：" + result.stderr.decode("utf-8", errors="replace"))
    return shortcut


if __name__ == "__main__":
    print(create_shortcut())