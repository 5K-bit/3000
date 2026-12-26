import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from typer.testing import CliRunner

from three_thousand import cli

runner = CliRunner()
EVENT_TYPE = re.compile(r"^[a-z0-9]+(?:[._-][a-z0-9]+)+$")  # OBEOS contract rule


@pytest.fixture
def obeos_server():
    received = []
    status = {"code": 201}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received.append((self.path, json.loads(body)))
            self.send_response(status["code"])
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/events/v1/publish", received, status
    server.shutdown()


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("OBEOS_EVENT_URL", raising=False)
    monkeypatch.setenv("OBEOS_DELIVERY_DB", str(tmp_path / "queue.sqlite3"))


def test_health_ok_without_camera_or_obeos() -> None:
    result = runner.invoke(cli.app, ["health", "--json"])
    assert result.exit_code == 0, result.stdout
    report = json.loads(result.stdout)
    assert report["healthy"] and report["store"] == "ok"
    assert report["event_delivery"]["state"] == "disabled"


def test_health_unreachable_obeos_is_not_unhealthy(monkeypatch) -> None:
    monkeypatch.setenv("OBEOS_EVENT_URL", "http://127.0.0.1:9/events/v1/publish")
    result = runner.invoke(cli.app, ["health", "--json"])
    assert result.exit_code == 0
    assert json.loads(result.stdout)["event_delivery"] == {
        "state": "idle", "pending": 0, "queue": json.loads(result.stdout)["event_delivery"]["queue"],
    }


def test_health_unreadable_queue_is_unhealthy(monkeypatch, tmp_path) -> None:
    bad = tmp_path / "queue.sqlite3"
    bad.write_bytes(b"this is not a sqlite database" * 100)
    monkeypatch.setenv("OBEOS_EVENT_URL", "http://127.0.0.1:9/x")
    result = runner.invoke(cli.app, ["health", "--json"])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["event_delivery"]["state"] == "offline"


def test_health_store_failure_is_unhealthy(monkeypatch) -> None:
    def boom(self):
        raise OSError("disk")

    monkeypatch.setattr(cli.SQLiteStore, "initialize", boom)
    result = runner.invoke(cli.app, ["health", "--json"])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["store"].startswith("error")


def test_publish_test_sends_valid_synthetic_envelope(obeos_server) -> None:
    url, received, _ = obeos_server
    result = runner.invoke(cli.app, ["publish-test", "--url", url])
    assert result.exit_code == 0, result.stdout
    (path, envelope), = received
    assert path == "/events/v1/publish"
    assert envelope["contract_version"] == "1.0"
    assert envelope["source"] == "project3000"
    assert EVENT_TYPE.fullmatch(envelope["event_type"])
    assert envelope["payload"]["synthetic"] is True
    assert envelope["event_id"] in result.stdout


def test_publish_test_reads_env_var(obeos_server, monkeypatch) -> None:
    url, received, _ = obeos_server
    monkeypatch.setenv("OBEOS_EVENT_URL", url)
    assert runner.invoke(cli.app, ["publish-test"]).exit_code == 0
    assert len(received) == 1


def test_publish_test_fails_when_rejected(obeos_server) -> None:
    url, _, status = obeos_server
    status["code"] = 500
    assert runner.invoke(cli.app, ["publish-test", "--url", url]).exit_code == 1


def test_publish_test_fails_when_unreachable() -> None:
    assert runner.invoke(cli.app, ["publish-test", "--url", "http://127.0.0.1:9/x"]).exit_code == 1


def test_publish_test_requires_endpoint() -> None:
    result = runner.invoke(cli.app, ["publish-test"])
    assert result.exit_code == 1
    assert "OBEOS_EVENT_URL" in result.stdout
