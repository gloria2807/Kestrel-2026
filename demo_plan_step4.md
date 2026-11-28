# Kestrel Demo Project Plan

## Step 4: Explain the Technology Without Overwhelming the Viewer

### The Core Concept: "A Systematic Tune-Up for Robot Controllers"

The simplest way to think about Kestrel: **It's a controlled tune-up for a robot controller.**

Just as a car mechanic might systematically test your car's performance, find the conditions where it runs poorly, and then make a targeted adjustment, Kestrel does the same for robot controllers.

### Explaining the Key Technology Concepts

**1. What the robot perceives**
*Not technical jargon*: The robot has sensors that tell it how it's sitting. Is it tilting? Are its feet slipping? How far has it walked? Kestrel watches these sensors continuously.

*Analogy*: "It's like the robot has a good sense of balance and a odometer. It knows when it's starting to tip, and it knows how far it's gone."

**2. How it decides what to do**
*The baseline*: The robot has a basic controller—the default way it walks. Think of it like learning to walk: at first, you just move your legs in a basic pattern.

*The learned correction*: Kestrel adds a second layer. It's like adding a small adjustment to your walking pattern when the ground isn't perfectly flat. The key: the adjustment starts at zero. Nothing changes at first. Only when Kestrel sees that the adjustment helps does it keep it.

*Analogy*: "Like a chef tasting soup. They start with the original recipe. Then they add a pinch of salt. If it tastes better, they keep the pinch. If not, they stop. Kestrel does the same: add a small correction, test it, keep it only if it actually improves things."

**3. How it takes action**
The robot has 12 joints. Kestrel doesn't redesign the whole walking pattern. It adds small corrections to the existing pattern—like tiny nudges to the hip and knee joints to keep the robot balanced.

*Analogy*: "The robot has its own walking rhythm. Kestrel adds a metronome beat that's in sync—only when it actually helps the robot stay upright."

**4. How it knows if the action worked**
Kestrel measures two things:
- **Distance**: Is the robot getting forward?
- **Tilt**: Is the robot staying upright?

If the distance increases and the tilt decreases, Kestrel keeps the correction. If not, it tries something else or stops.

*Analogy*: "Like a driver watching the speedometer and the road. If you're moving forward and staying in your lane, you keep doing what you're doing. If you're drifting, you correct."

**5. What happens when something goes wrong**
If the robot starts to fall, Kestrel has two options:
1. Apply a corrective nudge (if the learned policy knows what to do)
2. Engage the kill switch (stop everything safely)

The system is designed to fail safe. If anything goes wrong that the learned policy can't handle, it stops.

*Analogy*: "Like a car with stability control. If the system detects a slide it can't handle, it applies the brakes. The car slows down. No crash. The driver takes over."

### What Not to Explain in the Video
- MuJoCo physics engine details
- PPO algorithm mathematics
- Stable-Baselines3 architecture
- PyTorch tensors or GPU/CPU details
- The 12-joint structure
- The reward function
- The simulation timestep (4 ms)

### The 30-Second Elevator Pitch
"No existing robot controller works perfectly in the real world. Floor changes, payload variations, motor wear—these make controllers fail unexpectedly. Kestrel is an autonomous agent that finds those weaknesses, trains a correction, and proves the fix works. It's like a systematic tune-up for your robot controller. No guesswork. No unverified claims. Just data."

### On-Screen Text Guidelines
If I add any text during the video:
- Maximum 2 words per line
- Maximum 2 lines on screen at once
- Never technical abbreviations without spelling them out first
- Use the narrator's words as the primary explanation; text is supplemental

### Narration Style
- **Concise**: 120 words per minute maximum
- **Natural**: Speak as if explaining to a colleague, not reading a script
- **Concrete**: "The robot tilts" not "The robot's tilt angle exceeds the stability threshold"
- **Confident**: "Kestrel finds the breaking point" not "Kestrel may possibly identify potential failure modes"

### The Technology in 3 Visuals
I'll include at most 3 on-screen visuals to explain the technology:

1. **The baseline vs. corrected robot**: Two side-by-side simulations. Left: baseline robot tilting over. Right: corrected robot staying upright. Minimal text: "Baseline" / "With Kestrel."

2. **The search progress**: A bar showing which disturbance lines have been tested and their severity levels. "Testing push from left... 40% severity... failure. Testing push from front... 60% severity... still passing."

3. **The verification gate**: A simple pass/fail display. "All suites pass → Candidate promoted." Or "Regression detected → Rejected." With one-sentence explanation below.

### Next Step: Step 5 - Show a Real, Complete Autonomous Run