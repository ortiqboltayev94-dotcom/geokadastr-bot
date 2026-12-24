/* Flight model shared with game_engine/race.py. The server verifies each 30 Hz tick. */
const Flight = (() => {
  const HZ = 30,
    clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  const offset = (s, g) => Math.atan2(g[0] - s.x, s.z - g[1]) - s.yaw;
  const edges = new Map();
  function setRegion(region) {
    edges.clear();
    for (const ring of region.rings)
      for (let i = 1; i < ring.length; i++) {
        const [a, b] = ring[i - 1],
          [c, d] = ring[i];
        for (
          let band = Math.floor(Math.min(b, d) / 128);
          band <= Math.floor(Math.max(b, d) / 128);
          band++
        ) {
          if (!edges.has(band)) edges.set(band, []);
          edges.get(band).push([a, b, c, d]);
        }
      }
  }
  function inside(x, z) {
    let yes = false;
    for (const [a, b, c, d] of edges.get(Math.floor(z / 128)) || []) {
      if (b > z !== d > z && x < ((c - a) * (z - b)) / (d - b) + a) yes = !yes;
    }
    return yes;
  }
  function move(s) {
    const x = s.x + (Math.sin(s.yaw) * s.speed) / HZ,
      z = s.z - (Math.cos(s.yaw) * s.speed) / HZ;
    if (inside(x, z)) {
      s.x = x;
      s.z = z;
      return true;
    }
    s.yaw += Math.PI;
    s.speed = 10;
    return false;
  }
  function initial(c) {
    const [x, z] = c.start,
      [gx, gz] = c.gates[0];
    return {
      x,
      z,
      yaw: Math.atan2(gx - x, z - gz),
      gate: 0,
      speed: 0,
      energy: 100,
      elapsed: 0,
      hit: -1,
      penalty: 0,
    };
  }
  function step(s, c, code) {
    const turn = (code % 3) - 1,
      boost = code >= 3 && code <= 5 && s.energy >= 1,
      brake = code >= 6;
    s.elapsed++;
    s.energy = Math.min(100, s.energy + (boost ? -1 : 0.15));
    const i = s.gate,
      [gx, gz] = c.gates[i],
      a = offset(s, c.gates[i]),
      delta = Math.atan2(Math.sin(a), Math.cos(a));
    if (turn) s.yaw += (turn * (brake ? 2.3 : 1.65)) / HZ;
    else if (Math.abs(delta) < 0.22) s.yaw += delta * 0.13;
    s.speed += ((brake ? 14 : boost ? 95 : 55) - s.speed) * 0.12;
    move(s);
    if (c.obstacles.includes(i) && s.hit !== i) {
      const [px, pz] = c.gates[i - 1];
      if (Math.hypot(s.x - (px + gx) / 2, s.z - (pz + gz) / 2) < 31) {
        s.hit = i;
        s.penalty += 60;
        s.speed = 12;
      }
    }
    if (Math.hypot(s.x - gx, s.z - gz) <= c.radius) {
      s.gate++;
      s.energy = Math.min(100, s.energy + 32);
    }
  }
  return { HZ, initial, step, offset, clamp, setRegion, inside, move };
})();
if (typeof module !== "undefined" && module.exports) {
  Flight.setRegion(require("./region.json"));
  module.exports = Flight;
}
