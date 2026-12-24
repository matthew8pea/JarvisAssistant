"""Energy voice-activity detector.

Frame decisions are pure functions of RMS values so the endpointing rules can
be tested without a microphone. The listener owns the actual audio buffers.
"""

from dataclasses import dataclass


@dataclass
class VadConfig:
    sample_rate: int = 16000
    frame_samples: int = 1280
    silence_timeout: float = 1.5
    speech_start_timeout: float = 7.0
    max_command_seconds: float = 12.0
    min_speech_seconds: float = 0.28
    energy_multiplier: float = 3.5
    min_threshold: float = 0.015


class CommandCapture:
    """Endpoint a single spoken command from a stream of frame RMS values.

    Decisions:
    - ``continue``: keep reading
    - ``speech``: speech frame accepted
    - ``false_start``: a blip shorter than ``min_speech_seconds`` died out
    - ``endpoint``: utterance finished (silence or max length)
    - ``timeout_no_speech``: nobody spoke before the start timeout
    """

    def __init__(self, config: VadConfig) -> None:
        self.config = config
        self.noise_rms = 0.008
        self._noise_samples: list[float] = []
        self.speech_frames = 0
        self.silence_frames = 0
        self.total_frames = 0
        self.start_frame = 0
        self.started = False

    @property
    def frame_seconds(self) -> float:
        if self.config.sample_rate <= 0:
            return 0.08
        return self.config.frame_samples / self.config.sample_rate

    def threshold(self) -> float:
        adaptive = self.noise_rms * self.config.energy_multiplier
        return max(self.config.min_threshold, adaptive)

    def _push_noise(self, rms: float) -> None:
        self._noise_samples.append(rms)
        if len(self._noise_samples) > 25:
            self._noise_samples = self._noise_samples[-25:]
        ordered = sorted(self._noise_samples)
        self.noise_rms = ordered[len(ordered) // 2]

    def feed(self, rms: float, speech: "bool | None" = None) -> str:
        self.total_frames += 1
        frame_s = self.frame_seconds
        # A speech detector's answer wins; loudness is the fallback.
        is_speech = rms >= self.threshold() if speech is None else speech

        if not self.started:
            if is_speech:
                self.started = True
                self.start_frame = self.total_frames - 1
                self.speech_frames = 1
                self.silence_frames = 0
                return "speech"
            self._push_noise(rms)
            if self.total_frames * frame_s >= self.config.speech_start_timeout:
                return "timeout_no_speech"
            return "continue"

        if is_speech:
            self.speech_frames += 1
            self.silence_frames = 0
            status = "speech"
        else:
            self.silence_frames += 1
            status = "continue"

        speech_s = self.speech_frames * frame_s
        silence_s = self.silence_frames * frame_s
        total_s = (self.total_frames - self.start_frame) * frame_s

        if silence_s >= self.config.silence_timeout:
            if speech_s >= self.config.min_speech_seconds:
                return "endpoint"
            self.started = False
            self.speech_frames = 0
            self.silence_frames = 0
            return "false_start"

        if total_s >= self.config.max_command_seconds and speech_s >= self.config.min_speech_seconds:
            return "endpoint"
        return status


def rms_energy(samples) -> float:
    """RMS of a float waveform in roughly the -1..1 range."""
    try:
        import numpy as np

        array = np.asarray(samples, dtype="float32")
        if array.size == 0:
            return 0.0
        return float(np.sqrt(np.mean(array * array)))
    except Exception:
        count = len(samples)
        if count == 0:
            return 0.0
        total = 0.0
        for value in samples:
            number = float(value)
            total += number * number
        return (total / count) ** 0.5
