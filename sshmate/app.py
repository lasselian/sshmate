from __future__ import annotations

import os
import sys
from pathlib import Path

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, Footer, Input, Label, ListItem, ListView, Static

from . import storage

BANNER = (
    "              __                    __     \n"
    "   __________/ /_  ____ ___  ____ _/ /____ \n"
    "  / ___/ ___/ __ \\/ __ `__ \\/ __ `/ __/ _ \\\n"
    " (__  |__  ) / / / / / / / / /_/ / /_/  __/\n"
    "/____/____/_/ /_/_/ /_/ /_/\\__,_/\\__/\\___/ \n"
    "                                           \n"
)


def validate_port(port: str) -> str | None:
    if not port.isdigit():
        return "Port must be a number between 1 and 65535."
    value = int(port)
    if not (1 <= value <= 65535):
        return "Port must be between 1 and 65535."
    return None


def validate_connection(
    alias: str, user: str, host: str, port: str, key: str
) -> tuple[str, str] | None:
    """Return (field_id, error_message) on the first validation error, else None."""
    if not alias:
        return ("#alias", "Alias is required.")
    if user and (user.startswith("-") or any(c.isspace() for c in user)):
        return ("#user", "User cannot start with '-' or contain whitespace.")
    if not host:
        return ("#host", "Host is required.")
    if host.startswith("-") or any(c.isspace() for c in host):
        return ("#host", "Host cannot start with '-' or contain whitespace.")
    port_err = validate_port(port)
    if port_err:
        return ("#port", port_err)
    if key and key.startswith("-"):
        return ("#key", "Key path cannot start with '-'.")
    return None


def build_ssh_command(connection: dict[str, str]) -> list[str]:
    host = str(connection.get("host", "")).strip()
    user = str(connection.get("user", "")).strip()
    port = str(connection.get("port", "22")).strip() or "22"
    key = str(connection.get("key", "")).strip()

    if not host or host.startswith("-") or any(c.isspace() for c in host):
        raise ValueError(f"Invalid host: {host!r}")
    if user and (user.startswith("-") or any(c.isspace() for c in user)):
        raise ValueError(f"Invalid user: {user!r}")
    port_err = validate_port(port)
    if port_err:
        raise ValueError(port_err)
    if key and key.startswith("-"):
        raise ValueError(f"Invalid key path: {key!r}")

    cmd = ["ssh"]
    if key:
        cmd += ["-i", os.path.expanduser(key)]
    if port != "22":
        cmd += ["-p", port]
    target = f"{user}@{host}" if user else host
    cmd += ["--", target]
    return cmd


class ConfirmDelete(ModalScreen[bool]):
    BINDINGS = [
        Binding("escape", "cancel", "Cancel", show=False),
    ]

    CSS = """
    ConfirmDelete {
        align: center middle;
    }
    #confirm-container {
        background: $surface;
        border: solid $error;
        padding: 2 4;
        width: 48;
        height: auto;
    }
    #confirm-title {
        text-align: center;
        color: $error;
        text-style: bold;
        margin-bottom: 1;
    }
    #confirm-message {
        text-align: center;
        margin-bottom: 2;
    }
    #buttons {
        align: center middle;
        height: auto;
    }
    Button {
        margin: 0 1;
    }
    """

    def __init__(self, alias: str):
        super().__init__()
        self.alias = alias

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm-container"):
            yield Static("Delete Connection", id="confirm-title")
            yield Static(f'Delete "{self.alias}"?', id="confirm-message", markup=False)
            with Horizontal(id="buttons"):
                yield Button("Delete", variant="error", id="confirm")
                yield Button("Cancel", variant="default", id="cancel")

    def on_mount(self) -> None:
        self.query_one("#cancel", Button).focus()

    def action_cancel(self) -> None:
        self.dismiss(False)

    def on_key(self, event) -> None:
        if event.key in ("left", "right"):
            focused = self.focused
            if focused and focused.id == "confirm":
                self.query_one("#cancel", Button).focus()
            else:
                self.query_one("#confirm", Button).focus()
            event.stop()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "confirm")


