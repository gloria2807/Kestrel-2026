"""Test the /api/runs endpoint."""
import sys
sys.path.insert(0, r'src')
from fastapi.testclient import TestClient
from src.kestrel.api.app import app

client = TestClient(app)

print("=== POST /api/runs ===")
r = client.post("/api/runs", json={"profile": "quick"})
print(f"Status: {r.status_code}")
print(f"Response: {r.json()}")

print("\n=== GET /api/runs ===")
r = client.get("/api/runs")
print(f"Status: {r.status_code}")
if r.status_code == 200:
    print(f"Response: {r.json()}")