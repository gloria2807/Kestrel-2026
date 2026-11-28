# Kestrel Demo Project Plan

## Step 5: Show a Real, Complete Autonomous Run

### The Requirement
The main demo must show a genuine unattended run from task trigger to final outcome. No human touching the keyboard during execution. No prerecorded robot movements. No fabricated logs.

### The Approach: Full Pipeline Run with the Quick Profile

Given the 3-minute video constraint, I'll use the **quick profile** configuration, which caps the run at:
- 16 max experiments (vs. 60 in default)
- 12,000 training timesteps (vs. 400,000)
- 900s max run wall time (but will set lower for demo, ~300s)
- Faster bisection search (fewer probes per line)

This produces a complete pipeline in approximately 5-8 minutes of simulation time, which I'll condense for the video.

### The Complete Unattended Run Pipeline

**Phase 1: Task Trigger**
- The Sentinel (or CLI) starts the run upon incident ingestion
- The environment resets with the K1 robot
- The task: "Walk 2.0 m forward within 8 s episode without falling; recover from a push within 2.5 s"
- **No human interaction** after the trigger

**Phase 2: Baseline Establishment**
- 3 nominal baseline runs (shown briefly, ~30 sec condensed)
- The baseline CPG trot controller is verified: 100% pass rate on nominal, mean distance ~3.1 m
- This establishes the "before" benchmark

**Phase 3: Breaking Point Search (The "Search" Phase)**
- Kestrel probes 10 disturbance lines with severity bisection
- **Key moments to show**:
  - Push from left at increasing severity: robot falls at 175 N
  - Push from right at increasing severity: robot falls at 130 N
  - Slippery friction: robot fails at μ=0.45
  - All 10 breaking points bracketed in ~24 experiments
- **Visual**: Severity bars filling, experiment counter ticking

**Phase 4: Training (The "Train" Phase)**
- Kestrel trains a PPO residual policy on the failure scenarios
- **Key moments to show**:
  - Cost meter: experiments used / max experiments
  - Attempt 1: The gate evaluates; regressions detected → "Rejected"
  - Attempt 2: Policy improves, gate criteria met → "Promoted"
- **Important**: Show both the rejected and promoted attempts. This honesty is the differentiator. "The first attempt didn't pass the gate. The second did."

**Phase 5: Verification (The "Verify" Phase)**
- Paired baseline-candidate tests on identical scenarios
- Gate evaluation: McNemar p-value, nominal distance ratio, regression rate
- **Key moment**: The gate turns green. "Candidate promoted."

**Phase 6: Replay and Report**
- The run is replayed: 100% of experiments produce identical results
- The report displays: "7% → 79% failure reduction. All 10 breaking points located. Candidate promoted."
- The trace is written to `trace.jsonl` and `audit_events.json`

### What "Unattended" Means in Practice

| During the run, the following happen without human intervention: |
|---|
| The Sentinel/CLI starts the run |
| The environment resets |
| The baseline runs complete |
| The search probes each disturbance line |
| The training runs (PPO subprocess) |
| The verification runs (paired tests) |
| The kill switch is monitored (but not triggered) |
| The run finishes and the report is generated |

**The only human action**: Setting up the initial configuration and starting the run. After that, it's fully autonomous.

### What If the Run Fails?
If the candidate doesn't pass the gate, the run still finishes and the report reflects the actual result. The video would show:
- The search finding the breaking points
- Training attempts (possibly multiple)
- The gate rejecting the candidate
- The report showing "No candidate passed the gate. Baseline left in place."

This is still a valid and honest demo. It shows how the system works, even when the learned policy doesn't immediately succeed. And it's what actually happens in real robotics R&D.

### Recording Strategy

**Full recording**: I'll run the pipeline and record everything. In video editing:
- **Condense** baseline nominal runs (show 3 runs in ~5 seconds)
- **Condense** the search phase (show key breaking points, skip intermediate probes)
- **Show** training attempts at normal speed (the rejection/promotion decision is the payoff)
- **Show** verification and gate at normal speed
- **Show** the replay and report at normal speed
- **Use time-lapse** (with visible clock) for any segment that would otherwise exceed the 3-minute limit

**The 3-minute structure**:
- 0:00–0:45: Task trigger + baseline
- 0:45–1:30: Search phase (breaking points)
- 1:30–2:15: Training (attempt 1 rejected, attempt 2 promoted)
- 2:15–2:45: Verification + promotion
- 2:45–3:00: Replay + report + closing narration

### Verifying the Run Is Unattended

After the run completes, I'll verify:
- No `pyautogui` or similar automation files were executed
- No keyboard/mouse events were generated
- The kill_flag file was not written (or was, which is also valid—shows the safety system works)
- The trace.jsonl shows a continuous chain of tool calls from start to finish
- The experiments table in SQLite has the correct run_id and sequence

### If the Run Must Be Retried
If something goes wrong (exception, timeout, etc.), I'll:
1. Log the error
2. Restart the run from scratch
3. Record the new run
4. Never fabricate outcomes

The video will reflect the actual result, whether the candidate passes or fails the gate.

### Next Step: Step 6 - Make Every Judging Criterion Visible