class ConnectionForm(Screen[dict[str, str] | None]):
    BINDINGS = [
        Binding("escape", "cancel", "Cancel", show=False),
    ]

    CSS = """
    ConnectionForm {
        align: center middle;
    }
    #form-container {
        background: $surface;
        border: solid $primary;
        padding: 1 4;
        width: 64;
        height: auto;
        max-height: 90%;
    }
    #form-title {
        text-align: center;
        color: $primary;
        text-style: bold;
        margin-bottom: 1;
    }
    #form-error {
        display: none;
        color: $error;
        height: auto;
        margin-top: 1;
    }
    #form-error.visible {
        display: block;
    }
    Label {
        margin-top: 1;
        color: $text-muted;
    }
    Input {
        margin-top: 0;
    }
    #buttons {
        margin-top: 1;
        height: auto;
    }
    Button {
        margin-right: 1;
    }
    """

    def __init__(self, connection: dict[str, str] | None = None):
        super().__init__()
        self.connection = connection or {}

    def compose(self) -> ComposeResult:
        title = "Edit Connection" if self.connection else "Add Connection"
        with VerticalScroll(id="form-container"):
            yield Static(title, id="form-title")
            yield Label("Alias")
            yield Input(
                value=str(self.connection.get("alias", "")),
                id="alias",
                placeholder="e.g. prod-server",
            )
            yield Label("User")
            yield Input(
                value=str(self.connection.get("user", "")),
                id="user",
                placeholder="e.g. ubuntu",
            )
            yield Label("Host")
            yield Input(
                value=str(self.connection.get("host", "")),
                id="host",
                placeholder="e.g. 192.168.1.1",
            )
            yield Label("Port")
            yield Input(
                value=str(self.connection.get("port", "22")),
                id="port",
                placeholder="22",
            )
            yield Label("Key path (optional)")
            yield Input(
                value=str(self.connection.get("key", "")),
                id="key",
                placeholder="~/.ssh/id_rsa",
            )
            yield Static("", id="form-error", markup=False)
            with Horizontal(id="buttons"):
                yield Button("Save", variant="primary", id="save")
                yield Button("Cancel", variant="default", id="cancel")

    def on_mount(self) -> None:
        self.query_one("#alias", Input).focus()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def _submit(self) -> None:
        alias = self.query_one("#alias", Input).value.strip()
        user = self.query_one("#user", Input).value.strip()
        host = self.query_one("#host", Input).value.strip()
        port = self.query_one("#port", Input).value.strip() or "22"
        key = self.query_one("#key", Input).value.strip()

        error = validate_connection(alias, user, host, port, key)
        if error is not None:
            field_id, message = error
            err_widget = self.query_one("#form-error", Static)
            err_widget.update(message)
            err_widget.add_class("visible")
            self.query_one(field_id, Input).focus()
            return

        self.dismiss(
            {"alias": alias, "user": user, "host": host, "port": port, "key": key}
        )

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
        elif event.button.id == "save":
            self._submit()


