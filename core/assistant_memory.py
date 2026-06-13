"""Persistent lightweight memory for assistant state and task history."""

from __future__ import annotations

import json
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock


class AssistantMemory:
    SCHEMA_VERSION = 3

    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        self.data = self._load_validated()

    def _default_data(self) -> dict:
        return {
            "schema_version": self.SCHEMA_VERSION,
            "next_sequence_id": 1,
            "media_state": {
                "is_playing": False,
                "is_paused": False,
                "last_source": None,
                "last_detected_at": None,
                "confidence": "low",
            },
            "current_work_task": None,
            "pending_whatsapp_message": None,
            "task_list": [],
            "command_history": [],
        }

    def _load_validated(self) -> dict:
        loaded = self._load_raw()
        if loaded is None:
            return self._default_data()
        if not self._is_valid_data(loaded):
            self._backup_corrupt_file()
            return self._default_data()
        migrated = self._migrate_if_needed(loaded)
        if not self._is_valid_data(migrated):
            self._backup_corrupt_file()
            return self._default_data()
        return migrated

    def _load_raw(self) -> dict | None:
        if not self.path.exists():
            return None
        try:
            with self.path.open("r", encoding="utf-8") as file:
                return json.load(file)
        except Exception:
            return None

    def _is_valid_data(self, data: dict) -> bool:
        if not isinstance(data, dict):
            return False
        if not isinstance(data.get("schema_version"), int):
            return False
        if not isinstance(data.get("next_sequence_id"), int):
            return False
        media_state = data.get("media_state")
        if not isinstance(media_state, dict):
            return False
        if not isinstance(media_state.get("is_playing"), bool):
            return False
        if not isinstance(media_state.get("is_paused"), bool):
            return False
        if not isinstance(data.get("task_list"), list):
            return False
        if not isinstance(data.get("command_history"), list):
            return False
        pending = data.get("pending_whatsapp_message")
        if pending is not None and not isinstance(pending, dict):
            return False
        return True

    def _migrate_if_needed(self, data: dict) -> dict:
        current = dict(data)
        if current.get("schema_version") == self.SCHEMA_VERSION:
            return current
        # v1 -> v2 migration
        migrated = self._default_data()
        old_media = current.get("media_state", {}) if isinstance(current.get("media_state"), dict) else {}
        migrated["media_state"]["is_playing"] = bool(old_media.get("is_playing", False))
        migrated["media_state"]["is_paused"] = bool(old_media.get("is_paused", False))
        migrated["media_state"]["last_source"] = old_media.get("last_source")
        migrated["current_work_task"] = current.get("current_work_task")
        migrated["pending_whatsapp_message"] = current.get("pending_whatsapp_message")
        migrated["task_list"] = list(current.get("task_list", []))[-100:]
        migrated["command_history"] = list(current.get("command_history", []))[-200:]
        migrated["next_sequence_id"] = max(
            1,
            len(migrated["command_history"]) + 1,
        )
        return migrated

    def _backup_corrupt_file(self) -> None:
        if not self.path.exists():
            return
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = self.path.with_suffix(f".corrupt.{stamp}.json")
        try:
            self.path.replace(backup)
        except Exception:
            return

    def save(self) -> None:
        with self._lock:
            fd, tmp_path = tempfile.mkstemp(
                prefix=self.path.stem + ".",
                suffix=".tmp",
                dir=str(self.path.parent),
            )
            try:
                try:
                    # Close low-level descriptor immediately; we reopen via Path.
                    import os

                    os.close(fd)
                except Exception:
                    pass
                with Path(tmp_path).open("w", encoding="utf-8") as file:
                    json.dump(self.data, file, ensure_ascii=True, indent=2)
                Path(tmp_path).replace(self.path)
            finally:
                try:
                    Path(tmp_path).unlink(missing_ok=True)
                except Exception:
                    pass

    def media_state(self) -> dict:
        with self._lock:
            state = self.data.setdefault("media_state", self._default_data()["media_state"])
            return dict(state)

    def set_media_state(
        self,
        *,
        is_playing: bool,
        is_paused: bool,
        last_source: str | None = None,
        confidence: str | None = None,
    ) -> None:
        with self._lock:
            state = self.data.setdefault("media_state", self._default_data()["media_state"])
            state["is_playing"] = bool(is_playing)
            state["is_paused"] = bool(is_paused)
            if last_source is not None:
                state["last_source"] = last_source
            if confidence is not None:
                state["confidence"] = confidence
            state["last_detected_at"] = datetime.now(timezone.utc).isoformat()
            self.save()

    def reconcile_media_state(self, detection: dict) -> dict:
        with self._lock:
            state = self.data.setdefault("media_state", self._default_data()["media_state"])
            if detection.get("is_playing"):
                state["is_playing"] = True
                state["is_paused"] = False
                if detection.get("source"):
                    state["last_source"] = detection.get("source")
                state["confidence"] = detection.get("confidence", "medium")
            elif detection.get("observed"):
                state["is_playing"] = False
                state["is_paused"] = True
                state["confidence"] = detection.get("confidence", "medium")
            state["last_detected_at"] = datetime.now(timezone.utc).isoformat()
            self.save()
            return dict(state)

    def record_task(self, command: str, intent: str, status: str, message: str) -> None:
        with self._lock:
            sequence_id = int(self.data.get("next_sequence_id", 1))
            self.data["next_sequence_id"] = sequence_id + 1
            entry = {
                "id": sequence_id,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "command": self._sanitize_text(command),
                "intent": intent,
                "status": status,
                "message": self._sanitize_text(message),
            }
            tasks = self.data.setdefault("task_list", [])
            tasks.append(entry)
            self.data["task_list"] = tasks[-100:]
            self.data["current_work_task"] = entry

            history = self.data.setdefault("command_history", [])
            history.append(entry)
            self.data["command_history"] = history[-200:]
            self.save()

    def get_pending_whatsapp_message(self) -> dict | None:
        with self._lock:
            pending = self.data.get("pending_whatsapp_message")
            return dict(pending) if isinstance(pending, dict) else None

    def set_pending_whatsapp_message(self, pending: dict) -> None:
        with self._lock:
            self.data["pending_whatsapp_message"] = dict(pending)
            self.save()

    def clear_pending_whatsapp_message(self) -> None:
        with self._lock:
            self.data["pending_whatsapp_message"] = None
            self.save()

    def get_current_work_task(self) -> dict | None:
        with self._lock:
            task = self.data.get("current_work_task")
            return dict(task) if isinstance(task, dict) else None

    def get_task_list(self, limit: int = 20) -> list[dict]:
        with self._lock:
            tasks = self.data.get("task_list", [])
            return [dict(item) for item in tasks[-max(1, int(limit)) :]]

    def get_command_history(self, limit: int = 50) -> list[dict]:
        with self._lock:
            history = self.data.get("command_history", [])
            return [dict(item) for item in history[-max(1, int(limit)) :]]

    def last_success_for_intent(self, intent: str) -> dict | None:
        with self._lock:
            for entry in reversed(self.data.get("command_history", [])):
                if entry.get("intent") == intent and entry.get("status") == "ok":
                    return dict(entry)
        return None

    def last_failure(self) -> dict | None:
        with self._lock:
            for entry in reversed(self.data.get("command_history", [])):
                if entry.get("status") == "failed":
                    return dict(entry)
        return None

    def _sanitize_text(self, text: str) -> str:
        value = (text or "").strip()
        # Redact token-like long secrets.
        value = re.sub(r"\b[a-z0-9_\-]{24,}\b", "[redacted]", value, flags=re.IGNORECASE)
        value = re.sub(r"(?i)(password|token|secret)\s*[:=]\s*\S+", r"\1=[redacted]", value)
        return value
