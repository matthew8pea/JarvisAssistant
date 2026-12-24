import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - requirements always include dotenv

    def load_dotenv(*_args, **_kwargs):
        return False


BASE_DIR = Path(__file__).resolve().parent.parent


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass
class Config:
    assistant_name: str
    dry_run: bool
    log_level: str
    brain_provider: str
    ollama_base_url: str
    ollama_model: str
    gemini_api_key: str
    openai_api_key: str
    audio_mode: str
    wake_word: str
    wake_engine: str
    wake_threshold: float
    whisper_model: str
    mic_silence_timeout: float
    mic_start_timeout: float
    mic_max_command_seconds: float
    mic_sample_rate: int
    mic_device: str
    mic_host_api: str
    tts_rate: int
    tts_voice: str
    history_messages: int
    ollama_num_predict: int
    ollama_timeout_seconds: int = 180
    whisper_device: str = "auto"
    follow_up_seconds: float = 6.0
    piper_voice: str = "en_US-lessac-medium"
    ollama_num_ctx: int = 8192
    ptt_key: str = "F9"
    kokoro_voice: str = "bm_george"

    @classmethod
    def load(cls) -> "Config":
        load_dotenv(dotenv_path=BASE_DIR / ".env")
        return cls.from_env()

    @classmethod
    def from_env(cls) -> "Config":
        audio_mode = os.getenv("AUDIO_MODE", "voice").strip().lower()
        if audio_mode not in {"voice", "console"}:
            audio_mode = "voice"
        wake_engine = os.getenv("WAKE_ENGINE", "auto").strip().lower()
        if wake_engine not in {"auto", "openwakeword", "whisper"}:
            wake_engine = "auto"
        return cls(
            assistant_name=os.getenv("ASSISTANT_NAME", "Jarvis").strip() or "Jarvis",
            dry_run=_bool_env("DRY_RUN", False),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            brain_provider=os.getenv("BRAIN_PROVIDER", "ollama").strip().lower(),
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/"),
            ollama_model=os.getenv("OLLAMA_MODEL", "llama3.2").strip() or "llama3.2",
            gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
            openai_api_key=os.getenv("OPENAI_API_KEY", ""),
            audio_mode=audio_mode,
            wake_word=os.getenv("WAKE_WORD", "hey jarvis").strip() or "hey jarvis",
            wake_engine=wake_engine,
            wake_threshold=_float_env("WAKE_THRESHOLD", 0.5),
            follow_up_seconds=max(0.0, _float_env("FOLLOW_UP_SECONDS", 6.0)),
            piper_voice=os.getenv("PIPER_VOICE", "").strip() or "en_US-lessac-medium",
            whisper_device=os.getenv("WHISPER_DEVICE", "auto").strip().lower() or "auto",
            whisper_model=os.getenv("WHISPER_MODEL", "small.en").strip() or "small.en",
            mic_silence_timeout=_float_env("MIC_SILENCE_TIMEOUT", 1.2),
            mic_start_timeout=_float_env("MIC_START_TIMEOUT", 7.0),
            mic_max_command_seconds=_float_env("MIC_MAX_COMMAND_SECONDS", 18.0),
            mic_sample_rate=_int_env("MIC_SAMPLE_RATE", 16000),
            mic_device=os.getenv("MIC_DEVICE", "").strip(),
            mic_host_api=os.getenv("MIC_HOST_API", "").strip(),
            ollama_num_ctx=max(2048, _int_env("OLLAMA_NUM_CTX", 8192)),
            ptt_key=os.getenv("PTT_KEY", "").strip() or "F9",
            kokoro_voice=os.getenv("KOKORO_VOICE", "").strip() or "bm_george",
            tts_rate=_int_env("TTS_RATE", 185),
            tts_voice=os.getenv("TTS_VOICE", "").strip(),
            history_messages=_int_env("HISTORY_MESSAGES", 12),
            ollama_num_predict=_int_env("OLLAMA_NUM_PREDICT", 180),
            ollama_timeout_seconds=max(10, _int_env("OLLAMA_TIMEOUT_SECONDS", 180)),
        )
