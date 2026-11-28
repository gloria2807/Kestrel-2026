# Kestrel Demo Project Plan

## Step 1: Find the Emotional Pain Point

### The Problem: Brittle Robot Controllers
Imagine you've programmed a robot to walk. You've tested it in the simulator. It moves smoothly across the floor, maintaining balance, reaching its destination. You feel confident.

Then, in the real world, something unexpected happens. A slight change in floor friction. A pedestrian walking nearby. A gentle bump as the robot navigates a crowded space. And suddenly—without warning—the robot falls.

Not because the task is too hard. Not because the hardware is broken. But because the controller has one weakness it was never designed to handle.

### The Human Consequences
When a robot controller fails in production, the costs are real:

- **Safety incidents**: A falling robot can injure people or damage equipment. The floor was wet. The payload was slightly different. The motor temperature was higher than expected.
- **Downtime**: Engineering teams spend weeks debugging. "We saw the robot tilt left, but we're not sure if it was the friction or the payload offset."
- **Lost confidence**: Operators stop trusting autonomous systems. "We can't risk running it again until we understand what happened."
- **Missed opportunities**: The robot is grounded. A delivery robot can't deliver. A inspection robot can't inspect. Revenue stops.
- **Revalidation expense**: Every fix requires a new round of safety certification, simulation testing, and field trials. Tens of thousands of dollars, months of schedule.

For the robotics team, it's personal. They've invested months of work. They've seen the robot succeed. They hate seeing it fail unexpectedly.

### Who Experiences This?
- **Robotics engineers**: Who've seen a controller fail in production and had to debug why
- **Engineering managers**: Who've budgeted for unexpected revalidation cycles
- **Operations teams**: Who rely on robots to get work done and lose confidence when they fail
- **Any organization using legged robots in production**: Where controller brittleness is a hidden cost

### Why Hand This Task Over to Kestrel?
Because Kestrel doesn't just make the robot walk better. Kestrel:

1. **Honestly finds the breaking points**: It probes the controller's limits, bisects to the exact severity where failure occurs, and documents every failure mode.
2. **Trains a correction**: It learns a residual policy that compensates for the weakness—starting from zero, so any improvement is attributable to learning, not lucky initialization.
3. **Proves it works**: Using paired verification with exact McNemar testing, it demonstrates the candidate policy outperforms the baseline without hiding regressions.
4. **Leaves an auditable trace**: Every decision, experiment, and outcome is recorded. A judge can reconstruct the entire run.

The "it says no, then says yes" story: Attempt 1 improved failures from 7% to 74%, but 4 previously passing scenarios broke → rejected. Attempt 2 improved from 7% to 79%, with 11 fixed / 0 broken on targets → promoted.

### The Emotional Stakes
The robot operator who needs their robot to work reliably in the real world, not just in simulation. The engineer who's been burned by a controller that fails unexpectedly. The team that needs confidence their robot is safe enough to operate.

**This is the problem Kestrel solves.** And this is why someone would genuinely want to hand this task over to an autonomous agent.

---
Continue to Step 2: Build a compelling narrative.