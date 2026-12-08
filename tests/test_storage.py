import json
from datetime import datetime, timedelta, timezone

import pytest

from goal_tracker import storage
from goal_tracker.model import Goal

V1_SAMPLE = (
    '[{"id":1,"name":"My ultimate life goal","progress":"23","goal":"80",'
    '"start_date":"19.02.2002","start_time":"09:35:04","end_date":"23.08.2082","end_time":"12:35:04"},\n'
    ' {"id":2,"name":"Поприбирати","progress":"1","goal":"5","start_date":"23.08.2025",'
    '"start_time":"12:37:21","end_date":"23.08.2025","end_time":"19:00:00"}]'
)

TZ = timezone(timedelta(hours=2))


def mk(name, subtasks=None, gid=None):
    return Goal(
        id=gid or name,
        name=name,
        progress=3.0,
        target=10.0,
        start=datetime(2026, 1, 1, 8, 0, tzinfo=TZ),
        end=datetime(2026, 2, 1, 8, 0, tzinfo=TZ),
        subtasks=subtasks or [],
    )


def test_config_dir_respects_xdg(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert storage.config_dir() == tmp_path / "goal-tracker"
    assert storage.data_path() == tmp_path / "goal-tracker" / "tasks.json"
    assert not (tmp_path / "goal-tracker").exists()


def test_config_dir_default(tmp_path, monkeypatch):
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert storage.config_dir() == tmp_path / ".config" / "goal-tracker"


def test_roundtrip(tmp_path):
    p = tmp_path / "sub" / "tasks.json"
    goals = [mk("a", [mk("s1"), mk("s2")]), mk("b")]
    storage.save(p, goals, (800, 600))
    res = storage.load(p)
    assert res.goals == goals
    assert res.window == (800, 600)
    assert res.warning is None
    assert not res.migrated_from_v1
    assert res.goals[0].start.utcoffset() == timedelta(hours=2)


def test_roundtrip_no_window(tmp_path):
    p = tmp_path / "tasks.json"
    storage.save(p, [mk("a")], None)
    assert storage.load(p).window is None


def test_missing_file(tmp_path):
    res = storage.load(tmp_path / "tasks.json")
    assert res.goals == [] and res.warning is None and res.window is None


def test_v1_migration(tmp_path):
    p = tmp_path / "tasks.json"
    p.write_bytes(V1_SAMPLE.encode())
    res = storage.load(p)
    assert res.migrated_from_v1
    assert len(res.goals) == 2
    assert res.goals[0].target == 80.0
    assert res.goals[0].progress == 23.0
    assert res.goals[0].start == datetime(2002, 2, 19, 9, 35, 4).astimezone()
    assert res.goals[0].start.tzinfo is not None
    assert res.goals[1].name == "Поприбирати"
    assert res.goals[0].id != res.goals[1].id
    assert (tmp_path / "tasks.json.v1-backup").read_bytes() == V1_SAMPLE.encode()
    assert p.read_bytes() == V1_SAMPLE.encode()  # load never rewrites v1


def test_v1_backup_not_overwritten(tmp_path):
    p = tmp_path / "tasks.json"
    p.write_bytes(V1_SAMPLE.encode())
    (tmp_path / "tasks.json.v1-backup").write_bytes(b"old")
    storage.load(p)
    assert (tmp_path / "tasks.json.v1-backup").read_bytes() == b"old"


def test_v1_bad_values_use_defaults(tmp_path):
    p = tmp_path / "tasks.json"
    p.write_text(
        json.dumps(
            [
                {
                    "id": 1,
                    "name": "x",
                    "progress": "",
                    "goal": "abc",
                    "start_date": "99.99.2000",
                    "start_time": "xx",
                    "end_date": "",
                    "end_time": "",
                }
            ]
        )
    )
    g = storage.load(p).goals[0]
    assert g.progress == 0 and g.target == 10
    assert g.end > g.start and g.start.tzinfo is not None


def test_corrupt_file_is_backed_up_not_overwritten(tmp_path):
    p = tmp_path / "tasks.json"
    p.write_bytes(b"{not json")
    res = storage.load(p)
    assert res.goals == []
    assert "corrupt-" in res.warning
    backups = list(tmp_path.glob("tasks.json.corrupt-*"))
    assert len(backups) == 1 and backups[0].read_bytes() == b"{not json"
    assert not p.exists()


def test_wrong_shape_is_corrupt(tmp_path):
    p = tmp_path / "tasks.json"
    p.write_text('{"version": 2, "goals": 5}')
    res = storage.load(p)
    assert res.goals == [] and "corrupt-" in res.warning
    assert not p.exists()


def _v2(goals):
    return {"version": 2, "goals": goals}


def _g(name, **kw):
    d = {
        "id": name,
        "name": name,
        "progress": 1,
        "target": 2,
        "start": "2026-01-01T08:00:00+02:00",
        "end": "2026-02-01T08:00:00+02:00",
        "subtasks": [],
    }
    d.update(kw)
    return d


def test_bad_entry_skipped(tmp_path):
    p = tmp_path / "tasks.json"
    p.write_text(json.dumps(_v2([_g("ok"), _g("bad", start="nope")])))
    res = storage.load(p)
    assert [g.name for g in res.goals] == ["ok"]
    assert "1" in res.warning
    assert p.exists()


def test_naive_datetime_is_invalid(tmp_path):
    p = tmp_path / "tasks.json"
    p.write_text(json.dumps(_v2([_g("naive", start="2026-01-01T08:00:00")])))
    res = storage.load(p)
    assert res.goals == [] and "1" in res.warning


def test_deep_nesting_promoted(tmp_path):
    p = tmp_path / "tasks.json"
    sub = _g("sub", subtasks=[_g("subsub")])
    p.write_text(json.dumps(_v2([_g("goal", subtasks=[sub])])))
    res = storage.load(p)
    assert len(res.goals) == 1
    assert [s.name for s in res.goals[0].subtasks] == ["sub", "subsub"]
    assert all(not s.subtasks for s in res.goals[0].subtasks)


def test_save_is_atomic(tmp_path, monkeypatch):
    p = tmp_path / "tasks.json"
    storage.save(p, [mk("old")], None)
    before = p.read_bytes()

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(json, "dump", boom)
    with pytest.raises(OSError):
        storage.save(p, [mk("new")], None)
    assert p.read_bytes() == before
    assert not list(tmp_path.glob("*.tmp"))


def test_unreadable_file_not_safe_to_save(tmp_path):
    import os

    if os.geteuid() == 0:
        pytest.skip("root can read anything")
    p = tmp_path / "tasks.json"
    p.write_text(json.dumps(_v2([_g("ok")])))
    p.chmod(0)
    try:
        res = storage.load(p)
    finally:
        p.chmod(0o600)
    assert res.goals == [] and not res.safe_to_save
    assert "not be saved" in res.warning
    assert p.exists() and json.loads(p.read_text())["goals"][0]["name"] == "ok"


def test_v1_backup_failure_not_safe_to_save(tmp_path, monkeypatch):
    p = tmp_path / "tasks.json"
    p.write_bytes(V1_SAMPLE.encode())

    def boom(*a, **k):
        raise OSError("nope")

    monkeypatch.setattr(storage.shutil, "copy2", boom)
    res = storage.load(p)
    assert res.migrated_from_v1 and len(res.goals) == 2
    assert not res.safe_to_save and "not be saved" in res.warning


def test_quarantine_failure_not_safe_to_save(tmp_path, monkeypatch):
    p = tmp_path / "tasks.json"
    p.write_bytes(b"{not json")

    def boom(*a, **k):
        raise OSError("nope")

    monkeypatch.setattr(storage.os, "rename", boom)
    res = storage.load(p)
    assert not res.safe_to_save and "not be saved" in res.warning


def test_skipped_entry_keeps_partial_backup(tmp_path):
    p = tmp_path / "tasks.json"
    raw = json.dumps(_v2([_g("ok"), _g("bad", start="nope")])).encode()
    p.write_bytes(raw)
    res = storage.load(p)
    backups = list(tmp_path.glob("tasks.json.partial-*"))
    assert len(backups) == 1 and backups[0].read_bytes() == raw
    assert backups[0].name in res.warning
    assert res.safe_to_save


def test_partial_backup_failure_not_safe_to_save(tmp_path, monkeypatch):
    p = tmp_path / "tasks.json"
    p.write_text(json.dumps(_v2([_g("ok"), _g("bad", start="nope")])))

    def boom(*a, **k):
        raise OSError("nope")

    monkeypatch.setattr(storage.shutil, "copy2", boom)
    res = storage.load(p)
    assert len(res.goals) == 1 and not res.safe_to_save


def test_normal_loads_are_safe_to_save(tmp_path):
    p = tmp_path / "tasks.json"
    assert storage.load(p).safe_to_save
    storage.save(p, [mk("a")], None)
    res = storage.load(p)
    assert res.safe_to_save and not list(tmp_path.glob("*.partial-*"))
    p.write_bytes(V1_SAMPLE.encode())
    assert storage.load(p).safe_to_save
