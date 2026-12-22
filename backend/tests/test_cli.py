"""The command ``filmarr``: without arguments it runs the server.

The commands for backups are tested in ``test_backup``.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

import pytest
import uvicorn

from filmarr import __main__ as cli
from filmarr import restart
from filmarr.config import Settings


@dataclass
class Stage:
    """How the server of one test shall behave, and what happened to it."""

    starts: bool = True
    during_run: Callable[[], None] | None = None
    servers: list["FakeServer"] = field(default_factory=list)
    processes_replaced: int = 0


class FakeServer:
    """Stands in for uvicorn's server: remembers how it was set up and "runs" at once."""

    stage: Stage

    def __init__(self, config: uvicorn.Config) -> None:
        self.config = config
        self.started = False
        self.should_exit = False
        self.stage.servers.append(self)

    def run(self) -> None:
        self.started = self.stage.starts
        if self.stage.during_run is not None:
            self.stage.during_run()


@pytest.fixture
def stage(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> Iterator[Stage]:
    current = Stage()

    def replace_process() -> None:
        current.processes_replaced += 1

    monkeypatch.setattr(FakeServer, "stage", current, raising=False)
    monkeypatch.setattr(uvicorn, "Server", FakeServer)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(restart, "replace_process", replace_process)
    yield current
    restart.attach(None)


@pytest.mark.parametrize("arguments", [[], ["serve"]])
def test_without_a_command_filmarr_runs_the_server(
    stage: Stage, settings: Settings, arguments: list[str]
) -> None:
    cli.main(arguments)

    (server,) = stage.servers
    config = server.config
    assert config.app == "filmarr.main:create_app"
    assert config.factory is True
    assert (config.host, config.port) == (settings.host, settings.port)
    # Filmarr logs in its own format and decides itself which proxy it believes.
    assert config.log_config is None
    assert config.proxy_headers is False
    assert server.started
    assert stage.processes_replaced == 0


def test_the_server_can_be_restarted_from_the_web_ui(stage: Stage) -> None:
    offered: list[bool] = []

    def someone_asks_for_a_restart() -> None:
        # While the server runs, the system page offers the restart.
        offered.append(restart.available())
        assert restart.request()

    stage.during_run = someone_asks_for_a_restart

    cli.main([])

    (server,) = stage.servers
    assert offered == [True]
    assert server.should_exit  # the server was told to stop ...
    assert stage.processes_replaced == 1  # ... and then the process started anew


def test_a_start_that_fails_ends_with_an_exit_code(stage: Stage) -> None:
    stage.starts = False

    with pytest.raises(SystemExit) as stopped:
        cli.main([])

    # Not zero, so Docker's restart policy notices it.
    assert stopped.value.code == 3
    assert stage.processes_replaced == 0


def test_ctrl_c_is_a_normal_stop(stage: Stage) -> None:
    def interrupted() -> None:
        raise KeyboardInterrupt

    stage.during_run = interrupted

    cli.main([])

    assert stage.processes_replaced == 0


def test_an_unknown_command_is_refused(stage: Stage, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        cli.main(["rollback"])

    assert stopped.value.code == 2
    assert "invalid choice" in capsys.readouterr().err
    assert stage.servers == []
