import logging
import queue
import threading
from abc import ABC, abstractmethod


class BaseSpeaker(ABC):
    @abstractmethod
    def speak(self, text: str) -> None:
        """Output text to the user."""
        raise NotImplementedError

    @abstractmethod
    def stop(self) -> None:
        """Interrupt active speech (used for barge-in in Step 3)."""
        raise NotImplementedError


class ConsoleSpeaker(BaseSpeaker):
    """Text speaker. Used when AUDIO_MODE=console, and as a voice-mode fallback."""

    def __init__(self, assistant_name: str = "Jarvis") -> None:
        self.assistant_name = assistant_name

    def speak(self, text: str) -> None:
        print(f"{self.assistant_name}: {text}")

    def stop(self) -> None:
        return None


class Pyttsx3Speaker(BaseSpeaker):
    """Offline Windows SAPI5 TTS.

    The engine is created and used on one worker thread. COM is initialized
    there, and ``speak`` blocks until that utterance finishes. ``stop`` only
    sets a flag the engine thread observes from the word callback, which is
    the safe way to interrupt SAPI without touching the engine from outside.
    """

    def __init__(self, assistant_name: str = "Jarvis", rate: int = 185, voice_contains: str = "") -> None:
        import pyttsx3  # fail fast if the dependency is missing

        del pyttsx3
        self.assistant_name = assistant_name
        self.rate = rate
        self.voice_contains = voice_contains
        self.logger = logging.getLogger("jarvis.speaker")
        self._queue: queue.Queue = queue.Queue()
        self._stop_flag = threading.Event()
        self._ready = threading.Event()
        self._init_error: Exception | None = None
        self._engine = None
        self._thread = threading.Thread(target=self._loop, name="jarvis-tts", daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout=15):
            raise RuntimeError("pyttsx3 did not start within 15 seconds.")
        if self._init_error is not None:
            raise RuntimeError(f"pyttsx3 failed to start: {self._init_error}")

    def _loop(self) -> None:
        try:
            try:
                import pythoncom

                pythoncom.CoInitialize()
            except Exception:
                pass
            engine = self._new_engine()
            self._engine = engine
        except Exception as exc:
            self._init_error = exc
            self._ready.set()
            return

        self._ready.set()
        while True:
            item = self._queue.get()
            if item is None:
                break
            text, done = item
            try:
                if not self._stop_flag.is_set():
                    engine.say(text)
                    engine.runAndWait()
            except Exception:
                self.logger.exception("Speech failed. Recreating the TTS engine.")
                engine = self._recreate(engine)
            finally:
                self._stop_flag.clear()
                done.set()
        try:
            engine.stop()
        except Exception:
            pass

    def _new_engine(self):
        import sys

        import pyttsx3

        driver = "sapi5" if sys.platform == "win32" else None
        engine = pyttsx3.init(driver) if driver else pyttsx3.init()
        engine.setProperty("rate", int(self.rate))
        self._apply_voice(engine)
        try:
            engine.connect("started-word", self._on_word)
        except Exception:
            self.logger.debug("TTS word callback is unavailable.", exc_info=True)
        return engine

    def _recreate(self, engine):
        try:
            engine = self._new_engine()
            self._engine = engine
        except Exception:
            self.logger.exception("Could not recreate the TTS engine.")
        return engine

    def _apply_voice(self, engine) -> None:
        voices = list(engine.getProperty("voices") or [])
        hint = self.voice_contains.lower()
        if hint:
            for voice in voices:
                blob = f"{getattr(voice, 'name', '')} {getattr(voice, 'id', '')}".lower()
                if hint in blob:
                    engine.setProperty("voice", voice.id)
                    return
            self.logger.warning("TTS voice %r was not found. Using the default voice.", self.voice_contains)
            return
        for token in ("david", "zira", "hazel", "george"):
            for voice in voices:
                blob = f"{getattr(voice, 'name', '')} {getattr(voice, 'id', '')}".lower()
                if token in blob:
                    engine.setProperty("voice", voice.id)
                    return

    def _on_word(self, *_args) -> None:
        if self._stop_flag.is_set() and self._engine is not None:
            try:
                self._engine.stop()
            except Exception:
                self.logger.debug("TTS stop request failed.", exc_info=True)

    def speak(self, text: str) -> None:
        cleaned = " ".join((text or "").split())
        if not cleaned:
            return
        print(f"{self.assistant_name}: {cleaned}", flush=True)
        done = threading.Event()
        self._stop_flag.clear()
        self._queue.put((cleaned, done))
        done.wait()

    def stop(self) -> None:
        # Let the SAPI callback stop the engine on its owning worker thread.
        # Calling engine.stop() from the main thread is not thread-safe.
        self._stop_flag.set()
