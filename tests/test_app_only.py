from core.memory import Memory
from core.single_instance import claim


def test_second_copy_is_refused():
    address = ("127.0.0.1", 47699)
    first = claim(address)
    shown = []
    first.watch(lambda: shown.append(True))
    assert claim(address) is None
    first.release()
    assert shown == [True]


def test_old_facts_move_into_the_database_and_can_be_edited(tmp_path):
    (tmp_path / "facts.txt").write_text("I like blue\n", encoding="utf-8")
    memory = Memory(tmp_path)
    assert memory.facts() == ["I like blue"]
    assert Memory(tmp_path).facts() == ["I like blue"]
    memory.facts_file.write_text("I like green\n")
    assert memory.facts() == ["I like green"]
