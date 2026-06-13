"""Experimental guarded WhatsApp last-message deletion helper.

This tool is intentionally separate from the main assistant flow. It does not
change the parser, memory, or existing WhatsApp send workflow.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import webbrowser
from pathlib import Path
from urllib.parse import quote

import pyautogui

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from actions import messaging  # noqa: E402


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Open a WhatsApp chat and cautiously assist deleting the last sent message.",
    )
    parser.add_argument("recipient", help="Contact name from config/contacts.yaml")
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Enable guarded UI clicks after opening the chat. Default is dry-run.",
    )
    parser.add_argument(
        "--wait",
        type=float,
        default=4.0,
        help="Seconds to wait after opening WhatsApp before guided steps.",
    )
    return parser


def open_whatsapp_chat(contact: messaging.ContactMatch) -> str:
    if not contact.phone:
        raise ValueError(f"No phone number is configured for {contact.name}.")

    native_url = f"whatsapp://send?phone={quote(contact.phone)}"
    try:
        os.startfile(native_url)
        return "native"
    except Exception:
        web_url = f"https://web.whatsapp.com/send?phone={quote(contact.phone)}"
        if not webbrowser.open(web_url):
            raise RuntimeError("Could not open WhatsApp app or WhatsApp Web.")
        return "web"


def guarded_delete_attempt(contact_name: str, wait_seconds: float) -> None:
    print()
    print(f"Opened chat for: {contact_name}")
    print("Before continuing, visually confirm this is the correct WhatsApp chat.")
    print("Move your mouse over the last outgoing message you want to delete.")
    print("Do not continue if the pointer is over the wrong message.")
    confirmation = input("Type DELETE to right-click at the current mouse position: ").strip()
    if confirmation != "DELETE":
        print("Cancelled before touching the message.")
        return

    time.sleep(max(0.0, wait_seconds))
    pyautogui.rightClick()
    print()
    print("Context menu opened at the current mouse position.")
    print("Because WhatsApp menus vary, choose Delete manually from the menu.")
    print("Then choose 'Delete for me' or 'Delete for everyone' yourself.")
    print("This helper stops here to avoid deleting the wrong message.")


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    contact, suggestions = messaging.find_contact(args.recipient)
    if not contact:
        hint = f" Similar contacts: {', '.join(suggestions)}." if suggestions else ""
        print(f"Could not find a WhatsApp contact named '{args.recipient}'.{hint}")
        return 1

    mode = open_whatsapp_chat(contact)
    print(f"WhatsApp opened using {mode} route for {contact.name}.")

    if not args.execute:
        print()
        print("Dry-run only. No delete action was attempted.")
        print("Run again with --execute for a guarded right-click helper.")
        return 0

    guarded_delete_attempt(contact.name, args.wait)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
