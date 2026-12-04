from __future__ import annotations

from pathlib import Path

import pytest

from hmi_server import WebHmiServer


def test_should_not_accept_a_built_in_password(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HMI_ADMIN_PASS", raising=False)
    client = WebHmiServer(log_dir=tmp_path).app.test_client()

    response = client.post("/api/auth", json={"password": "admin1234"})

    assert response.status_code == 403
    assert "token" not in response.get_json()


def test_should_not_print_a_password_on_the_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HMI_ADMIN_PASS", raising=False)
    client = WebHmiServer(log_dir=tmp_path).app.test_client()

    page = client.get("/").get_data(as_text=True)

    assert "admin1234" not in page


def test_should_authorize_with_the_password_from_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HMI_ADMIN_PASS", "clave-del-laboratorio")
    client = WebHmiServer(log_dir=tmp_path).app.test_client()

    response = client.post("/api/auth", json={"password": "clave-del-laboratorio"})

    assert response.status_code == 200
    assert response.get_json()["token"]


def test_should_reject_a_wrong_password(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HMI_ADMIN_PASS", "clave-del-laboratorio")
    client = WebHmiServer(log_dir=tmp_path).app.test_client()

    response = client.post("/api/auth", json={"password": "otra"})

    assert response.status_code == 401
