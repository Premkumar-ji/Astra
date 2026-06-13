"""Messaging actions."""

from __future__ import annotations

import time
import webbrowser
from dataclasses import dataclass
from difflib import get_close_matches
import os
from pathlib import Path
import subprocess
from urllib.parse import quote

import pyautogui
import pyperclip
import yaml


@dataclass(frozen=True)
class ContactMatch:
    name: str
    phone: str | None = None
    score: float = 1.0


def load_contacts(path: Path | None = None) -> dict[str, dict]:
    contacts_path = path or Path(__file__).resolve().parents[1] / "config" / "contacts.yaml"
    if not contacts_path.exists():
        return {}
    with contacts_path.open("r", encoding="utf-8") as file:
        data = yaml.safe_load(file) or {}
    contacts = data.get("contacts", data)
    if not isinstance(contacts, dict):
        return {}
    return {
        str(name): value if isinstance(value, dict) else {"phone": str(value)}
        for name, value in contacts.items()
    }


def find_contact(name: str, contacts: dict[str, dict] | None = None) -> tuple[ContactMatch | None, list[str]]:
    query = _normalize_name(name)
    if not query:
        return None, []

    contact_book = contacts if contacts is not None else load_contacts()
    normalized_names = {_normalize_name(contact_name): contact_name for contact_name in contact_book}
    if query in normalized_names:
        actual = normalized_names[query]
        details = contact_book.get(actual, {})
        return ContactMatch(name=actual, phone=_clean_phone(details.get("phone"))), []

    close = get_close_matches(query, normalized_names.keys(), n=5, cutoff=0.62)
    suggestions = [normalized_names[item] for item in close]
    if len(suggestions) == 1:
        actual = suggestions[0]
        details = contact_book.get(actual, {})
        return ContactMatch(name=actual, phone=_clean_phone(details.get("phone")), score=0.82), suggestions
    return None, suggestions


def send_whatsapp_message(contact: ContactMatch, message: str, *, wait_seconds: float = 3.0) -> None:
    content = (message or "").strip()
    if not content:
        raise ValueError("Message content cannot be empty.")
    if not contact.phone:
        raise ValueError(f"No phone number is configured for {contact.name}.")

    if _open_native_whatsapp(contact.phone, content):
        time.sleep(max(1.0, wait_seconds))
        pyautogui.press("enter")
        return

    url = f"https://web.whatsapp.com/send?phone={quote(contact.phone)}&text={quote(content)}"
    if not webbrowser.open(url):
        raise RuntimeError("WhatsApp could not be opened as an app or in the browser.")

    time.sleep(max(1.0, wait_seconds))
    pyperclip.copy(content)
    pyautogui.hotkey("ctrl", "v")
    time.sleep(0.2)
    pyautogui.press("enter")


def send_message(destination: str, message: str) -> None:
    contact, suggestions = find_contact(destination)
    if not contact:
        hint = f" Similar contacts: {', '.join(suggestions)}." if suggestions else ""
        raise ValueError(f"Could not find a contact named {destination}.{hint}")
    send_whatsapp_message(contact, message)


def _normalize_name(name: str) -> str:
    value = "".join(ch.lower() if ch.isalnum() else " " for ch in (name or ""))
    return " ".join(value.split())


def _clean_phone(phone) -> str | None:
    if phone in {None, ""}:
        return None
    value = str(phone).strip()
    cleaned = "".join(ch for ch in value if ch.isdigit() or ch == "+")
    return cleaned or None


def _open_native_whatsapp(phone: str, message: str) -> bool:
    deeplink = f"whatsapp://send?phone={quote(phone)}&text={quote(message)}"
    try:
        os.startfile(deeplink)
        return True
    except Exception:
        return False


def _native_whatsapp_available() -> bool:
    return bool(_known_whatsapp_executable() or _whatsapp_start_app_id())


def _launch_whatsapp_app() -> bool:
    executable = _known_whatsapp_executable()
    if executable:
        try:
            subprocess.Popen(str(executable), creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
            return True
        except Exception:
            pass

    app_id = _whatsapp_start_app_id()
    if app_id:
        try:
            subprocess.Popen(
                ["explorer.exe", f"shell:AppsFolder\\{app_id}"],
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            )
            return True
        except Exception:
            pass
    return False


def _known_whatsapp_executable() -> Path | None:
    candidates = []
    local_app_data = os.environ.get("LOCALAPPDATA")
    program_files = os.environ.get("ProgramFiles")
    program_files_x86 = os.environ.get("ProgramFiles(x86)")
    if local_app_data:
        candidates.append(Path(local_app_data) / "WhatsApp" / "WhatsApp.exe")
    if program_files:
        candidates.append(Path(program_files) / "WhatsApp" / "WhatsApp.exe")
    if program_files_x86:
        candidates.append(Path(program_files_x86) / "WhatsApp" / "WhatsApp.exe")

    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _whatsapp_start_app_id() -> str | None:
    try:
        completed = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-StartApps | Where-Object { $_.Name -like '*WhatsApp*' } | Select-Object -First 1 -ExpandProperty AppID",
            ],
            capture_output=True,
            text=True,
            timeout=3,
        )
    except Exception:
        return None
    if completed.returncode != 0:
        return None
    app_id = completed.stdout.strip().splitlines()
    return app_id[0].strip() if app_id else None

