from core.config import Config
from core.settings_window import save


def test_settings_are_saved_and_loaded(tmp_path, monkeypatch):
    for key in ("OLLAMA_NUM_CTX", "PTT_KEY"):
        monkeypatch.delenv(key, raising=False)
    assert Config.from_env().ollama_num_ctx == 8192
    path = tmp_path / ".env"
    path.write_text("WAKE_WORD=hey jarvis\n")
    save({"OLLAMA_NUM_CTX": "16384", "PTT_KEY": "F8"}, path)
    assert Config.from_env().ollama_num_ctx == 16384
    assert Config.from_env().ptt_key == "F8"
    assert "WAKE_WORD=hey jarvis" in path.read_text()
