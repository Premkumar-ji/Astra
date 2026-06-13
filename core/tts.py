"""Text-to-speech helpers."""

from __future__ import annotations

from queue import Empty, Queue
from threading import Event, Lock, Thread
from typing import Optional


class TextToSpeech:
    def __init__(
        self,
        engine: str = "pyttsx3",
        language: str = "en-US",
        enabled: bool = True,
    ):
        self.engine = engine
        self.language = language
        self.enabled = enabled
        self._voice = None
        self._queue: "Queue[Optional[str]]" = Queue()
        self._stop_event = Event()
        self._worker: Optional[Thread] = None
        self._lock = Lock()

    def _get_voice(self):
        if self._voice is not None:
            return self._voice

        if self.engine.lower() in {"none", "off", "disabled"}:
            self.enabled = False
            return None

        try:
            import pyttsx3
        except ImportError:
            self.enabled = False
            return None

        self._voice = pyttsx3.init()
        return self._voice

    def _ensure_worker(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        self._worker = Thread(target=self._speak_worker, name="tts-worker", daemon=True)
        self._worker.start()

    def _speak_worker(self) -> None:
        while not self._stop_event.is_set():
            try:
                message = self._queue.get(timeout=0.1)
            except Empty:
                continue

            if message is None:
                self._queue.task_done()
                break

            voice = self._get_voice()
            if not self.enabled or voice is None:
                print(message)
                self._queue.task_done()
                continue

            try:
                with self._lock:
                    voice.say(message)
                    voice.runAndWait()
            except Exception:
                # Fall back to stdout on TTS runtime issues.
                print(message)
            finally:
                self._queue.task_done()

    def speak(self, text: str) -> None:
        """Queue speech in a background worker; print if TTS unavailable."""
        message = (text or "").strip()
        if not message:
            return

        if self.engine.lower() in {"none", "off", "disabled"}:
            self.enabled = False
            print(message)
            return

        self._ensure_worker()
        self._queue.put(message)

    def stop(self) -> None:
        """Best-effort stop of current speech and queued messages."""
        while True:
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except Empty:
                break

        voice = self._get_voice()
        if voice is None:
            return

        try:
            with self._lock:
                voice.stop()
        except Exception:
            return

    def shutdown(self) -> None:
        """Shutdown worker thread cleanly."""
        self._stop_event.set()
        self._queue.put(None)
        if self._worker and self._worker.is_alive():
            self._worker.join(timeout=1.0)

