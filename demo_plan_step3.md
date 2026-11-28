# Kestrel Demo Project Plan

## Step 3: Make the Robot Simulation Understandable

### Current State of the Simulation

The K1 quadruped simulation uses MuJoCo with a heightfield terrain, 12-DOF legs, and the CPG trot controller. The visuals are functional but not demo-ready out of the box.

### Improvements Needed for Novice Understanding

**1. Make robots visually distinct and easy to follow**
- Current: All four legs look similar; the torso is simple
- Improvement: Add color differentiation to each leg (FL=red, FR=green, RL=blue, RR=orange). Add a distinct torso color. Add visible joint markers.
- Visual rationale: A novice can track "the left leg is moving" vs "the right leg is moving" without explanation.

**2. Make the environment clean, attractive, and readable**
- Current: Heightfield terrain, floor grid, simple lighting
- Improvement: 
  - Add a clear floor boundary visible to the novice
  - Use a muted grid (not bright) so the robot stands out
  - Add soft ambient lighting, not harsh
  - Remove unnecessary visual elements (remove the "head" geom if it's distracting, or simplify it)
  - Ensure the terrain texture is subtle, not distracting

**3. Clearly show the task objective**
- Current: The task is "walk 2.0 m forward in 8s" but this isn't visually apparent
- Improvement:
  - Add a clear start zone (marked floor area, x < 0.4 m flat zone as already in the code)
  - Add a clear destination marker (a small goal icon or goal line at x ≈ 2.0 m)
  - Add a distance bar showing progress from start to goal
  - Label the task: "Walk 2 meters" in small on-screen text for the first 10 seconds

**4. Show relevant objects, obstacles, or task elements**
- Current: Optional obstacle, optional payload
- Improvement for the demo:
  - Include a small step obstacle (0.05m height) that the robot must navigate over
  - This visualizes "real world has structure" without making the task impossibly hard
  - Or include a small payload (0.5 kg) on the torso to show "the robot carries something"
  - Choose one: I'll include a small step (0.05m) as it's more visually interesting

**5. Make important robot actions visually obvious**
- Current: Robot moves; if it falls, we see it fall
- Improvement:
  - Add a "last action" arrow: when Kestrel's residual policy applies a corrective torque, show a brief arrow indicating the corrective direction
  - Add distinct fall animation: when the robot falls, it tips to one side slowly (not instant), so the novice can see "it's losing balance"
  - Add a "recovery" visual: when the residual policy successfully corrects, the robot steadies upright more quickly than the baseline

**6. Show task progress and completion**
- Current: Distance is in the metadata, not visible
- Improvement:
  - On-screen distance counter: "0.0 m / 2.0 m" that updates in real time
  - When the robot walks 2.0 m, celebrate with a brief visual cue (the goal line lights up, a "task complete" text appears for 2 seconds)
  - When the robot falls, show "task incomplete" for 2 seconds

**7. Use clear visual feedback for success, failure, and recovery**
- Success: Robot crosses the 2.0 m line → "task complete" → green checkmark appears
- Failure: Robot falls → "fall" → red X appears → the robot tips over in slow motion
- Recovery: The residual policy corrects the robot → the robot gradually returns to upright → the distance counter keeps increasing

**8. Avoid clutter, tiny labels, unnecessary panels, and confusing technical terminology**
- No code panels visible during the demo
- No MuJoCo internal names
- No joint angle readouts
- No technical annotations
- Use natural language only: "the robot is walking," "the robot is recovering," "the task is complete"

### Making the Simulation's Intelligence Legible

The judge should be able to see the relationship between what the robot observes, the decision it makes, and the action it takes.

**Visual flowchart approach**:
1. **What the robot sees**: Simplified observation display. Not raw sensor data. Maybe just "tilt angle" and "distance traveled" as simple gauges.
2. **The decision**: When the residual policy decides to apply corrective torque, a subtle visual cue—a arrow or color change—shows "the agent is correcting."
3. **The action**: The robot's response. If the correction works, the robot steadies. If not, it falls.

**Specific visual additions**:
- **Left gauge**: "Tilt" — a semicircular bar, 0° at bottom, 90° at top. Red zone when tilt > 60° (the fall threshold). The baseline robot quickly enters the red zone. The corrected robot stays in green.
- **Right gauge**: "Distance" — a bar from 0 to 2.0 m. Fills as the robot walks. When it reaches 2.0 m, the goal line lights.
- **Center**: The robot simulation. When the residual policy applies a corrective force, a brief green arrow appears at the torso showing the correction direction. When the baseline has no correction, no arrow appears.

### If the Current Task Is Too Complicated

The current task (walk 2m, recover from push) is actually well-suited for the demo. It's short enough to complete in ~5-7 minutes of simulation time, long enough to show the problem and the solution. I'll simplify by:

- Removing the optional payload (keeps focus on the push recovery)
- Including a single step obstacle (0.05m) that the robot steps over during the walk
- Using the "quick" profile (16 experiments, faster training)

### Demo-Specific Simulation Tweaks

I'll make these changes to the simulation code for the demo only (not the core project):

1. **Leg colors**: Add RGB colors per leg in the MJCF model
2. **Goal line**: Add a visual marker at x=2.0 m
3. **Distance gauge**: Add on-screen distance readout
4. **Tilt gauge**: Add on-screen tilt readout
5. **Corrective arrow**: Add brief arrow when residual policy applies force
6. **Step obstacle**: Include 0.05m step that the robot navigates

These changes are presentation-layer only. The core simulation remains unchanged. The `src/kestrel/sim/` directory keeps the real physics; the demo tweaks are in the rendering/UI layer.

### Next Step: Step 4 - Explain the Technology Without Overwhelming the Viewer