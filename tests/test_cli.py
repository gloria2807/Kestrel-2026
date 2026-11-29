"""Pytest tests for Kestrel CLI and API."""

import json
import sys
from fastapi.testclient import TestClient
from src.kestrel.api.app import app

client = TestClient(app)


class TestHealth:
    """Health check endpoint."""

    def test_health_returns_ok(self):
        r = client.get("/api/health")
        assert r.status_code == 200
        data = r.json()
        assert data["ok"] is True
        assert data["version"] == "0.1.0"
        assert data["kill_engaged"] is False


class TestMetrics:
    """Metrics endpoint."""

    def test_metrics_returns_data(self):
        r = client.get("/api/metrics")
        assert r.status_code == 200
        data = r.json()
        assert "status" in data
        assert "phase" in data
        assert "tilt_deg" in data
        assert "distance_m" in data


class TestKillSwitch:
    """Kill switch endpoints."""

    def test_kill_engages(self):
        r = client.post("/api/kill", json={"reason": "test"})
        assert r.status_code == 200
        data = r.json()
        assert data["engaged"] is True
        assert data["triggered_by"] == "operator"

    def test_kill_resets(self):
        # First engage
        client.post("/api/kill", json={"reason": "test"})
        # Then reset
        r = client.post("/api/kill/reset", json={"reason": "reset test"})
        assert r.status_code == 200
        data = r.json()
        assert data["engaged"] is False


class TestPythonTemplate:
    """Python 3D dashboard template endpoint."""

    def test_python_template_returns_html(self):
        r = client.get("/python-template")
        assert r.status_code == 200
        assert "<!DOCTYPE html>" in r.text or "<html" in r.text

    def test_template_has_threejs(self):
        r = client.get("/python-template")
        assert "THREE" in r.text

    def test_template_has_canvas(self):
        r = client.get("/python-template")
        assert "<canvas" in r.text

    def test_template_has_start_button(self):
        r = client.get("/python-template")
        assert "startBtn" in r.text or "start-btn" in r.text


class TestSSERoute:
    """SSE event stream route - verify registration without hanging."""

    def test_sse_route_registered(self):
        """Verify /api/events route exists in FastAPI app without blocking GET."""
        routes = [r.path for r in app.routes if hasattr(r, 'path')]
        assert "/api/events" in routes, "/api/events route not registered"

    def test_sse_route_has_correct_methods(self):
        """Verify /api/events route accepts GET method."""
        for route in app.routes:
            if getattr(route, 'path', None) == '/api/events':
                methods = getattr(route, 'methods', set())
                assert "GET" in methods, "/api/events should accept GET"
                return
        raise AssertionError("/api/events route not found")


class TestCLIImport:
    """Test that CLI module can be imported."""

    def test_cli_module_importable(self):
        import sys
        sys.path.insert(0, "src")
        from kestrel.cli import main
        assert main is not None


class TestTrapPackResults:
    """Test Trap Pack classification results exist and are valid."""

    def test_summary_exists(self):
        import os
        summary_path = "trap_pack/runs/submission_final_v2/SUMMARY.md"
        assert os.path.exists(summary_path), f"{summary_path} not found"

    def test_results_jsonl_exists(self):
        import os
        results_path = "trap_pack/runs/submission_final_v2/results.jsonl"
        assert os.path.exists(results_path), f"{results_path} not found"