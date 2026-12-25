/* Copernicus Sentinel-2 L2A raster in the city's local metre grid.
   Each image covers five by six map sectors. Used as the local base even if online imagery is unavailable. */
const Surface = (() => {
  const TAU = Math.PI * 2;
  const cache = new Map();
  let night = true;
  function choose(value) {
    night = value;
  }
  function isNight() {
    return night;
  }

  function request(key) {
    if (cache.has(key)) {
      const item = cache.get(key);
      cache.delete(key);
      cache.set(key, item);
      return item;
    }
    const image = new Image();
    image.decoding = "async";
    const entry = { image, loaded: false };
    image.onload = () => {
      entry.loaded = true;
    };
    image.onerror = () => {
      entry.failed = true;
    };
    image.src = "/game/ground-" + key + ".webp?v=1";
    cache.set(key, entry);
    // An image is needed only until its pixels have been painted onto the ground.
    if (cache.size > 7) cache.delete(cache.keys().next().value);
    return entry;
  }
  function prepare(tile) {
    const [x, z] = tile.bounds;
    const u = Math.floor((x + 16384) / 10240),
      v = Math.floor((z + 16384) / 12288);
    if (u < 0 || u >= 4 || v < 0 || v >= 3) return;
    tile.photo = {
      entry: request(4 * v + u),
      col: (x + 16384 - u * 10240) / 2048,
      row: (z + 16384 - v * 12288) / 2048,
    };
  }
  function drawBase(g, tile) {
    const photo = tile.photo;
    tile.lighting = night;
    tile.painted = !!photo?.entry.loaded;
    if (!tile.painted) return;
    const [x, z] = tile.bounds;
    const { entry, col, row } = photo;
    const w = entry.image.width / 5,
      h = entry.image.height / 6;
    g.save();
    g.globalAlpha = 0.83;
    g.drawImage(entry.image, col * w, row * h, w, h, x, z, 2048, 2048);
    g.restore();
  }
  function changed(tile) {
    return tile.lighting !== night || (!tile.painted && tile.photo?.entry.loaded);
  }
  function makeCanvas(w, h = w) {
    const c = document.createElement("canvas");
    c.width = w;
    c.height = h;
    return c;
  }
  function halo() {
    const c = makeCanvas(48),
      g = c.getContext("2d"),
      a = g.createRadialGradient(24, 24, 0.3, 24, 24, 24);
    for (const [stop, color] of [
      [0, "#fff9d1"],
      [0.09, "#ffcc8cd8"],
      [0.23, "#ff973f67"],
      [0.56, "#ff702120"],
      [1, "#ff6c0b00"],
    ])
      a.addColorStop(stop, color);
    g.fillStyle = a;
    g.fillRect(0, 0, 48, 48);
    return c;
  }
  const light = halo();
  function illuminate(g, tile) {
    if (!night) return;
    const [x, z, r, b] = tile.bounds;
    g.save();
    g.fillStyle = "#040c1bec";
    g.fillRect(x, z, r - x, b - z);
    g.globalCompositeOperation = "lighter";
    g.lineJoin = g.lineCap = "round";
    // Follow the actual centre lines. Luminaires are spaced in metres across sector seams.
    for (const p of tile.roads) {
      const w = p[0];
      if (w < 5 || w > 30) continue;
      const major = w >= 10;
      g.beginPath();
      g.moveTo(p[1], p[2]);
      for (let j = 3; j < p.length; j += 2) g.lineTo(p[j], p[j + 1]);
      g.lineWidth = w + 6;
      g.strokeStyle = major ? "#ff94432a" : "#9484a119";
      g.stroke();
      if (major) {
        g.lineWidth = w * 0.77;
        g.strokeStyle = "#f19b5838";
        g.stroke();
        g.lineWidth = 1.45;
        g.strokeStyle = "#f4c98a90";
        g.stroke();
      }
      let next = 8;
      for (let j = 1; j < p.length - 3; j += 2) {
        const dx = p[j + 2] - p[j],
          dz = p[j + 3] - p[j + 1],
          len = Math.hypot(dx, dz);
        if (len < 0.01) continue;
        for (; next < len; next += major ? 31 : 62) {
          const u = p[j] + (next * dx - w * 0.43 * dz) / len,
            v = p[j + 1] + (next * dz + w * 0.43 * dx) / len;
          if (u < x - 21 || v < z - 21 || u > r + 21 || v > b + 21) continue;
          const size = major ? 40 : 20;
          g.drawImage(light, u - size / 2, v - size / 2, size, size);
        }
        next -= len;
      }
    }
    g.restore();
  }
  // A single low-resolution plane continues past the 3D load radius.
  function landscape(data) {
    const c = makeCanvas(2048, 1844);
    const g = c.getContext("2d", { willReadFrequently: true });
    const source = request("wide");
    let previous, loaded;
    function paint() {
      if (previous === night && loaded === source.loaded) return false;
      previous = night;
      loaded = source.loaded;
      g.save();
      g.fillStyle = "#98ac8c";
      g.fillRect(0, 0, c.width, c.height);
      if (loaded) g.drawImage(source.image, 0, 0, c.width, c.height);
      g.scale(c.width / 40960, c.height / 36864);
      g.translate(16384, 16384);
      if (night) {
        g.fillStyle = "#070f1de9";
        g.fillRect(-16384, -16384, 40960, 36864);
      }
      g.globalCompositeOperation = night ? "lighter" : "source-over";
      for (const p of data.roads) {
        g.beginPath();
        g.moveTo(p[1], p[2]);
        for (let j = 3; j < p.length; j += 2) g.lineTo(p[j], p[j + 1]);
        g.lineWidth = night ? 29 : 14;
        g.strokeStyle = night ? "#ee823c58" : "#efe1bc6b";
        g.stroke();
        if (night) {
          g.lineWidth = 12;
          g.strokeStyle = "#ffd8ae7d";
          g.stroke();
          g.fillStyle = "#ffc28a94";
          g.fillRect(p[1] - 21, p[2] - 21, 42, 42);
        }
      }
      g.restore();
      return true;
    }
    paint();
    return { map: c, paint };
  }
  function nightSky(rand) {
    const c = makeCanvas(2048, 1024),
      g = c.getContext("2d");
    const sky = g.createLinearGradient(0, 195, 0, 526);
    for (const [f, color] of [
      [0, "#020717"],
      [0.39, "#0d142c"],
      [0.68, "#252844"],
      [0.88, "#604057"],
      [0.966, "#c26556"],
      [1, "#091322"],
    ])
      sky.addColorStop(f, color);
    g.fillStyle = sky;
    g.fillRect(0, 0, 2048, 1024);
    // Periodic value noise on the azimuth avoids a visible seam behind the pilot.
    const clouds = makeCanvas(1024, 188),
      cg = clouds.getContext("2d"),
      im = cg.createImageData(1024, 188);
    const table = Float32Array.from({ length: 65536 }, rand);
    const lerp = (a, b, f) => a + (b - a) * f * f * (3 - 2 * f);
    for (let i = 0; i < 1024 * 188; i++) {
      const x = i % 1024,
        y = Math.floor(i / 1024);
      let value = 0;
      for (let k = 0; k < 6; k++) {
        const n = 8 << k,
          u = (x * n) / 1024,
          v = (y * n) / 218,
          a = Math.floor(u),
          b = Math.floor(v);
        const sample = (a, b) => table[((a % n) + 256 * b) & 65535];
        const row = (j) => lerp(sample(a, j), sample(a + 1, j), u - a);
        value += (lerp(row(b), row(b + 1), v - b) - 0.5) * 0.59 ** k;
      }
      const alpha = Math.min(1, Math.max(0, 0.28 + value * 1.35)) * Math.sin((Math.PI * y) / 188);
      im.data.set([9, 13, 27, alpha * 222], i * 4);
    }
    cg.putImageData(im, 0, 0);
    g.drawImage(clouds, 0, 126, 2048, 383);
    for (let j = 0; j < 780; j++) {
      g.fillStyle = "rgba(255,247,222," + rand() * 0.45 + ")";
      g.fillRect(rand() * 2048, rand() * 433, 1.2, 1.2);
    }
    for (let k = 0; k < 3; k++) {
      g.beginPath();
      g.moveTo(0, 530);
      for (let x = 0; x <= 2048; x++) {
        const a = (x * TAU) / 2048;
        const ridge = (0.5 - 0.5 * Math.cos(a + 0.4)) ** 3;
        g.lineTo(
          x,
          506 +
            k * 3 -
            (3 + ridge * (14 - k * 4)) *
              (1 +
                0.24 * Math.sin(a * 25 + k) +
                0.09 * Math.sin(a * 91 + k) +
                0.05 * Math.cos(a * 191)),
        );
      }
      g.lineTo(2048, 559);
      g.lineTo(0, 559);
      g.fillStyle = ["#513750", "#372d48", "#24253a"][k];
      g.fill();
    }
    const haze = g.createLinearGradient(0, 497, 0, 515);
    haze.addColorStop(0, "#09132200");
    haze.addColorStop(1, "#091322");
    g.fillStyle = haze;
    g.fillRect(0, 497, 2048, 62);
    return c;
  }
  function windows(rand, cols, rows) {
    const c = makeCanvas(cols * 12, rows * 16),
      g = c.getContext("2d");
    g.fillStyle = "#010205";
    g.fillRect(0, 0, c.width, c.height);
    const colors = ["#ffe4c0", "#ffcf91", "#ffd6a8", "#ffebca", "#e8c29a", "#ffdda4"];
    for (let y = 0; y < rows; y++) {
      let color = colors[Math.floor(rand() * colors.length)];
      for (let x = 0; x < cols; x++) {
        if (rand() < 0.35) color = colors[Math.floor(rand() * colors.length)];
        if (rand() < 0.73) continue;
        g.fillStyle = color;
        g.globalAlpha = 0.38 + 0.56 * rand();
        g.fillRect(x * 12 + 2, y * 16 + 4, 8, 8);
        g.globalAlpha = 0.68;
        g.fillStyle = "#17253d";
        g.fillRect(x * 12 + 5, y * 16 + 3, 1, 8);
      }
    }
    return c;
  }
  return { choose, isNight, prepare, drawBase, changed, illuminate, landscape, nightSky, windows };
})();
