# Kestrel Demo Project Plan

## Step 2: Build a Compelling Narrative

### Narrative Arc

**1. The human problem**
A robot that was working fine suddenly falls in production. Not because the task is impossible, but because the controller has an unhandled weakness. The team spends weeks debugging, revalidating, and losing confidence in their autonomous investment.

*Opening line idea*: "You programmed your robot to walk. You tested it in the simulator. It worked perfectly. Then, in production, a slight change in floor friction—and the robot falls. Weeks of debugging follow. Kestrel changes the story."

**2. Why the problem is difficult or costly**
Robot controllers are brittle. They work in controlled conditions but fail under real-world variation. The cost isn't just the fallen robot—it's the weeks of debugging, the revalidation, the lost productivity, and the doubt that creeps in about whether the system is safe to operate.

*Key insight*: The problem isn't that the robot can't walk. The problem is that we don't know where it will fail, and we have no systematic way to fix it.

**3. The idea behind Kestrel**
What if you could run a controlled campaign against your robot controller, find every weakness, train a correction, and prove it works—all automatically, without human approval at every step?

Kestrel is that agent. It systematically probes a robot controller's breaking points, trains a residual policy to correct them, and verifies the improvement with rigorous statistical testing.

**4. The robots entering the environment**
A 12-degree-of-freedom quadruped K1, simulated in MuJoCo. Starting from the baseline open-loop trot controller. The task: walk 2.0 m forward within 8 seconds without falling, and recover from a push within 2.5 seconds.

**5. Kestrel observing, deciding, and acting**
- **Search phase**: Kestrel probes 10 disturbance lines (pushes from all directions, slippery terrain, rough ground, obstacles, payloads, motor weakness). Using bisection + UCB1 bandit, it brackets the breaking point for each. In one real run: all 10 breaking points were found in 60 experiments.
- **Training phase**: Kestrel trains a PPO residual policy—zero-initialised, so the learned policy starts as the baseline and only deviates when the data supports it. The policy is trained in an isolated subprocess with wall-clock and kill-switch safeguards.
- **Verification phase**: Kestrel runs paired baseline-candidate tests on identical scenarios. The gate requires: +25% failure-rate improvement, no nominal degradation (distance ratio ≥0.85), ≤10% regression rate, and zero invalid physics states. McNemar exact test confirms the improvement is real.

**6. A meaningful result**
In one documented run: 60 experiments, 38 failure modes discovered across all 10 breaking points. Baseline failures improved from 7% to 79% on target scenarios. The candidate policy was promoted after attempt 2 successfully beat the gate. The baseline policy was left unchanged—the experiments are recorded, not erased.

**7. Evidence that the system is autonomous and reliable**
- Every experiment is recorded in trace.jsonl
- The kill switch can stop training mid-run
- The verification gate uses exact McNemar test on paired outcomes
- 67 tests pass; the Trap Pack harness runs blind with sandboxed side effects
- The sample report shows: attempt 1 rejected (regressions), attempt 2 promoted (7% → 79%)

**8. A memorable closing**
"The problem isn't that robots can't walk. The problem is that we don't know where they'll fail—and we've had no systematic way to fix it when they do. Kestrel finds the breaking point, trains the fix, and proves it works. No magic. No unverified claims. Just honest engineering that makes robots safer to operate."

*Closing line idea*: "The robots walk. The data proves it. And the difference between 'it might work' and 'we know it works' is what Kestrel provides."

### Psychology of Good Storytelling for This Demo

- **Make the stakes clear early**: The fallen robot, the weeks of debugging, the lost confidence. The novice feels this immediately.
- **Create curiosity about whether the task will succeed**: The audience wonders: "Will Kestrel actually find the fix? Will it pass the gate? Or will it get stuck, like so many AI projects?"
- **Show the problem before showing the solution**: We see the brittle controller fail. Then we see Kestrel systematically find and fix the weakness.
- **Let the robots' actual behavior provide the payoff**: The 3D robot falling under a push, the recovery, the learning curve, the gate turning green. These are real simulation outcomes, not animated shorts.
- **Make the outcome visible and satisfying**: The candidate policy now recovers from pushes that felled the baseline. The distance ratio is ≥0.85. The gate is green.
- **End with a memorable idea about why this matters**: "We've gone from 'the robot might walk' to 'we know the robot can handle real-world disturbances.' That's the difference between hoping and knowing."

