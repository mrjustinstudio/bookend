"""The container starts Bookend as PUID:PGID, not root (bookend/container.py).

The calls that change users are recorded, not made, so this runs anywhere."""

from pathlib import Path

import pytest

from bookend import container


@pytest.fixture
def started(monkeypatch, tmp_path):
    """Record what starting would do, as root unless a test says otherwise."""
    calls: list[tuple] = []
    owners: dict[str, tuple[int, int]] = {}
    data = tmp_path / "data"
    monkeypatch.setenv("BOOKEND_DATA_DIR", str(data))
    monkeypatch.setenv("HOME", str(tmp_path))  # main() sets it; put it back afterwards
    for name in ("PUID", "PGID", "UMASK"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(container.os, "geteuid", lambda: 0, raising=False)
    monkeypatch.setattr(container.os, "umask", lambda m: calls.append(("umask", m)) or 0o022)
    monkeypatch.setattr(
        container.os, "lchown", lambda p, u, g: calls.append(("chown", Path(p), u, g)), raising=False
    )
    monkeypatch.setattr(container.os, "setgroups", lambda g: calls.append(("setgroups", g)), raising=False)
    monkeypatch.setattr(container.os, "setgid", lambda g: calls.append(("setgid", g)), raising=False)
    monkeypatch.setattr(container.os, "setuid", lambda u: calls.append(("setuid", u)), raising=False)
    monkeypatch.setattr(container.os, "execvp", lambda f, a: calls.append(("exec", list(a))))
    monkeypatch.setattr(container, "_owner", lambda p: owners.get(str(Path(p)), (0, 0)))
    return calls, owners, data


def kinds(calls):
    return [c[0] for c in calls]


def test_starts_bookend_as_1000_and_hands_it_a_root_owned_data_folder(started, monkeypatch):
    calls, owners, data = started
    data.mkdir()
    (data / "bookend.db").write_bytes(b"db")
    (data / "tv" / "fires").mkdir(parents=True)
    (data / "tv" / "fires" / "film.mp4").write_bytes(b"film")
    container.main(["bookend"])
    chowned = {c[1] for c in calls if c[0] == "chown"}
    assert chowned == {
        data,
        data / "bookend.db",
        data / "tv",
        data / "tv" / "fires",
        data / "tv" / "fires" / "film.mp4",
    }
    assert all(c[2:] == (1000, 1000) for c in calls if c[0] == "chown")
    assert kinds(calls)[-4:] == ["setgroups", "setgid", "setuid", "exec"]
    assert ("setgroups", []) in calls and ("setgid", 1000) in calls and ("setuid", 1000) in calls
    assert calls[-1] == ("exec", ["bookend"])
    assert container.os.environ["HOME"] == str(data)


def test_a_folder_that_is_already_theirs_is_left_alone(started):
    calls, owners, data = started
    data.mkdir()
    (data / "bookend.db").write_bytes(b"db")
    owners[str(data)] = owners[str(data / "bookend.db")] = (1000, 1000)
    container.main(["bookend"])
    assert "chown" not in kinds(calls)
    assert kinds(calls) == ["umask", "setgroups", "setgid", "setuid", "exec"]


def test_a_new_data_folder_is_made_and_given_to_them(started):
    calls, owners, data = started
    container.main(["bookend"])
    assert data.is_dir()
    assert ("chown", data, 1000, 1000) in calls


def test_puid_pgid_and_umask_come_from_the_environment(started, monkeypatch):
    calls, owners, data = started
    monkeypatch.setenv("PUID", "1026")
    monkeypatch.setenv("PGID", "100")
    monkeypatch.setenv("UMASK", "002")
    container.main(["bookend"])
    assert calls[0] == ("umask", 0o002)
    assert ("setgid", 100) in calls and ("setuid", 1026) in calls
    assert ("chown", data, 1026, 100) in calls


def test_puid_0_keeps_running_as_root(started, monkeypatch):
    calls, owners, data = started
    monkeypatch.setenv("PUID", "0")
    container.main(["bookend"])
    assert kinds(calls) == ["umask", "exec"]


def test_started_as_another_user_there_is_nothing_to_switch(started, monkeypatch):
    calls, owners, data = started
    monkeypatch.setattr(container.os, "geteuid", lambda: 1000, raising=False)
    container.main(["bookend"])
    assert kinds(calls) == ["umask", "exec"]


@pytest.mark.parametrize(
    ("name", "value"), [("PUID", "abc"), ("PGID", "-1"), ("UMASK", "999"), ("UMASK", "1777")]
)
def test_a_wrong_setting_stops_with_a_plain_message(started, monkeypatch, name, value):
    calls, owners, data = started
    monkeypatch.setenv(name, value)
    with pytest.raises(SystemExit, match=name):
        container.main(["bookend"])
    assert "exec" not in kinds(calls)
    assert "setuid" not in kinds(calls)


def test_no_command_means_bookend(started):
    calls, owners, data = started
    container.main([])
    assert calls[-1] == ("exec", ["bookend"])
