"""MJCF model of the K1 quadruped.

Twelve actuated joints (abduction, hip, knee per leg), a free-floating torso,
position servos with torque limits, a heightfield floor, and optional step,
payload and motor-strength changes. Every scenario parameter is a real physics
parameter in the generated XML, not a visual overlay.
"""
from __future__ import annotations

import functools

import mujoco
import numpy as np

from .scenario import Scenario

LEGS = ("FL", "FR", "RL", "RR")
LEG_SIGN = {"FL": (1, 1), "FR": (1, -1), "RL": (-1, 1), "RR": (-1, -1)}
JOINTS_PER_LEG = ("abd", "hip", "knee")
JOINT_NAMES = [f"{leg}_{joint}" for leg in LEGS for joint in JOINTS_PER_LEG]
NU = len(JOINT_NAMES)

TORSO_HALF = (0.24, 0.10, 0.05)
HIP_X, HIP_Y = 0.20, 0.10
THIGH_L, CALF_L = 0.20, 0.20
FOOT_R = 0.022

JOINT_RANGE = {"abd": (-0.6, 0.6), "hip": (-1.0, 2.0), "knee": (-2.6, -0.4)}
KP, KV = 70.0, 1.5
TORQUE_LIMIT = 33.0

TIMESTEP = 0.004
FRAME_SKIP = 5  # 50 Hz control

HF_CENTER = (3.0, 0.0)
HF_RX, HF_RY = 5.0, 3.0
HF_NCOL, HF_NROW = 201, 121
HF_ZMAX = 0.2

STAND_HIP = 0.72
STAND_KNEE = -1.44


def nominal_pose() -> np.ndarray:
    """Joint angles of the standing pose, in JOINT_NAMES order."""
    pose = []
    for _ in LEGS:
        pose += [0.0, STAND_HIP, STAND_KNEE]
    return np.array(pose)


def joint_limits() -> tuple[np.ndarray, np.ndarray]:
    low, high = [], []
    for _ in LEGS:
        for joint in JOINTS_PER_LEG:
            lo, hi = JOINT_RANGE[joint]
            low.append(lo)
            high.append(hi)
    return np.array(low), np.array(high)


def _leg_xml(leg: str) -> str:
    sx, sy = LEG_SIGN[leg]
    abd_lo, abd_hi = JOINT_RANGE["abd"]
    hip_lo, hip_hi = JOINT_RANGE["hip"]
    knee_lo, knee_hi = JOINT_RANGE["knee"]
    return f"""
      <body name="{leg}_hipbody" pos="{sx * HIP_X} {sy * HIP_Y} 0">
        <joint name="{leg}_abd" axis="1 0 0" range="{abd_lo} {abd_hi}"/>
        <geom name="{leg}_motor" type="cylinder" size="0.04 0.03" euler="1.5708 0 0" pos="0 {sy * 0.03} 0" mass="0.5" rgba="0.059 0.141 0.098 1"/>
        <body name="{leg}_thigh" pos="0 {sy * 0.07} 0">
          <joint name="{leg}_hip" axis="0 1 0" range="{hip_lo} {hip_hi}"/>
          <geom name="{leg}_thigh" type="capsule" fromto="0 0 0 0 0 {-THIGH_L}" size="0.026" mass="1.0" rgba="0.863 0.941 0.894 1"/>
          <body name="{leg}_calf" pos="0 0 {-THIGH_L}">
            <joint name="{leg}_knee" axis="0 1 0" range="{knee_lo} {knee_hi}"/>
            <geom name="{leg}_calf" type="capsule" fromto="0 0 0 0 0 {-CALF_L}" size="0.017" mass="0.3" rgba="0.122 0.239 0.184 1"/>
            <geom name="{leg}_foot" type="sphere" pos="0 0 {-CALF_L}" size="{FOOT_R}" mass="0.06" rgba="0.169 0.851 0.541 1"/>
          </body>
        </body>
      </body>"""


