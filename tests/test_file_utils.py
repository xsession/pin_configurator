from src.file_utils import atomic_write_text


def test_atomic_write_creates_parent_and_replaces_content(tmp_path):
    target = tmp_path / "nested" / "prj.conf"
    atomic_write_text(target, "CONFIG_A=y\n")
    assert target.read_text(encoding="utf-8") == "CONFIG_A=y\n"
    atomic_write_text(target, "CONFIG_A=n\n")
    assert target.read_text(encoding="utf-8") == "CONFIG_A=n\n"
    assert not list(target.parent.glob("*.tmp"))
