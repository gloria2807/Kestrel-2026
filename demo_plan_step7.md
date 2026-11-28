# Kestrel Demo Project Plan

## Step 7: Improve the Actual Project to Support the Demo

### Overview
I need to make targeted improvements to the actual project code so the demo can reliably show:
- Live metrics (tilt, distance, experiment count)
- Kill switch end-to-end from the API
- Visual clarity in the simulation
- Integration between the Trap Pack classification and the demo narrative

These are genuine improvements, not presentation tricks. They make the system more inspectable and the demo more informative.

### 1. Add Live Metrics API Endpoint

The demo video will reference live system state. I'll add a `/api/metrics` endpoint that returns the current key metrics.

**Current state**: The API has `/api/health`, `/api/system`, `/api/events` (SSE). I'll add metrics to the SSE stream and a one-shot endpoint.

**Changes to `src/kestrel/api/app.py`**:

I need to integrate with the runner/sentinel state to expose current metrics. Let me check what state is available.

Actually, looking at the codebase, the runner and sentinel track metrics internally but don't expose them through the API yet. I need to add exposure.

Let me take a different approach: I'll add metrics tracking to the Runner class and expose them through the API.

Actually, for the demo, a simpler approach: I'll add a metrics dictionary to the run state that gets written to the report and is accessible via the API.

Let me take the pragmatic approach: I'll add metrics exposure to the runner, and the demo will query it.

First, let me check the current API structure: