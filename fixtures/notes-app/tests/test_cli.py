import io

from notes.cli import main


def run(tmp_path, *args):
    out = io.StringIO()
    assert main(["--file", str(tmp_path / "notes.json"), *args], out=out) == 0
    return out.getvalue()


def test_add_then_list(tmp_path):
    assert run(tmp_path, "add", "buy milk") == "1\n"
    assert run(tmp_path, "list") == "1\tbuy milk\n"
