import types

from brain.ollama_brain import OllamaBrain

OVERVIEW = "It was 2022.\n\n- Point one\n- Point two"


def test_search_answer_arrives_in_one_piece():
    brain = OllamaBrain("http://x", "m")
    brain.toolbox = types.SimpleNamespace(run=lambda *_: "results", schemas=list, sources=[])
    streamed = []

    def chat(payload, on_chunk):
        assert on_chunk is None and payload["stream"] is False
        return OVERVIEW, []

    brain._chat = chat
    brain.think("search for the last white christmas", streamed.append)
    assert streamed == [OVERVIEW]
