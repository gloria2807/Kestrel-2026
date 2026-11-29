import sys
sys.path.insert(0, r'src')
from fastapi.testclient import TestClient
from src.kestrel.api.app import app

client = TestClient(app)
r = client.get('/python-template')
html = r.text

print('Status:', r.status_code)
print('Three.js loaded:', 'three.min.js' in html)
print('startBtn declared:', 'const startBtn' in html)
print('startApi call:', 'api/runs' in html)
print('All checks pass:', 'three.min.js' in html and 'const startBtn' in html and 'api/runs' in html)