import json

from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.pipeline import run
from structurefinder.progress import Progress


def test_progress_file(tmp_path):
    p = Progress(str(tmp_path / "new"))
    p.stage(2, "Asking", 4)
    p.advance(3)
    p.count("Parents", 1)
    p.found("Globex", "parent", "gleif")
    p.warnings = ["careful"]
    p.end(0)
    d = json.loads(p.path.read_text())
    assert (d["stage"], d["step"], d["done"], d["total"], d["exit"]) == ("Asking", 2, 3, 4, 0)
    assert d["counts"] == [["Parents", 1]] and d["recent"][0][1:] == ["Globex", "parent", "gleif"]
    assert d["warnings"] == ["careful"] and not list((tmp_path / "new").glob("*.new"))


def test_progress_is_off_by_default_and_never_disturbs(tmp_path, monkeypatch):
    monkeypatch.delenv("STRUCTUREFINDER_PROGRESS_DIR", raising=False)
    assert Progress().path is None
    Progress().end()
    blocked = tmp_path / "file"
    blocked.write_text("x")
    Progress(str(blocked)).stage(1, "x")     # not a directory: ignored


def test_a_run_reports_its_end_without_the_contact(tmp_path, monkeypatch):
    monkeypatch.setenv("STRUCTUREFINDER_PROGRESS_DIR", str(tmp_path))
    cfg = Config(cache_dir=None)
    cfg.contact = "someone@example.com"
    run(None, None, cfg, Context(cfg))
    text = next(tmp_path.glob("*.json")).read_text()
    assert json.loads(text)["exit"] == 0 and "someone@" not in text
