from abc import ABC, abstractmethod


class BaseBrain(ABC):
    @abstractmethod
    def health_check(self) -> bool:
        """Verify the AI backend is reachable."""
        raise NotImplementedError

    @abstractmethod
    def think(self, user_input: str, on_chunk=None) -> str:
        """Generate a reply. If on_chunk is given, stream to it; False means stop."""
        raise NotImplementedError
