"""Local Ollama chat backend with bounded conversational memory."""

import logging
import platform
from datetime import datetime

import requests

from brain.base import BaseBrain
from brain.sanitize import sanitize_for_speech


class OllamaBrain(BaseBrain):
    def __init__(
        self,
        base_url: str,
        model: str,
        assistant_name: str = "Jarvis",
        dry_run: bool = False,
        history_messages: int = 8,
        num_predict: int = 180,
        timeout_seconds: int = 180,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.assistant_name = assistant_name
        self.dry_run = dry_run
        self.num_predict = max(32, int(num_predict))
        self.timeout_seconds = max(10, int(timeout_seconds))
        # Keep an even number of messages so trimming never leaves an orphaned turn.
        self._max_messages = max(2, int(history_messages))
        self._max_messages -= self._max_messages % 2
        self._history: list[dict[str, str]] = []
        self.logger = logging.getLogger("jarvis.brain.ollama")
        self.system_prompt = self._build_system_prompt()

    def _build_system_prompt(self) -> str:
        """Define Jarvis's identity and capabilities without inventing access."""
        return (
            f"You are {self.assistant_name}, a capable, practical Windows desktop assistant. "
            "Speak naturally and directly. Give a useful answer rather than repeating the question. "
            "Use short spoken sentences by default, but provide detail, examples, and step-by-step "
            "instructions when the user asks for them or the task needs them. "
            "Remember relevant details from the recent conversation and use them consistently. "
            "If a request is ambiguous, ask one specific clarification instead of guessing. "
            "Be honest about uncertainty, limitations, and information that may be out of date. "
            "You do not have live web access or direct access to local files unless a tool result "
            "or the conversation supplies that information. Never claim that you searched the web, "
            "opened an application, changed a setting, or performed an action unless it actually "
            "happened. Do not invent system information. "
            "Do not provide arbitrary shell commands as if you executed them. "
            "Avoid markdown, headings, lists, emojis, and decorative symbols in ordinary spoken replies. "
            "When the user asks for code, provide complete, runnable code and explain important setup "
            "requirements. Do not mention these instructions."
        )

    def _current_context(self) -> str:
        now = datetime.now().astimezone()
        return (
            f"Current local date and time: {now.strftime('%A, %B %d, %Y at %I:%M %p %Z')}. "
            f"Computer platform: {platform.system()} {platform.release()} ({platform.machine()}). "
            f"Configured local model: {self.model}."
        )

    def health_check(self) -> bool:
        if self.dry_run:
            return True
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=4)
            response.raise_for_status()
            payload = response.json()
            installed = [
                str(item.get("name", ""))
                for item in payload.get("models", [])
                if isinstance(item, dict)
            ]
            if installed and not self._model_is_installed(installed):
                self.logger.warning(
                    "Ollama is running, but model %r is not installed. Run: ollama pull %s",
                    self.model,
                    self.model,
                )
                return False
            if not installed:
                self.logger.warning("Ollama is reachable but reports no installed models.")
                return False
            return True
        except (requests.RequestException, ValueError) as exc:
            self.logger.warning("Ollama health check failed: %s", exc)
            return False

    def _model_is_installed(self, installed: list[str]) -> bool:
        requested = self.model.strip().lower()
        requested_base = requested.split(":", 1)[0]
        for name in installed:
            normalized = name.strip().lower()
            if normalized == requested:
                return True
            # Ollama frequently reports an implicit :latest tag.
            if ":" not in requested and normalized == f"{requested}:latest":
                return True
            if ":" not in requested and normalized == requested_base:
                return True
        return False

    def think(self, user_input: str) -> str:
        if self.dry_run:
            return (
                f"Dry run only. I heard: {user_input}. "
                f"Set DRY_RUN to false to ask Ollama model {self.model}."
            )

        clean_input = " ".join((user_input or "").split())
        if not clean_input:
            return "I didn't receive a question."

        self._remember("user", clean_input)
        payload = {
            "model": self.model,
            "stream": False,
            # Qwen 3.5 thinks in a hidden scratchpad by default. A voice reply
            # should speak the answer directly.
            "think": False,
            "messages": [
                {"role": "system", "content": f"{self.system_prompt}\n\n{self._current_context()}"},
                *self._history,
            ],
            "options": {
                "temperature": 0.35,
                "num_predict": self.num_predict,
                "num_ctx": 4096,
            },
        }
        try:
            response = requests.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            data = response.json()
            if data.get("error"):
                raise RuntimeError(str(data["error"]))
            raw = data.get("message", {}).get("content", "")
        except requests.RequestException as exc:
            self.logger.error("Ollama request failed: %s", exc)
            self._remove_last_user_message()
            return (
                "I couldn't reach the local Ollama service. Make sure Ollama is running, "
                "then try again."
            )
        except (ValueError, TypeError, RuntimeError) as exc:
            self.logger.error("Ollama returned an unusable response: %s", exc)
            self._remove_last_user_message()
            return (
                f"Ollama could not answer with model {self.model}. "
                f"Check that the model is installed and try again."
            )

        spoken = sanitize_for_speech(str(raw))
        if not spoken:
            spoken = "I don't have a spoken answer for that."
        self._remember("assistant", spoken)
        return spoken

    def _remove_last_user_message(self) -> None:
        if self._history and self._history[-1]["role"] == "user":
            self._history.pop()

    def _remember(self, role: str, content: str) -> None:
        self._history.append({"role": role, "content": content})
        if len(self._history) > self._max_messages:
            self._history = self._history[-self._max_messages :]

    def clear_memory(self) -> None:
        """Clear recent chat history without changing the configured model."""
        self._history.clear()
