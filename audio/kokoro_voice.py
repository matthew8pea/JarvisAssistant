"""Kokoro neural voice. Model files are downloaded into models/ once."""
import logging
import re
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from audio.speaker import NeuralSpeaker

_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
MODELS = Path(__file__).resolve().parent.parent / "models"
VOICES = ["bm_george", "bm_lewis", "bf_emma", "am_michael", "am_fenrir", "af_heart", "af_bella", "off"]


def _download(name: str) -> Path:
    path = MODELS / name
    if not path.is_file():
        logging.getLogger("jarvis.speaker").info("Downloading %s. This happens once.", name)
        MODELS.mkdir(exist_ok=True)
        part = path.with_suffix(".part")
        urllib.request.urlretrieve(_URL + name, part)
        part.replace(path)  # a cut-off download never looks finished
    return path


class _Voice:
    """Gives Kokoro the synthesize() shape the speaker expects."""

    def __init__(self, voice: str, speed: float) -> None:
        from kokoro_onnx import Kokoro

        self.kokoro = Kokoro(*(str(_download(name)) for name in _FILES))
        if voice not in self.kokoro.get_voices():
            raise ValueError(f"Kokoro has no voice called {voice!r}")
        self.voice, self.speed = voice, speed

    def synthesize(self, text: str, syn_config=None):
        # One sentence at a time, so speech starts sooner and Stop works.
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            samples, rate = self.kokoro.create(
                sentence, voice=self.voice, speed=self.speed,
                lang="en-gb" if self.voice.startswith("b") else "en-us")
            yield SimpleNamespace(audio_float_array=samples, sample_channels=1, sample_rate=rate)


class KokoroSpeaker(NeuralSpeaker):
    """Same playback and interrupt handling as any neural voice, with Kokoro."""

    def __init__(self, voice: str, assistant_name: str = "Jarvis", rate: int = 185) -> None:
        import threading

        import sounddevice as sd

        self._sd = sd
        self._voice = _Voice(voice, min(2.0, max(0.5, rate / 185)))
        self._settings = None
        self.assistant_name = assistant_name
        self._stop_flag = threading.Event()
        self._lock = threading.Lock()