def build_xml(sc: Scenario) -> str:
    kp = KP * sc.motor_strength
    torque = TORQUE_LIMIT * sc.motor_strength
    legs = "".join(_leg_xml(leg) for leg in LEGS)
    actuators = "\n".join(
        f'    <position name="{joint}_act" joint="{joint}" kp="{kp:.3f}" '
        f'kv="{KV * sc.motor_strength:.3f}" forcerange="{-torque:.2f} {torque:.2f}"/>'
        for joint in JOINT_NAMES
    )
    obstacle = ""
    if sc.obstacle_height_m > 0.0:
        half = sc.obstacle_height_m / 2
        obstacle = (
            f'<geom name="obstacle" type="box" size="0.25 1.5 {half:.4f}" '
            f'pos="{sc.obstacle_x_m + 0.25:.3f} 0 {half:.4f}" '
            f'rgba="0.718 0.796 0.749 1" contype="1" conaffinity="2" '
            f'friction="{sc.friction} 0.02 0.01"/>'
        )
    payload = ""
    if sc.payload_kg > 0.0:
        payload = (
            f'<geom name="payload" type="box" size="0.08 0.07 0.04" '
            f'pos="{sc.payload_offset_m:.3f} 0 0.09" mass="{sc.payload_kg:.3f}" '
            f'rgba="0.631 0.361 0.027 1"/>'
        )
    return f"""
<mujoco model="kestrel_k1">
  <compiler angle="radian" autolimits="true"/>
  <option timestep="{TIMESTEP}" integrator="implicitfast"/>
  <default>
    <joint damping="0.4" armature="0.02"/>
    <geom contype="2" conaffinity="1" condim="3" friction="{sc.friction} 0.02 0.01"/>
  </default>
  <asset>
    <hfield name="terrain" nrow="{HF_NROW}" ncol="{HF_NCOL}" size="{HF_RX} {HF_RY} {HF_ZMAX} 0.1"/>
  </asset>
  <worldbody>
    <light pos="0 0 4" dir="0 0 -1"/>
    <geom name="floor" type="hfield" hfield="terrain" pos="{HF_CENTER[0]} {HF_CENTER[1]} 0" contype="1" conaffinity="2"
          friction="{sc.friction} 0.02 0.01" rgba="0.2 0.21 0.23 1"/>
    {obstacle}
    <body name="torso" pos="0 0 0.36">
      <freejoint name="root"/>
      <geom name="torso" type="box" size="{TORSO_HALF[0]} {TORSO_HALF[1]} {TORSO_HALF[2]}" mass="8.0" rgba="0.086 0.192 0.149 1"/>
      <geom name="head" type="box" size="0.04 0.07 0.035" pos="{TORSO_HALF[0] + 0.02} 0 0.01" mass="0.3" rgba="0.055 0.541 0.333 1"/>
      {payload}
      <site name="imu" pos="0 0 0"/>
      {legs}
    </body>
  </worldbody>
  <actuator>
{actuators}
  </actuator>
</mujoco>"""


def terrain_heights(roughness: float, seed: int) -> np.ndarray:
    """Smooth random bumps normalised to [0, roughness], flat near the start."""
    heights = np.zeros((HF_NROW, HF_NCOL), dtype=np.float64)
    if roughness <= 0:
        return heights
    rng = np.random.default_rng(seed)
    xs = np.linspace(HF_CENTER[0] - HF_RX, HF_CENTER[0] + HF_RX, HF_NCOL)
    ys = np.linspace(HF_CENTER[1] - HF_RY, HF_CENTER[1] + HF_RY, HF_NROW)
    grid_x, grid_y = np.meshgrid(xs, ys)
    for _ in range(6):
        cx = rng.uniform(0.8, 7.0)
        cy = rng.uniform(-2.0, 2.0)
        sx = rng.uniform(0.25, 0.9)
        sy = rng.uniform(0.25, 0.9)
        amp = rng.uniform(0.3, 1.0)
        heights += amp * np.exp(-(((grid_x - cx) ** 2) / (2 * sx**2) + ((grid_y - cy) ** 2) / (2 * sy**2)))
    heights -= heights.min()
    peak = heights.max()
    if peak > 0:
        heights *= roughness / peak
    heights[:, grid_x[0] < 0.4] = 0.0
    return heights


def build_model(sc: Scenario) -> mujoco.MjModel:
    """Compile the model, with a cache keyed by the full scenario."""
    import json

    cache_key = json.dumps(sc.to_dict(), sort_keys=True)
    return _compile(cache_key)


@functools.lru_cache(maxsize=64)
def _compile(cache_key: str) -> mujoco.MjModel:
    import json

    sc = Scenario.from_dict(json.loads(cache_key))
    model = mujoco.MjModel.from_xml_string(build_xml(sc))
    heights = terrain_heights(sc.terrain_roughness_m, sc.seed)
    model.hfield_data[:] = heights.ravel()
    return model
