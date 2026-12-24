from core.folder_search import ASKS, search


def test_finds_the_right_file_and_skips_secrets(tmp_path):
    (tmp_path / "GameManager.lua").write_text("local function startRound() end")
    (tmp_path / "other.txt").write_text("shopping list")
    (tmp_path / "passwords.txt").write_text("game manager hunter2")
    found = search([str(tmp_path)], "what does my game manager script do")
    assert [p.name for p, _ in found] == ["GameManager.lua"]


def test_only_file_questions_match():
    assert ASKS.search("what does my GameManager script do")
    assert not ASKS.search("what time is it")
