"""Silero speech detection, using the model that ships with faster-whisper."""

import numpy as np

_WINDOW = 512  # samples per Silero decision at 16 kHz
_HISTORY = _WINDOW * 16  # about half a second of context


class SileroDetector:
    def __init__(self, threshold: float = 0.5) -> None:
        from faster_whisper.vad import get_vad_model

        self._model = get_vad_model()
        self.threshold = threshold
        self.reset()

    def reset(self) -> None:
        self._audio = np.zeros(_HISTORY, dtype=np.float32)

    def is_speech(self, frame_16k) -> bool:
        frame = np.asarray(frame_16k, dtype=np.float32).reshape(-1)
        self._audio = np.concatenate([self._audio, frame])[-_HISTORY:]
        scores = np.asarray(self._model(self._audio)).reshape(-1)
        newest = max(1, len(frame) // _WINDOW)
        return bool(scores[-newest:].max() >= self.threshold)
