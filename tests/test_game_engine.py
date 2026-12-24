import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

from game_engine.race import COURSES, HZ, advance, initial, replay


def drive(course, accelerator=4):
    s = initial(course)
    commands = []
    while s["gate"] < len(course["gates"]):
        x, z, _ = course["gates"][s["gate"]]
        angle = math.atan2(x - s["x"], s["z"] - z) - s["yaw"]
        delta = math.atan2(math.sin(angle), math.cos(angle))
        code = accelerator + (1 if delta > 0.2 else (-1 if delta < -0.2 else 0))
        advance(s, course, code)
        commands.append(str(code))
        assert s["elapsed"] + s["penalty"] <= course["duration"] * HZ
    return "".join(commands), s["elapsed"] + s["penalty"]


@pytest.mark.parametrize("i", range(len(COURSES)))
def test_race_and_replay(i):
    c = COURSES[i]
    controls, ticks = drive(c)
    assert replay(i, controls) == ticks
    assert replay(i, controls[:-1]) is None
    assert replay(i, controls + "4") is None
    assert replay(i, "9") is None
    assert replay(i, "0" * (HZ * c["duration"])) is None
    assert drive(c, 1)[1] > ticks
    assert ticks - len(controls) == 2 * HZ * len(c["obstacles"])


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js not installed")
def test_browser_engine_matches_python():
    code = """
    const f=require('./frontend/physics.js'),routes=require('./frontend/routes.json');
    console.log(JSON.stringify(routes.map(c=>{
      const s=f.initial(c);let log='';
      while(s.gate<c.gates.length && log.length<c.duration*f.HZ){
        const a=f.offset(s,c.gates[s.gate]), d=Math.atan2(Math.sin(a),Math.cos(a));
        const cmd=4+(Math.abs(d)<.2?0:Math.sign(d)); f.step(s,c,cmd);log+=cmd;
      }
      return [log,s.elapsed+s.penalty];
    })))
    """
    runs = json.loads(
        subprocess.check_output(
            ["node", "-e", code], cwd=Path(__file__).resolve().parents[1], timeout=10
        )
    )
    for i, (controls, ticks) in enumerate(runs):
        assert replay(i, controls) == ticks
