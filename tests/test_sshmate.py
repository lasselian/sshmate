from __future__ import annotations

import asyncio
import json
import os
import stat
from pathlib import Path

import pytest
from textual.widgets import Input, Label, ListView, Static

from sshmate import storage
from sshmate.app import (
    ConfirmDelete,
    ConnectionForm,
    SSHMateApp,
    build_ssh_command,
    validate_connection,
)


def _sample_connections() -> list[dict[str, str]]:
    return [
        {"alias": "alpha", "user": "ubuntu", "host": "10.0.0.1", "port": "22", "key": ""},
        {"alias": "beta", "user": "root", "host": "10.0.0.2", "port": "2222", "key": "~/.ssh/id_ed25519"},
    ]


# --- storage tests ---


def test_get_config_file_respects_xdg(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert storage.get_config_file() == tmp_path / "sshmate" / "connections.json"


def test_storage_roundtrip_and_permissions(tmp_path):
    cfg = tmp_path / "sshmate" / "connections.json"
    conns = _sample_connections()
    storage.save(conns, cfg)

    assert storage.load(cfg) == conns
    assert list(cfg.parent.iterdir()) == [cfg]  # no leftover temp files

    if os.name == "posix":
        assert stat.S_IMODE(cfg.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(cfg.stat().st_mode) == 0o600


def test_storage_missing_and_empty(tmp_path):
    cfg = tmp_path / "connections.json"
    assert storage.load(cfg) == []

    cfg.write_text("   \n", encoding="utf-8")
    assert storage.load(cfg) == []


def test_storage_normalizes_int_port(tmp_path):
    cfg = tmp_path / "connections.json"
    cfg.write_text(
        json.dumps([{"alias": "box", "host": "example.com", "port": 2200}]),
        encoding="utf-8",
    )
    loaded = storage.load(cfg)
    assert loaded == [
        {"alias": "box", "user": "", "host": "example.com", "port": "2200", "key": ""}
    ]


@pytest.mark.parametrize(
    "raw",
    [
        "{not json",
        json.dumps({"not": "a list"}),
        json.dumps(["not-a-dict"]),
        json.dumps([{"alias": "no-host"}]),
    ],
)
def test_storage_invalid_raises(tmp_path, raw):
    cfg = tmp_path / "connections.json"
    cfg.write_text(raw, encoding="utf-8")
    with pytest.raises(storage.StorageError):
        storage.load(cfg)


# --- command builder & validation tests ---


def test_build_ssh_command_basic_and_options():
    cmd = build_ssh_command(
        {"alias": "prod", "user": "deploy", "host": "example.com", "port": "2222", "key": "~/k"}
    )
    assert cmd == [
        "ssh",
        "-i",
        os.path.expanduser("~/k"),
        "-p",
        "2222",
        "--",
        "deploy@example.com",
    ]


def test_build_ssh_command_default_port_and_no_user():
    cmd = build_ssh_command({"alias": "box", "host": "10.0.0.5", "port": "22"})
    assert cmd == ["ssh", "--", "10.0.0.5"]


@pytest.mark.parametrize(
    "conn",
    [
        {"host": "-oProxyCommand=id"},
        {"user": "-oProxyCommand=id", "host": "example.com"},
        {"host": "example.com", "port": "abc"},
        {"host": "example.com", "port": "0"},
        {"host": "example.com", "port": "70000"},
        {"host": "example.com", "key": "-bad"},
        {"host": "bad host"},
    ],
)
def test_build_ssh_command_rejects_unsafe_values(conn):
    with pytest.raises(ValueError):
        build_ssh_command(conn)


def test_validate_connection_reports_field():
    assert validate_connection("", "u", "h", "22", "")[0] == "#alias"
    assert validate_connection("a", "u", "", "22", "")[0] == "#host"
    assert validate_connection("a", "u", "-bad", "22", "")[0] == "#host"
    assert validate_connection("a", "u", "h", "99999", "")[0] == "#port"
    assert validate_connection("a", "u", "h", "22", "") is None


# --- TUI tests ---


def test_markup_like_names_render_literally(tmp_path):
    cfg = tmp_path / "connections.json"
    storage.save(
        [{"alias": "prod [/bad]", "user": "", "host": "red", "port": "22", "key": ""}],
        cfg,
    )

    async def scenario():
        app = SSHMateApp(config_file=cfg)
        async with app.run_test() as pilot:
            await pilot.pause()
            lv = app.screen.query_one("#connection-list", ListView)
            first_label = lv.children[0].query_one(Label)
            assert str(first_label.render()) == "prod [/bad]  [red]"

    asyncio.run(scenario())


def test_confirm_delete_isolates_bindings_and_defaults_cancel(tmp_path):
    cfg = tmp_path / "connections.json"
    storage.save(_sample_connections(), cfg)

    async def scenario():
        app = SSHMateApp(config_file=cfg)
        async with app.run_test() as pilot:
            await pilot.pause()
            # Open delete modal on index 0 ("alpha")
            await pilot.press("d")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmDelete)
            assert app.focused is not None and app.focused.id == "cancel"

            # Main-screen bindings must NOT fire behind modal
            await pilot.press("J", "K", "e", "d", "q")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmDelete)
            assert [c["alias"] for c in app.connections] == ["alpha", "beta"]

            # Escape cancels without deleting
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, ConfirmDelete)
            assert [c["alias"] for c in app.connections] == ["alpha", "beta"]

            # Re-open, switch to confirm, and delete "alpha"
            await pilot.press("d")
            await pilot.pause()
            await pilot.press("left")
            assert app.focused is not None and app.focused.id == "confirm"
            await pilot.press("enter")
            await pilot.pause()
            assert [c["alias"] for c in app.connections] == ["beta"]
            assert [c["alias"] for c in storage.load(cfg)] == ["beta"]

    asyncio.run(scenario())