class MainScreen(Screen[None]):
    BINDINGS = [
        Binding("e", "edit", "Edit"),
        Binding("d", "delete", "Delete"),
        Binding("shift+up,K", "move_up", "Move Up"),
        Binding("shift+down,J", "move_down", "Move Down"),
        Binding("q", "quit", "Quit"),
    ]

    @property
    def sshmate_app(self) -> SSHMateApp:
        assert isinstance(self.app, SSHMateApp)
        return self.app

    def compose(self) -> ComposeResult:
        yield Static(BANNER, id="banner", markup=False)
        yield Static("SSH Connection Manager", id="subtitle")
        yield ListView(id="connection-list")
        yield Footer()

    async def on_mount(self) -> None:
        await self._refresh_list(target_index=0)
        self.query_one("#connection-list", ListView).focus()

    async def _refresh_list(self, target_index: int | None = None) -> None:
        lv = self.query_one("#connection-list", ListView)
        await lv.clear()
        items: list[ListItem] = []
        for conn in self.sshmate_app.connections:
            user = conn.get("user", "")
            host = conn["host"]
            port = str(conn.get("port", "22"))
            detail = f"{user}@{host}" if user else host
            if port != "22":
                detail += f":{port}"
            items.append(ListItem(Label(f"{conn['alias']}  [{detail}]", markup=False)))
        items.append(ListItem(Label("+ Add new", markup=False)))
        await lv.extend(items)
        if target_index is not None and items:
            lv.index = max(0, min(target_index, len(items) - 1))

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        index = event.list_view.index
        if index is None:
            return
        if index >= len(self.sshmate_app.connections):
            self._add_connection()
        else:
            self.app.exit(self.sshmate_app.connections[index])

    def action_edit(self) -> None:
        lv = self.query_one("#connection-list", ListView)
        index = lv.index
        if index is None or index >= len(self.sshmate_app.connections):
            return

        async def on_result(result: dict[str, str] | None) -> None:
            if result:
                self.sshmate_app.connections[index] = result
                self.sshmate_app.save_connections()
                await self._refresh_list(target_index=index)

        self.app.push_screen(
            ConnectionForm(self.sshmate_app.connections[index]), on_result
        )

    def action_delete(self) -> None:
        lv = self.query_one("#connection-list", ListView)
        index = lv.index
        if index is None or index >= len(self.sshmate_app.connections):
            return
        alias = self.sshmate_app.connections[index]["alias"]

        async def on_result(confirmed: bool | None) -> None:
            if confirmed:
                self.sshmate_app.connections.pop(index)
                self.sshmate_app.save_connections()
                await self._refresh_list(target_index=index)

        self.app.push_screen(ConfirmDelete(alias), on_result)

    async def action_move_up(self) -> None:
        lv = self.query_one("#connection-list", ListView)
        index = lv.index
        if index is None or index == 0 or index >= len(self.sshmate_app.connections):
            return
        conns = self.sshmate_app.connections
        conns[index - 1], conns[index] = conns[index], conns[index - 1]
        self.sshmate_app.save_connections()
        await self._refresh_list(target_index=index - 1)

    async def action_move_down(self) -> None:
        lv = self.query_one("#connection-list", ListView)
        index = lv.index
        if index is None or index >= len(self.sshmate_app.connections) - 1:
            return
        conns = self.sshmate_app.connections
        conns[index], conns[index + 1] = conns[index + 1], conns[index]
        self.sshmate_app.save_connections()
        await self._refresh_list(target_index=index + 1)

    def action_quit(self) -> None:
        self.app.exit(None)

    def _add_connection(self) -> None:
        async def on_result(result: dict[str, str] | None) -> None:
            if result:
                self.sshmate_app.connections.append(result)
                self.sshmate_app.save_connections()
                await self._refresh_list(target_index=len(self.sshmate_app.connections) - 1)

        self.app.push_screen(ConnectionForm(), on_result)


class SSHMateApp(App[dict[str, str] | None]):
    CSS = """
    Screen {
        background: $background;
    }
    #banner {
        text-align: center;
        color: $success;
        padding: 1 0 0 0;
    }
    #subtitle {
        text-align: center;
        color: $text-muted;
        margin-bottom: 1;
    }
    ListView {
        border: solid $primary;
        margin: 0 4;
        height: auto;
        max-height: 20;
    }
    ListItem {
        padding: 0 1;
    }
    """

    def __init__(self, config_file: Path | None = None):
        super().__init__()
        self.config_file = config_file
        self.connections = storage.load(config_file)

    def save_connections(self) -> None:
        storage.save(self.connections, self.config_file)

    def on_mount(self) -> None:
        self.push_screen(MainScreen())


def main() -> None:
    try:
        app = SSHMateApp()
    except storage.StorageError as exc:
        print(f"sshmate: {exc}", file=sys.stderr)
        sys.exit(1)

    connection = app.run()
    if connection:
        try:
            cmd = build_ssh_command(connection)
        except ValueError as exc:
            print(f"sshmate: {exc}", file=sys.stderr)
            sys.exit(1)
        try:
            os.execvp("ssh", cmd)
        except FileNotFoundError:
            print("sshmate: 'ssh' executable not found in PATH.", file=sys.stderr)
            sys.exit(1)
