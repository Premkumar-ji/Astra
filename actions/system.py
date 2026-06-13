"""Windows app, window, and screenshot actions."""

from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from utils.hotkey_helpers import press_hotkey, press_key, wait, write_text


def _get_endpoint_volume():
    try:
        from ctypes import POINTER, cast

        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    except ImportError as exc:
        raise RuntimeError(
            "Volume scalar control needs 'pycaw' and 'comtypes'. "
            "Install them with: pip install -r requirements.txt"
        ) from exc

    devices = AudioUtilities.GetSpeakers()
    if hasattr(devices, "Activate"):
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return cast(interface, POINTER(IAudioEndpointVolume))

    endpoint = getattr(devices, "EndpointVolume", None)
    if endpoint is None:
        raise RuntimeError("Could not access Windows audio endpoint volume.")
    return endpoint


def detect_media_playback() -> dict:
    """Best-effort detection of active media playback sessions."""
    try:
        from pycaw.pycaw import AudioUtilities
    except ImportError:
        return {"observed": False, "is_playing": False, "source": None, "confidence": "low"}

    try:
        sessions = AudioUtilities.GetAllSessions()
    except Exception:
        return {"observed": False, "is_playing": False, "source": None, "confidence": "low"}

    media_processes = {"chrome.exe", "msedge.exe", "spotify.exe", "vlc.exe", "wmplayer.exe"}
    observed_source = None
    for session in sessions:
        process = session.Process
        if process is None:
            continue
        process_name = process.name().lower()
        if process_name not in media_processes:
            continue
        observed_source = process_name.replace(".exe", "")
        # In pycaw, session.State == 1 usually indicates an active audio session.
        if int(getattr(session, "State", 0)) == 1:
            return {
                "observed": True,
                "is_playing": True,
                "source": observed_source,
                "confidence": "high",
            }

    if observed_source:
        return {
            "observed": True,
            "is_playing": False,
            "source": observed_source,
            "confidence": "medium",
        }

    return {"observed": False, "is_playing": False, "source": None, "confidence": "low"}


def _pyautogui():
    try:
        import pyautogui
    except ImportError as exc:
        raise RuntimeError(
            "Screenshots and window hotkeys need the 'pyautogui' package. "
            "Install it with: pip install -r requirements.txt"
        ) from exc
    return pyautogui


def _pygetwindow():
    try:
        import pygetwindow as gw
    except ImportError as exc:
        raise RuntimeError(
            "Window title actions need the 'pygetwindow' package. "
            "Install it with: pip install -r requirements.txt"
        ) from exc
    return gw


