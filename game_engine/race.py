"""Fixed 30 Hz GeoPoyga replay. Only control inputs come from the client."""

import itertools
import json
import math
from pathlib import Path

COURSES = json.loads(
    (Path(__file__).resolve().parents[1] / "frontend/routes.json").read_text()
)
REGION = json.loads(
    (Path(__file__).resolve().parents[1] / "frontend/region.json").read_text()
)
# Index border edges by 128 m strips. Each replay runs thousands of ticks.
EDGES = {}
for ring in REGION["rings"]:
    for (x1, z1), (x2, z2) in itertools.pairwise(ring):
        for band in range(
            math.floor(min(z1, z2) / 128), math.floor(max(z1, z2) / 128) + 1
        ):
            EDGES.setdefault(band, []).append((x1, z1, x2, z2))


def inside(x, z):
    yes = False
    for a, b, c, d in EDGES.get(math.floor(z / 128), ()):
        if (b > z) != (d > z) and x < (c - a) * (z - b) / (d - b) + a:
            yes = not yes
    return yes


HZ = 30
# Controls: left/neutral/right, in cruise, turbo and brake modes.
KEYS = "012345678"


def initial(route):
    x, z = route["start"]
    gx, gz, _ = route["gates"][0]
    return {
        "x": x,
        "z": z,
        "yaw": math.atan2(gx - x, z - gz),
        "speed": 0,
        "energy": 100,
        "elapsed": 0,
        "gate": 0,
        "penalty": 0,
        "hit": -1,
    }


def advance(s, course, code):
    turn = code % 3 - 1
    boost = 3 <= code <= 5 and s["energy"] >= 1
    brake = code >= 6
    s["elapsed"] += 1
    s["energy"] = min(100, s["energy"] + (-1 if boost else 0.15))
    i = s["gate"]
    gx, gz, _ = course["gates"][i]
    a = math.atan2(gx - s["x"], s["z"] - gz) - s["yaw"]
    delta = math.atan2(math.sin(a), math.cos(a))
    if turn:
        s["yaw"] += turn * (2.3 if brake else 1.65) / HZ
    elif abs(delta) < 0.22:
        s["yaw"] += delta * 0.13
    speed = 14 if brake else (95 if boost else 55)
    s["speed"] += (speed - s["speed"]) * 0.12
    x = s["x"] + math.sin(s["yaw"]) * s["speed"] / HZ
    z = s["z"] - math.cos(s["yaw"]) * s["speed"] / HZ
    if inside(x, z):
        s["x"], s["z"] = x, z
    else:
        s["yaw"] += math.pi
        s["speed"] = 10
    if i in course["obstacles"] and s["hit"] != i:
        px, pz, _ = course["gates"][i - 1]
        if math.hypot(s["x"] - (px + gx) / 2, s["z"] - (pz + gz) / 2) < 31:
            s["hit"] = i
            s["penalty"] += 60
            s["speed"] = 12
    if math.hypot(s["x"] - gx, s["z"] - gz) <= course["radius"]:
        s["gate"] += 1
        s["energy"] = min(100, s["energy"] + 32)


def replay(route_id, controls):
    course = COURSES[route_id]
    state = initial(course)
    for code in controls:
        if state["gate"] == len(course["gates"]) or code not in KEYS:
            return None
        advance(state, course, int(code))
        if state["elapsed"] + state["penalty"] > course["duration"] * HZ:
            return None
    if state["gate"] != len(course["gates"]):
        return None
    return state["elapsed"] + state["penalty"]
