import io
import json

from notes.cli import main


def run(tmp_path, *args):
    out = io.StringIO()
    assert main(["--file", str(tmp_path / "notes.json"), *args], out=out) == 0
    return out.getvalue()


def test_add_then_list(tmp_path):
    assert run(tmp_path, "add", "buy milk") == "1\n"
    assert run(tmp_path, "list") == "1\tbuy milk\n"


def test_add_with_tag(tmp_path):
    run(tmp_path, "add", "quarterly report", "--tag", "Work")
    data = json.loads((tmp_path / "notes.json").read_text())
    assert data["notes"][0]["tags"] == ["work"]


def test_list_by_tag(tmp_path):
    run(tmp_path, "add", "quarterly report", "--tag", "work")
    run(tmp_path, "add", "groceries", "--tag", "home")
    assert run(tmp_path, "list", "--tag", "work") == "1\tquarterly report\t[work]\n"