def launch_app(name: str, saved_apps: dict[str, str] | None = None) -> str:
    app_name = (name or "").strip()
    if not app_name:
        raise ValueError("App name cannot be empty.")

    apps = {key.lower(): value for key, value in (saved_apps or {}).items()}
    command = apps.get(app_name.lower())
    launch_errors: list[str] = []

    # Try saved app configuration
    if command:
        try:
            path = Path(command).expanduser()
            if path.exists():
                # It's a file path, use os.startfile
                os.startfile(str(path))
                return command
            else:
                # It's a command, try to execute it
                subprocess.Popen(command, shell=True, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
                return command
        except Exception as exc:
            launch_errors.append(f"saved-app launch failed: {exc}")

    # Try to find executable in PATH
    executable = shutil.which(app_name)
    if executable:
        try:
            subprocess.Popen(executable, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
            return executable
        except Exception as exc:
            launch_errors.append(f"PATH launch failed: {exc}")

    # Try direct executable with .exe extension
    executable_with_ext = shutil.which(app_name + ".exe")
    if executable_with_ext:
        try:
            subprocess.Popen(executable_with_ext, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
            return executable_with_ext
        except Exception as exc:
            launch_errors.append(f"PATH .exe launch failed: {exc}")

    # Fallback: Use Windows Start menu search
    try:
        press_key("win")
        wait(0.3)
        write_text(app_name)
        wait(0.3)
        press_key("enter")
        return app_name
    except Exception as exc:
        details = f" (previous attempts: {'; '.join(launch_errors)})" if launch_errors else ""
        raise RuntimeError(f"Could not launch app '{name}': {exc}{details}") from exc


def _matching_windows(title: str):
    query = (title or "").strip()
    if not query:
        raise ValueError("Window title cannot be empty.")
    return _pygetwindow().getWindowsWithTitle(query)


def close_window_by_title(title: str) -> int:
    windows = _matching_windows(title)
    for window in windows:
        window.close()
    return len(windows)


def close_active_window() -> None:
    active_window().close()


def close_app(name: str, saved_apps: dict[str, str] | None = None) -> int:
    app_name = (name or "").strip().lower()
    if not app_name:
        return 0

    apps = {key.lower(): value for key, value in (saved_apps or {}).items()}
    candidates = [app_name]
    target_cmd = apps.get(app_name)
    if target_cmd:
        candidates.extend(
            alias
            for alias, cmd in apps.items()
            if cmd == target_cmd and alias not in candidates
        )

    closed = 0
    for candidate in candidates:
        try:
            windows = _matching_windows(candidate)
        except Exception:
            windows = []
        for window in windows:
            try:
                window.close()
                closed += 1
            except Exception:
                continue
    if closed:
        return closed

    process_map = {
        "vs code": "Code.exe",
        "visual studio code": "Code.exe",
        "chrome": "chrome.exe",
        "edge": "msedge.exe",
        "spotify": "Spotify.exe",
        "notepad": "notepad.exe",
    }
    process = process_map.get(app_name)
    if process:
        completed = subprocess.run(
            f'taskkill /IM "{process}" /F',
            shell=True,
            capture_output=True,
            text=True,
        )
        if completed.returncode == 0:
            return 1
    return 0


def switch_to_app(title: str, saved_apps: dict[str, str] | None = None) -> str:
    windows = _matching_windows(title)
    if windows:
        window = windows[0]
        if window.isMinimized:
            window.restore()
        window.activate()
        return title

    return launch_app(title, saved_apps=saved_apps)


def active_window():
    window = _pygetwindow().getActiveWindow()
    if window is None:
        raise RuntimeError("No active window found.")
    return window


def minimize_active_window() -> None:
    active_window().minimize()


def maximize_active_window() -> None:
    active_window().maximize()


def restore_active_window() -> None:
    active_window().restore()


def snap_active_window(position: str) -> str:
    target = (position or "").strip().lower().replace("-", " ")
    if target not in {
        "left",
        "right",
        "top left",
        "top right",
        "bottom left",
        "bottom right",
    }:
        raise ValueError(f"Unsupported snap position: {position}")

    if "left" in target:
        press_hotkey("win+left")
    else:
        press_hotkey("win+right")

    wait(0.15)
    if "top" in target:
        press_hotkey("win+up")
    elif "bottom" in target:
        press_hotkey("win+down")

    return target


def cycle_windows() -> None:
    press_hotkey("alt+tab")


def set_volume_scalar(level: float) -> float:
    """Set master volume using a 0.0-1.0 scalar."""
    target = max(0.0, min(1.0, float(level)))
    endpoint = _get_endpoint_volume()
    endpoint.SetMasterVolumeLevelScalar(target, None)
    return target


def adjust_volume(direction: str, step: float = 0.10) -> float:
    """Adjust master volume by step and return resulting scalar."""
    direction_value = (direction or "").strip().lower()
    if direction_value not in {"up", "down"}:
        raise ValueError(f"Unsupported volume direction: {direction}")

    step_value = max(0.0, min(1.0, float(step)))
    endpoint = _get_endpoint_volume()
    current = float(endpoint.GetMasterVolumeLevelScalar())
    updated = current + step_value if direction_value == "up" else current - step_value
    updated = max(0.0, min(1.0, updated))
    endpoint.SetMasterVolumeLevelScalar(updated, None)
    return updated


def set_brightness(percent: int) -> int:
    """Set brightness in 0-100 range."""
    value = max(0, min(100, int(percent)))
    try:
        import screen_brightness_control as sbc
    except ImportError as exc:
        raise RuntimeError(
            "Brightness control needs 'screen_brightness_control'. "
            "Install it with: pip install -r requirements.txt"
        ) from exc

    try:
        sbc.set_brightness(value)
        return value
    except Exception as exc:
        raise RuntimeError(f"Could not set brightness to {value}: {exc}") from exc


def adjust_brightness(direction: str, step: float = 0.10) -> int:
    """Adjust brightness up/down using a decimal step."""
    direction_value = (direction or "").strip().lower()
    if direction_value not in {"up", "down"}:
        raise ValueError(f"Unsupported brightness direction: {direction}")

    try:
        import screen_brightness_control as sbc
    except ImportError as exc:
        raise RuntimeError(
            "Brightness control needs 'screen_brightness_control'. "
            "Install it with: pip install -r requirements.txt"
        ) from exc

    try:
        current = int(sbc.get_brightness(display=0)[0])
        delta = int(round(max(0.0, min(1.0, float(step))) * 100))
        updated = current + delta if direction_value == "up" else current - delta
        updated = max(0, min(100, updated))
        sbc.set_brightness(updated)
        return updated
    except Exception as exc:
        raise RuntimeError(f"Could not adjust brightness: {exc}") from exc


def split_active_window(direction: str) -> str:
    """Split active window to left or right half."""
    direction_value = (direction or "").strip().lower()
    if direction_value not in {"left", "right"}:
        raise ValueError(f"Unsupported split direction: {direction}")

    window = active_window()
    pyautogui = _pyautogui()
    screen_width, screen_height = pyautogui.size()
    half_width = int(screen_width / 2)

    try:
        if direction_value == "left":
            window.moveTo(0, 0)
            window.resizeTo(half_width, screen_height)
        else:
            window.moveTo(half_width, 0)
            window.resizeTo(half_width, screen_height)
        return direction_value
    except Exception:
        # Fallback to Win snapping hotkeys if direct resize/move fails.
        if direction_value == "left":
            press_hotkey("win+left")
        else:
            press_hotkey("win+right")
        return direction_value


def system_control(action: str) -> str:
    """Run supported system-level controls."""
    op = (action or "").strip().lower()
    if op in {"sleep", "sleep pc"}:
        subprocess.Popen("rundll32.exe powrprof.dll,SetSuspendState Sleep", shell=True)
        return "sleep"
    if op in {"lock", "lock pc"}:
        subprocess.Popen("rundll32.exe user32.dll,LockWorkStation", shell=True)
        return "lock"
    if op in {"restart", "reboot"}:
        subprocess.Popen("shutdown /r /t 1", shell=True)
        return "restart"
    if op in {"shutdown", "power off"}:
        subprocess.Popen("shutdown /s /t 1", shell=True)
        return "shutdown"
    raise ValueError(f"Unsupported system control action: {action}")


def _screenshot_dir(directory: str | None = None) -> Path:
    folder = Path(directory or "~/Pictures/JarvisScreenshots").expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def take_screenshot(mode: str = "full", directory: str | None = None) -> Path:
    screenshot_mode = (mode or "full").strip().lower()
    folder = _screenshot_dir(directory)
    path = folder / f"screenshot-{screenshot_mode}-{datetime.now():%Y%m%d-%H%M%S}.png"
    pyautogui = _pyautogui()

    if screenshot_mode in {"full", "screen"}:
        image = pyautogui.screenshot()
        image.save(path)
        return path

    if screenshot_mode in {"active", "active window", "window"}:
        window = active_window()
        region = (window.left, window.top, window.width, window.height)
        image = pyautogui.screenshot(region=region)
        image.save(path)
        return path

    if screenshot_mode in {"selected", "selection", "area", "selected area"}:
        return take_selected_area_screenshot(path)

    raise ValueError(f"Unsupported screenshot mode: {mode}")


def take_selected_area_screenshot(path: Path) -> Path:
    try:
        from PIL import ImageGrab
    except ImportError as exc:
        raise RuntimeError(
            "Selected-area screenshots need Pillow. "
            "Install it with: pip install -r requirements.txt"
        ) from exc

    press_hotkey("win+shift+s")
    for _ in range(30):
        wait(1)
        image = ImageGrab.grabclipboard()
        if image is not None:
            image.save(path)
            return path

    raise RuntimeError("No selected screenshot appeared on the clipboard.")


def shutdown() -> None:
    raise RuntimeError("Shutdown is intentionally not voice-enabled in this scaffold.")

