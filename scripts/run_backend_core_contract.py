"""Run the existing Spring -> live FastAPI contract on loopback with no real credentials.
Invoke from core/: poetry run python ../scripts/run_backend_core_contract.py
The runner fails if the service is unavailable or JUnit skips the live tests.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
CLASS = "com.haksapick.chat.RealCoreHttpContractTest"
MIN_TESTS = 3


def request(url: str, token: str) -> tuple[int, bytes]:
    data = json.dumps({
        "message": "응", "preference_version": 0,
        "confirmed_preferences": {"conditions": []},
        "trace_id": "ci-readiness",
    }).encode("utf-8")
    req = Request(url, data=data, headers={
        "Content-Type": "application/json",
        "X-HaksaPick-Internal-Token": token,
    }, method="POST")
    try:
        with urlopen(req, timeout=2) as response:
            return response.status, response.read()
    except HTTPError as exc:
        return exc.code, exc.read()


def verify_report(report: Path) -> int:
    suite = ET.parse(report).getroot()
    cases = suite.findall("testcase")
    if len(cases) < MIN_TESTS or any(
        case.find(kind) is not None
        for case in cases for kind in ("skipped", "failure", "error")
    ):
        raise RuntimeError("Live contract tests missing, skipped, or failed")
    return len(cases)


def main() -> None:
    # Fresh loopback-only endpoint and an ephemeral process-local token.
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    token = secrets.token_urlsafe(32)
    url = f"http://127.0.0.1:{port}/internal/haksapick/interpret"
    env = dict(os.environ, HAKSAPICK_ENABLE_DEV_MOCK="1",
               HAKSAPICK_CORE_INTERNAL_TOKEN=token)
    env.pop("ANTHROPIC_API_KEY", None)
    env.pop("HAKSAPICK_CLAUDE_MODEL", None)
    report = ROOT / "backend" / "build" / "test-results" / "test" / f"TEST-{CLASS}.xml"
    report.unlink(missing_ok=True)
    with tempfile.TemporaryFile(mode="w+b") as log:
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.dev_mock:create_dev_app",
             "--factory", "--host", "127.0.0.1", "--port", str(port)],
            cwd=ROOT / "core", env=env, stdout=log, stderr=log,
        )
        try:
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError("FastAPI Mock exited before readiness")
                try:
                    status, body = request(url, token)
                    if status == 200 and json.loads(body).get("decision") == "no_change":
                        break
                except (URLError, TimeoutError):
                    pass
                time.sleep(.25)
            else:
                raise RuntimeError("FastAPI Mock did not become ready")
            status, _ = request(url, "wrong-" + secrets.token_hex(12))
            if status != 401:
                raise RuntimeError("FastAPI rejected-token check failed")
            print("PASS: live FastAPI readiness and wrong-token rejection", flush=True)
            command = [str(ROOT / "backend" / ("gradlew.bat" if os.name == "nt" else "gradlew")),
                       "--no-daemon", "test", "--tests", CLASS, "--rerun-tasks"]
            subprocess.run(command, cwd=ROOT / "backend",
                           env=dict(env, B_TEST_CORE_URL=url, B_TEST_CORE_TOKEN=token),
                           check=True, timeout=360)
            count = verify_report(report)
            print(f"PASS: {count} live Spring-to-FastAPI JUnit tests, zero skipped", flush=True)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    main()
