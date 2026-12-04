from __future__ import annotations

from pathlib import Path

import hmi_server
from hmi_server import WebHmiServer, resolve_log_dir


def test_should_keep_a_relative_log_folder_next_to_the_code(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    assert resolve_log_dir("logs") == Path(hmi_server.__file__).resolve().parent / "logs"


def test_should_respect_an_absolute_log_folder(tmp_path: Path) -> None:
    assert resolve_log_dir(tmp_path / "registros") == tmp_path / "registros"


def test_should_write_the_audit_file_in_the_resolved_folder(tmp_path: Path) -> None:
    server = WebHmiServer(log_dir=tmp_path / "registros")

    assert server.audit_path == tmp_path / "registros" / "auditoria_inspecciones.jsonl"
    assert server.audit_path.parent.is_dir()
