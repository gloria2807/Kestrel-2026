"""Run pytest tests and report results."""

import sys
import subprocess

# Add src to path
sys.path.insert(0, r'src')

from fastapi.testclient import TestClient
from src.kestrel.api.app import app

client = TestClient(app)

# Run tests manually and count
tests = [
    ("Health check", lambda: client.get("/api/health").status_code == 200),
    ("Health JSON", lambda: client.get("/api/health").json()["ok"] is True),
    ("Metrics", lambda: client.get("/api/metrics").status_code == 200),
    ("Kill engage", lambda: client.post("/api/kill", json={"reason": "test"}).status_code == 200),
    ("Kill reset", lambda: client.post("/api/kill/reset", json={"reason": "reset test"}).status_code == 200),
    ("Python template", lambda: client.get("/python-template").status_code == 200),
    ("Template has ThreeJS", lambda: "THREE" in client.get("/python-template").text),
    ("Template has canvas", lambda: "<canvas" in client.get("/python-template").text),
    ("Template has startBtn", lambda: "startBtn" in client.get("/python-template").text),
]

passed = 0
failed = 0
for name, test in tests:
    try:
        result = test()
        if result:
            passed += 1
            print(f"  PASS: {name}")
        else:
            failed += 1
            print(f"  FAIL: {name}")
    except Exception as e:
        failed += 1
        print(f"  ERROR: {name} - {e}")

print(f"\nResults: {passed} passed, {failed} failed out of {len(tests)} tests")
sys.exit(0 if failed == 0 else 1)