### Narrative Voice
Conversational, confident, founder-to-founder. Not AI-generated pitch language. No "revolutionize," "paradigm-shifting," "game-changing." Just: "This is the problem. This is why it matters. This is what we built. This is what it does."

### Avoid
- Clichés about AI changing the world
- Empty hype about "autonomous agents"
- Excessive technical language ("policy gradient methods," "MuJoCo integration")
- Dramatic claims unsupported by the project ("Kestrel will transform your entire operation")
- Technical details deeper than what's needed for the judge to understand the core idea

### Key Story Beats (with timestamps for the 3-minute video)

| Beat | Duration | What the viewer sees | Narration |
|---|---|---|---|
| 1 | 0:00–0:15 | Opening frame: robot walking, then falling. Headline: "My robot fell in production." | "You programmed your robot to walk. You tested it in the simulator. It worked perfectly. Then, in production, a slight change in floor friction—and the robot falls." |
| 2 | 0:15–0:40 | The problem explained: weeks of debugging, revalidation, lost confidence. | "Weeks of debugging follow. Engineers ask: was it the friction? The payload? The motor temperature? The floor was different than we expected. Weeks go by. Confidence erodes. The robot stays grounded while we figure out what happened." |
| 3 | 0:40–1:00 | Introduction of Kestrel: the autonomous agent. | "What if you could run a controlled campaign against your robot controller, find every weakness, train a correction, and prove it works—all automatically? Kestrel is that agent." |
| 4 | 1:00–1:40 | The search phase: Kestrel probes the controller's breaking points. 3D robot simulation shows pushes from different directions. Severity bars fill in. | "Kestrel systematically probes the controller's limits. It bisections each disturbance line. It finds the exact severity where the robot falls. Push from the left? 175 N is the breaking point. Push from the front? 130 N. Every line is tested." |
| 5 | 1:40–2:10 | The training phase: PPO residual policy learns to correct the weakness. Cost meter ticks. Attempt 1: rejected for regressions. | "Kestrel trains a residual policy—zero-initialised, so every improvement is earned. Attempt 1: failures improve from 7% to 74%, but 4 previously passing scenarios break. The gate rejects. Attempt 2: 7% to 79%. 11 fixed. 0 broken. The gate turns green." |
| 6 | 2:10–2:35 | The verification phase: paired baseline-candidate test, gate criteria. McNemar p-value displayed. | "Verification uses paired outcomes on identical scenarios. The candidate must beat the baseline on every suite. Nominal distance ratio ≥0.85. Regression rate ≤10%. No invalid physics states. McNemar p = 0.00098. The gate promotes the candidate." |
| 7 | 2:35–2:55 | Kill switch demonstration: training stops, process killed. | "If needed, the kill switch stops training immediately. The process tree is terminated. No orphan processes. The system is safe to restart." |
| 8 | 2:55–3:00 | Closing: the robots walk. The difference between hoping and knowing. | "The robots walk. The data proves it. The difference between 'it might work' and 'we know it works' is what Kestrel provides." |

### Visual Storytelling Elements

- **Robot visuals**: The 3D K1 quadruped is the centerpiece. When it falls, we see it clearly. When it recovers, we see the difference.
- **Severity bars**: As Kestrel probes each disturbance line, a bar fills in from 0% (nominal) to 100% (failing). This makes the search phase legible without technical explanation.
- **Cost meter**: During training, a visual meter shows the training progress and how many experiments remain.
- **Gate status**: Large green/red indicator for whether the verification gate passes. Simple language: "Candidate promoted" or "Rejected for regressions."
- **Trace visibility**: Brief on-screen snapshot of trace.jsonl entries or audit events, showing the run is real and auditable.

### What Makes This Narrative Compelling

1. **The novice can feel the stakes**: Even without technical knowledge, the audience understands "robot fell → weeks of work → lost confidence."
2. **The problem is real, not invented**: Brittle controllers are a known pain point in robotics. We're not exaggerating.
3. **The solution is credible**: Kestrel's actual behavior (search → train → verify → gate) matches the narrative. We're not exaggerating the solution either.
4. **The payoff is earned**: Attempt 1 is rejected. Attempt 2 passes. The gate is strict. The improvement is real and documented.
5. **The closing idea lingers**: "The difference between hoping and knowing." This is a concept the audience can carry forward.

---
Continue to Step 3: Make the robot simulation understandable.