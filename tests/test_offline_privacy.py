from __future__ import annotations

import ast
from pathlib import Path

FORBIDDEN_IMPORTS = {
    "requests",
    "urllib",
    "urllib3",
    "http",
    "httpx",
    "aiohttp",
    "websocket",
    "websockets",
    "socket",
    "ftplib",
    "smtplib",
    "telnetlib",
    "xmlrpc",
    "boto3",
    "googleapiclient",
    "sentry_sdk",
    "posthog",
}


def test_runtime_source_does_not_import_network_or_telemetry_libraries():
    """Verifica statica: il codice applicativo non importa librerie di rete."""

    source_dir = Path(__file__).resolve().parents[1] / "src" / "medical_ocr"
    violations: list[str] = []
    files = sorted(source_dir.rglob("*.py"))
    assert len(files) > 15
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root in FORBIDDEN_IMPORTS:
                        violations.append(f"{path.relative_to(source_dir)}:{node.lineno} import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                module = (node.module or "").split(".")[0]
                if module in FORBIDDEN_IMPORTS:
                    violations.append(f"{path.relative_to(source_dir)}:{node.lineno} from {node.module}")
    assert violations == []


def test_runtime_source_has_no_telemetry_or_external_api_endpoints():
    source_dir = Path(__file__).resolve().parents[1] / "src" / "medical_ocr"
    suspicious = [
        "https://",
        "http://",
        "telemetry",
        "analytics.track",
        "sentry",
        "google-analytics",
    ]
    hits: list[str] = []
    for path in source_dir.rglob("*.py"):
        text = path.read_text(encoding="utf-8").lower()
        for needle in suspicious:
            if needle in text:
                hits.append(f"{path.relative_to(source_dir)}: {needle}")
    assert hits == []