def test_reorder_updates_storage_and_tracks_cursor(tmp_path):
    cfg = tmp_path / "connections.json"
    storage.save(_sample_connections(), cfg)

    async def scenario():
        app = SSHMateApp(config_file=cfg)
        async with app.run_test() as pilot:
            await pilot.pause()
            lv = app.screen.query_one("#connection-list", ListView)
            assert lv.index == 0

            await pilot.press("J")
            await pilot.pause()
            assert [c["alias"] for c in app.connections] == ["beta", "alpha"]
            assert [c["alias"] for c in storage.load(cfg)] == ["beta", "alpha"]
            assert lv.index == 1

            await pilot.press("K")
            await pilot.pause()
            assert [c["alias"] for c in app.connections] == ["alpha", "beta"]
            assert lv.index == 0

    asyncio.run(scenario())


def test_connection_form_validation_and_add(tmp_path):
    cfg = tmp_path / "connections.json"

    async def scenario():
        app = SSHMateApp(config_file=cfg)
        async with app.run_test(size=(80, 40)) as pilot:
            await pilot.pause()
            # Only "+ Add new" is in the list; press Enter to open form
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, ConnectionForm)

            # Submitting empty form shows validation error instead of closing
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, ConnectionForm)
            err = app.screen.query_one("#form-error", Static)
            assert err.has_class("visible")
            assert err.styles.display == "block"
            assert "Alias" in str(err.render())

            # Fill valid values and submit via Save button
            app.screen.query_one("#alias", Input).value = "staging"
            app.screen.query_one("#user", Input).value = "admin"
            app.screen.query_one("#host", Input).value = "staging.local"
            app.screen.query_one("#port", Input).value = "2200"
            await pilot.click("#save")
            await pilot.pause()

            assert not isinstance(app.screen, ConnectionForm)
            assert storage.load(cfg) == [
                {
                    "alias": "staging",
                    "user": "admin",
                    "host": "staging.local",
                    "port": "2200",
                    "key": "",
                }
            ]

    asyncio.run(scenario())


def test_edit_and_select_connection(tmp_path):
    cfg = tmp_path / "connections.json"
    storage.save(_sample_connections(), cfg)

    async def scenario():
        app = SSHMateApp(config_file=cfg)
        async with app.run_test(size=(80, 40)) as pilot:
            await pilot.pause()
            await pilot.press("e")
            await pilot.pause()
            assert isinstance(app.screen, ConnectionForm)
            app.screen.query_one("#alias", Input).value = "alpha-renamed"
            await pilot.press("enter")
            await pilot.pause()
            assert app.connections[0]["alias"] == "alpha-renamed"

            # Pressing Enter on the connection exits and returns it
            await pilot.press("enter")
            await pilot.pause()
        return app.return_value

    selected = asyncio.run(scenario())
    assert selected is not None
    assert selected["alias"] == "alpha-renamed"
    assert selected["host"] == "10.0.0.1"
