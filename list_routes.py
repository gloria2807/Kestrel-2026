import sys
sys.path.insert(0, r'src')
from fastapi.testclient import TestClient
from src.kestrel.api.app import app

client = TestClient(app)
print("API Routes:")
for route in app.routes:
    methods = getattr(route, "methods", None)
    path = getattr(route, "path", "")
    if path and ("/api/" in path or path == "/"):
        m = ", ".join(sorted(methods)) if methods else "?"
        print(f"  {m:15} {path}")