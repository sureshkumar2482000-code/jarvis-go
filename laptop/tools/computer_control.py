"""Windows UI Automation & Computer Control with safety gates for JARVIS 10.0."""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List

from config import is_emergency_stopped, load_config
from tools.logger import decision_logger


class ComputerController:
    def __init__(self, cfg: Dict[str, Any] | None = None) -> None:
        self.cfg = cfg or load_config()
        self.safety = self.cfg.get("safety", {})

    def _check_safety(self, action_name: str, confirmed: bool, high_stakes: bool = True) -> Dict[str, Any] | None:
        if is_emergency_stopped(self.cfg):
            res = {
                "ok": False,
                "blocked": True,
                "reason": "Emergency STOP.flag is active. Resume JARVIS before running computer actions.",
            }
            decision_logger.log("computer_control", action_name, "BLOCKED_EMERGENCY_STOP", res)
            return res
        if high_stakes and self.safety.get("require_confirmation_for_high_stakes", True) and not confirmed:
            res = {
                "ok": False,
                "blocked": True,
                "requires_confirmation": True,
                "reason": f"High-stakes action '{action_name}' requires explicit user confirmation.",
            }
            decision_logger.log("computer_control", action_name, "NEEDS_CONFIRMATION", res)
            return res
        return None

    def get_screen_info(self) -> Dict[str, Any]:
        try:
            import pyautogui  # type: ignore

            size = pyautogui.size()
            pos = pyautogui.position()
            return {
                "ok": True,
                "backend": "pyautogui",
                "width": int(size.width),
                "height": int(size.height),
                "mouse_x": int(pos.x),
                "mouse_y": int(pos.y),
            }
        except Exception as exc:
            return {"ok": False, "backend": "pyautogui", "error": str(exc)}

    def list_open_windows(self, limit: int = 15) -> Dict[str, Any]:
        if platform.system() != "Windows":
            return {"ok": False, "backend": "non-windows", "windows": [], "note": "Windows UI Automation runs on Windows."}

        # Prefer pywinauto UIA backend
        try:
            from pywinauto import Desktop  # type: ignore

            desktop = Desktop(backend="uia")
            titles: List[str] = []
            for win in desktop.windows():
                try:
                    title = (win.window_text() or "").strip()
                    if title and title not in titles:
                        titles.append(title)
                    if len(titles) >= limit:
                        break
                except Exception:
                    continue
            return {"ok": True, "backend": "pywinauto-uia", "count": len(titles), "windows": titles}
        except Exception as uia_exc:
            # Fallback to Win32 EnumWindows via ctypes
            try:
                import ctypes

                user32 = ctypes.windll.user32
                titles = []

                @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
                def enum_proc(hwnd, _lparam):
                    if user32.IsWindowVisible(hwnd):
                        length = user32.GetWindowTextLengthW(hwnd)
                        if length > 0:
                            buf = ctypes.create_unicode_buffer(length + 1)
                            user32.GetWindowTextW(hwnd, buf, length + 1)
                            t = buf.value.strip()
                            if t and t not in titles:
                                titles.append(t)
                    return len(titles) < limit

                user32.EnumWindows(enum_proc, 0)
                return {
                    "ok": True,
                    "backend": "win32-ctypes-fallback",
                    "uia_note": str(uia_exc),
                    "count": len(titles),
                    "windows": titles,
                }
            except Exception as exc:
                return {"ok": False, "backend": "failed", "error": str(exc), "windows": []}

    def get_active_window(self) -> str:
        if platform.system() != "Windows":
            return "N/A (non-Windows)"
        try:
            import ctypes

            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            length = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            return buf.value.strip() or "(untitled)"
        except Exception:
            return "(unknown)"

    def snapshot(self) -> Dict[str, Any]:
        """Safe, read-only snapshot of the current desktop state."""
        screen = self.get_screen_info()
        windows = self.list_open_windows(limit=12)
        active = self.get_active_window()
        snap = {
            "ok": bool(screen.get("ok") or windows.get("ok")),
            "active_window": active,
            "screen": screen,
            "windows": windows,
        }
        decision_logger.log("computer_control", "snapshot", "OK" if snap["ok"] else "PARTIAL", {"active_window": active, "window_count": windows.get("count", 0)})
        return snap

    def launch_app(self, app_name: str, confirmed: bool = False) -> Dict[str, Any]:
        blocked = self._check_safety(f"launch_app:{app_name}", confirmed=confirmed, high_stakes=True)
        if blocked:
            return blocked
        allowed = [a.lower() for a in self.safety.get("allowed_apps", [])]
        if app_name.lower() not in allowed:
            res = {"ok": False, "blocked": True, "reason": f"App '{app_name}' is not in safety.allowed_apps."}
            decision_logger.log("computer_control", "launch_app", "BLOCKED_ALLOWLIST", res)
            return res
        try:
            subprocess.Popen([app_name], shell=False)
            res = {"ok": True, "launched": app_name}
            decision_logger.log("computer_control", "launch_app", "EXECUTED", res)
            return res
        except Exception as exc:
            res = {"ok": False, "error": str(exc)}
            decision_logger.log("computer_control", "launch_app", "ERROR", res)
            return res

    def organize_folder_preview(self, folder_path: str) -> Dict[str, Any]:
        """Read-only preview of how files in a folder would be grouped by extension."""
        p = Path(folder_path)
        if not p.exists() or not p.is_dir():
            return {"ok": False, "error": f"Folder not found: {folder_path}"}
        plan: Dict[str, List[str]] = {}
        for item in p.iterdir():
            if item.is_file():
                ext = item.suffix.lower().lstrip(".") or "other"
                plan.setdefault(ext, []).append(item.name)
        return {"ok": True, "folder": str(p), "file_count": sum(len(v) for v in plan.values()), "plan": plan}

    def organize_folder(self, folder_path: str, confirmed: bool = False) -> Dict[str, Any]:
        blocked = self._check_safety(f"organize_folder:{folder_path}", confirmed=confirmed, high_stakes=True)
        if blocked:
            return blocked
        preview = self.organize_folder_preview(folder_path)
        if not preview.get("ok"):
            return preview
        moved = 0
        base = Path(folder_path)
        for ext, names in preview["plan"].items():
            dest_dir = base / ext.upper()
            dest_dir.mkdir(exist_ok=True)
            for name in names:
                src = base / name
                dst = dest_dir / name
                if src.exists() and not dst.exists():
                    shutil.move(str(src), str(dst))
                    moved += 1
        res = {"ok": True, "folder": str(base), "moved_files": moved}
        decision_logger.log("computer_control", "organize_folder", "EXECUTED", res)
        return res

    def type_text(self, text: str, confirmed: bool = False) -> Dict[str, Any]:
        blocked = self._check_safety("type_text", confirmed=confirmed, high_stakes=True)
        if blocked:
            return blocked
        try:
            import pyautogui  # type: ignore

            pyautogui.FAILSAFE = True
            pyautogui.write(text, interval=0.02)
            res = {"ok": True, "chars_typed": len(text)}
            decision_logger.log("computer_control", "type_text", "EXECUTED", res)
            return res
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def click_at(self, x: int, y: int, confirmed: bool = False) -> Dict[str, Any]:
        blocked = self._check_safety(f"click_at:{x},{y}", confirmed=confirmed, high_stakes=True)
        if blocked:
            return blocked
        try:
            import pyautogui  # type: ignore

            pyautogui.FAILSAFE = True
            pyautogui.click(x=x, y=y)
            res = {"ok": True, "x": x, "y": y}
            decision_logger.log("computer_control", "click_at", "EXECUTED", res)
            return res
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
