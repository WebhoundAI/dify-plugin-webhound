import runpy
from pathlib import Path

from dify_plugin import Plugin


def test_main_entrypoint_runs_plugin(monkeypatch) -> None:
    calls = 0

    def fake_run(_self: Plugin) -> None:
        nonlocal calls
        calls += 1

    monkeypatch.setattr(Plugin, "run", fake_run)
    main_path = str(Path(__file__).resolve().parents[1] / "main.py")
    runpy.run_path(main_path, run_name="webhound_test_main")
    assert calls == 0
    runpy.run_path(main_path, run_name="__main__")
    assert calls == 1
