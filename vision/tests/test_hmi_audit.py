from __future__ import annotations

import json
from pathlib import Path

from hmi_server import WebHmiServer

PASSWORD = "clave-de-prueba"
SHOWN = 50  # registros que la HMI mantiene en memoria (minimo de max_history)


def seed_audit(folder: Path, count: int) -> Path:
    path = folder / "auditoria_inspecciones.jsonl"
    rows = [
        {"id": f"r{i}", "date": "2026-12-01", "timestamp": "10:00:00", "label": "cilindro_ok", "n40_5": 2 + i % 2}
        for i in range(count)
    ]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def ids_in(path: Path) -> list[str]:
    return [json.loads(line)["id"] for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def authorized_client(server: WebHmiServer):
    client = server.app.test_client()
    token = client.post("/api/auth", json={"password": PASSWORD}).get_json()["token"]
    return client, {"X-Admin-Token": token}


def test_should_keep_older_records_on_disk_when_one_record_is_deleted(tmp_path: Path) -> None:
    audit = seed_audit(tmp_path, 60)
    server = WebHmiServer(log_dir=tmp_path, admin_password=PASSWORD, max_history=SHOWN)
    client, headers = authorized_client(server)

    response = client.post("/api/history/delete", json={"ids": ["r59"]}, headers=headers)

    assert response.status_code == 200
    assert ids_in(audit) == [f"r{i}" for i in range(59)]


def test_should_delete_only_the_listed_records_that_match_the_filter(tmp_path: Path) -> None:
    audit = seed_audit(tmp_path, 60)
    server = WebHmiServer(log_dir=tmp_path, admin_password=PASSWORD, max_history=SHOWN)
    client, headers = authorized_client(server)

    client.post("/api/history/delete", json={"n40_5": "3"}, headers=headers)

    not_listed = [f"r{i}" for i in range(10)]
    listed_and_ok = [f"r{i}" for i in range(10, 60) if i % 2 == 0]
    assert ids_in(audit) == not_listed + listed_and_ok
    assert all(row["n40_5"] == 2 for row in client.get("/api/history").get_json())


def test_should_empty_the_file_when_the_whole_history_is_cleared(tmp_path: Path) -> None:
    audit = seed_audit(tmp_path, 60)
    server = WebHmiServer(log_dir=tmp_path, admin_password=PASSWORD, max_history=SHOWN)
    client, headers = authorized_client(server)

    client.post("/api/history/clear", headers=headers)

    assert ids_in(audit) == []
    assert client.get("/api/history").get_json() == []


def test_should_append_each_inspection_to_the_file(tmp_path: Path) -> None:
    audit = seed_audit(tmp_path, 2)
    server = WebHmiServer(log_dir=tmp_path, admin_password=PASSWORD, max_history=SHOWN)

    entry = server.record_inspection(num_orden=7, num_pallet=3, label="cilindro_ok", code=1, n40_5=2)

    assert ids_in(audit) == ["r0", "r1", entry["id"]]


def test_should_refuse_to_delete_without_authorization(tmp_path: Path) -> None:
    audit = seed_audit(tmp_path, 3)
    server = WebHmiServer(log_dir=tmp_path, admin_password=PASSWORD, max_history=SHOWN)

    response = server.app.test_client().post("/api/history/delete", json={"ids": ["r0"]})

    assert response.status_code == 403
    assert ids_in(audit) == ["r0", "r1", "r2"]
