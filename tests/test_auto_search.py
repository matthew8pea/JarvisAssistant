from brain.auto_search import auto_query


def test_your_conversation_is_searched():
    first = "is this the first white charctmas in how long"
    assert auto_query(first, "", "") == first
    assert auto_query("during christmas day?", first, first) == f"{first} during christmas day?"
    assert auto_query("lookj it up", "during christmas day?", first) == first


def test_chat_and_personal_requests_are_not():
    for text in ("tell me a joke", "how do i write a python loop", "what's in my latest note", "thanks"):
        assert auto_query(text, "", "") == ""
