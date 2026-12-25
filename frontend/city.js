/* GeoPoyga. Coordinates are metres east and south of the local map origin. */
const City = (() => {
  const PI = Math.PI,
    TAU = PI * 2,
    sin = Math.sin,
    cos = Math.cos;
  const canvas = (w, h = w) => {
    const c = document.createElement("canvas");
    c.width = w;
    c.height = h;
    return c;
  };
  function rng(seed) {
    return () => {
      seed = (1664525 * seed + 1013904223) >>> 0;
      return seed / 4294967296;
    };
  }
  const low = () => Math.min(innerWidth, innerHeight) < 600;
  const isNest = (p) => p[0] === 195 && Math.abs(p[2] + 2321) < 102 && Math.abs(p[3] + 41) < 44;
  function terrain(data, size, buildWater = false) {
    const c = canvas(size),
      g = c.getContext("2d", { willReadFrequently: true }),
      random = rng(2026 + data.bounds[0] * 713 + data.bounds[1]);
    const [x, z, r, b] = data.bounds;
    g.scale(size / (r - x), size / (b - z));
    g.translate(-x, -z);
    g.fillStyle = "#9ca392";
    g.fillRect(x, z, r - x, b - z);
    function trace(p, i = 0, dx = 0, dz = 0) {
      g.beginPath();
      g.moveTo(p[i] + dx, p[i + 1] + dz);
      for (i += 2; i < p.length; i += 2) g.lineTo(p[i] + dx, p[i + 1] + dz);
    }
    const trees = [];
    function tree(u, v) {
      if (u >= x && u < r && v >= z && v < b) trees.push([u, v]);
    }
    for (const p of data.parks) {
      trace(p);
      g.fillStyle = ["#5f7f55", "#6d8a4d", "#64905f", "#4f7c5f", "#6b8a4a"][Math.floor(random() * 5)];
      g.fill();
      for (let i = 0; i < p.length; i += 4) {
        tree(p[i] + random() * 9, p[i + 1] + random() * 9);
      }
    }
    Surface.drawBase(g, data);
    // Scatter foliage inside mapped woods and green spaces.
    for (const p of data.parks) {
      let l = r,
        h = x,
        u = b,
        v = z;
      for (let i = 0; i < p.length; i += 2) {
        l = Math.min(l, p[i]);
        h = Math.max(h, p[i]);
        u = Math.min(u, p[i + 1]);
        v = Math.max(v, p[i + 1]);
      }
      const area = (h - l) * (v - u);
      if (area < 1400 || area > 320000 || p.length > 400) continue;
      for (let k = 0; k < Math.min(60, area / 420); k++) {
        const a = l + random() * (h - l),
          c = u + random() * (v - u);
        let inside = false;
        for (let j = 0, i = p.length - 2; j < p.length; i = j, j += 2) {
          if (
            p[i + 1] > c !== p[j + 1] > c &&
            a < ((p[j] - p[i]) * (c - p[i + 1])) / (p[j + 1] - p[i + 1]) + p[i]
          )
            inside = !inside;
        }
        if (inside && Math.hypot(a + 1620, c + 416) > 130 && Math.hypot(a + 5610, c - 3550) > 132)
          tree(a, c);
      }
    }
    for (let i = 0; i < 9000; i++) {
      g.fillStyle = random() > 0.5 ? "#4c90351d" : "#fff3ad24";
      g.fillRect(x + random() * (r - x), z + random() * (b - z), random() * 13, random() * 12);
    }
    g.lineJoin = "round";
    g.lineCap = "round";
    for (const p of data.water) {
      trace(p);
      g.fillStyle = "#2c6d7a";
      g.fill();
    }
    for (const p of data.streams) {
      trace(p, 1);
      g.lineWidth = p[0];
      g.strokeStyle = "#2c6d7a";
      g.stroke();
    }
    for (let pass = 0; pass < 3; pass++) {
      g.setLineDash(pass === 2 ? [7, 6] : []);
      for (const p of data.roads) {
        if (pass === 2 && p[0] < 10) continue;
        trace(p, 1);
        g.lineWidth = pass === 0 ? p[0] + 4 : pass === 1 ? p[0] : 1.05;
        g.strokeStyle =
          pass === 0
            ? "#ead9c1"
            : pass === 1
              ? p[0] <= 3
                ? "#e9ddc5"
                : p[0] < 7
                  ? "#adaea4"
                  : "#45494f"
              : "#f6f1d1";
        g.stroke();
        if (pass === 0 && p[0] >= 7 && p[0] < 30) {
          for (let j = 1; j < p.length - 2; j += 2) {
            let dx = p[j + 2] - p[j],
              dz = p[j + 3] - p[j + 1],
              len = Math.hypot(dx, dz);
            if (len < 8) continue;
            for (let d = 0; d < len; d += p[0] < 10 ? 45 : 21) {
              let offset = (random() < 0.5 ? 1 : -1) * (p[0] * 0.5 + 6);
              tree(p[j] + (d * dx - offset * dz) / len, p[j + 1] + (d * dz + offset * dx) / len);
            }
          }
        }
      }
    }
    g.setLineDash([]);
    g.fillStyle = "#16273f6a";
    for (const p of data.buildings) {
      const h = isNest(p) ? 19 : Math.min(120, p[0]);
      const dx = -0.64 * h,
        dz = 0.48 * h;
      trace(p, 2, dx, dz);
      for (let j = 2; j < p.length; j += 2) {
        const k = j + 2 < p.length ? j + 2 : 2;
        g.moveTo(p[j], p[j + 1]);
        g.lineTo(p[k], p[k + 1]);
        g.lineTo(p[k] + dx, p[k + 1] + dz);
        g.lineTo(p[j] + dx, p[j + 1] + dz);
        g.closePath();
      }
      g.fill();
    }
    if (x <= -2321 && r > -2321 && z <= -41 && b > -41) {
      trace([-2295, -61, -2295, -21, -2420, 73, -2472, 73, -2472, 33, -2347, -61]);
      g.fill();
    }
    for (const t of trees) {
      t.push(2.8 + random() * 4.1);
      g.fillStyle = "#30464657";
      g.beginPath();
      g.arc(t[0] - 5, t[1] + 4, t[2] + 0.8, 0, TAU);
      g.fill();
      g.fillStyle = random() < 0.5 ? "#518751" : "#42855c";
      g.beginPath();
      g.arc(t[0], t[1], t[2], 0, TAU);
      g.fill();
    }
    Surface.illuminate(g, data);
    if (!buildWater) return { map: c, trees };
    // Water and streams on a half-size transparent layer for the reflective water surface.
    const half = size >> 1,
      wc = canvas(half),
      wg = wc.getContext("2d");
    wg.scale(half / (r - x), half / (b - z));
    wg.translate(-x, -z);
    wg.fillStyle = "#2c6d7a";
    wg.strokeStyle = "#2c6d7a";
    wg.lineJoin = "round";
    wg.lineCap = "round";
    for (const p of data.water) {
      wg.beginPath();
      wg.moveTo(p[0], p[1]);
      for (let i = 2; i < p.length; i += 2) wg.lineTo(p[i], p[i + 1]);
      wg.fill();
    }
    for (const p of data.streams) {
      wg.beginPath();
      wg.moveTo(p[1], p[2]);
      for (let i = 3; i < p.length; i += 2) wg.lineTo(p[i], p[i + 1]);
      wg.lineWidth = p[0];
      wg.stroke();
    }
    return { map: c, trees, water: wc };
  }

  function sky() {
    const c = canvas(2048, 1024),
      g = c.getContext("2d", { willReadFrequently: true }),
      random = rng(41);
    const grad = g.createLinearGradient(0, 125, 0, 525);
    for (const [f, col] of [
      [0, "#2580ca"],
      [0.48, "#64b7ed"],
      [0.8, "#b6e5ff"],
      [0.97, "#ffefd5"],
      [1, "#c9dfe5"],
    ])
      grad.addColorStop(f, col);
    g.fillStyle = grad;
    g.fillRect(0, 0, 2048, 1024);
    const glow = g.createRadialGradient(1240, 416, 8, 1240, 416, 150);
    glow.addColorStop(0, "#fff9e9");
    glow.addColorStop(0.14, "#fff7d6aa");
    glow.addColorStop(1, "#fff4cd00");
    g.fillStyle = glow;
    g.fillRect(1080, 250, 320, 310);
    for (let i = 0; i < 56; i++) {
      let x = random() * 2048,
        y = 290 + random() * 172;
      g.save();
      g.translate(x, y);
      g.scale(1, 0.25);
      for (let j = 0; j < 8; j++) {
        let px = random() * 112,
          py = random() * 31,
          r = 14 + random() * 39;
        const fog = g.createRadialGradient(px, py, 0, px, py, r);
        fog.addColorStop(0, "#fffaf653");
        fog.addColorStop(1, "#f5fafd00");
        g.fillStyle = fog;
        g.fillRect(px - r, py - r, r * 2, r * 2);
      }
      g.restore();
    }
    // Periodic profiles keep the horizon continuous through a full rotation.
    for (let i = 0; i < 4; i++) {
      g.beginPath();
      g.moveTo(0, 598);
      for (let x = 0; x <= 2048; x++) {
        const a = (x * TAU) / 2048;
        let h = 0;
        for (let j = 0; j < 6; j++) h += sin((9 + i + j * 3) * 2 ** j * a + i * 4 + j) * 0.52 ** j;
        const relief = 0.12 + 0.88 * (0.5 - 0.5 * cos(a + 0.6)) ** 2;
        g.lineTo(x, 513 + 4 * i - relief * (1 - i * 0.2) * (20 + 8 * h));
      }
      g.lineTo(2048, 598);
      g.closePath();
      g.fillStyle = ["#afc7d884", "#9bb7ce9d", "#a5bece", "#b8cfd8"][i];
      g.fill();
    }
    const haze = g.createLinearGradient(0, 487, 0, 537);
    haze.addColorStop(0, "#bdd6dd00");
    haze.addColorStop(1, "#bdd6dd");
    g.fillStyle = haze;
    g.fillRect(0, 487, 2048, 537);
    return c;
  }
  function facade() {
    const c = canvas(128, 64),
      ctx = c.getContext("2d"),
      rand = rng(9);
    ctx.fillStyle = "#fffefa";
    ctx.fillRect(0, 0, 128, 64);
    for (let y = 0; y < 64; y += 16) {
      ctx.fillStyle = "#d6d8dd";
      ctx.fillRect(0, y + 14, 128, 2);
      for (let x = 0; x < 128; x += 16) {
        ctx.fillStyle = rand() > 0.66 ? "#769cb3" : "#52738f";
        ctx.fillRect(x + 2, y + 2, 12, 10);
        ctx.fillStyle = "#304963";
        ctx.fillRect(x + 2, y + 2, 12, 2);
        ctx.fillStyle = "#cedfe7";
        ctx.fillRect(x + 8, y + 3, 1, 9);
        ctx.fillStyle = "#fbebc866";
        ctx.fillRect(x + 2, y + 10, 12, 2);
      }
    }
    return c;
  }
  function init3D(host, data, stream) {
    const renderer = new T.WebGLRenderer({
      antialias: !low(),
      alpha: false,
      powerPreference: "high-performance",
    });
    renderer.toneMapping = T.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.1;
    renderer.outputColorSpace = T.SRGBColorSpace;
    const view = renderer.domElement;
    let quality = 1,
      samples = 0,
      last = 0,
      total = 0;
    host.replaceChildren(view);
    const scene = new T.Scene(),
      camera = new T.PerspectiveCamera(56, 1, 0.25, 6500);
    scene.add(camera);
    scene.fog = new T.FogExp2(0xc4d9e8, 0.00075);
    const sun = new T.DirectionalLight(0xfff1dc, 2.4);
    sun.position.set(110, 170, -84);
    const skyLight = new T.HemisphereLight(0xdceeff, 0x5d6e58, 1.35);
    scene.add(skyLight, sun);
    function mesh(parent, shape, material, x = 0, y = 0, z = 0) {
      const m = new T.Mesh(shape, material);
      m.position.set(x, y, z);
      parent.add(m);
      return m;
    }
    const plain = (color, args = {}) => new T.MeshBasicMaterial({ color, ...args });
    const lit = (color, args = {}) => new T.MeshLambertMaterial({ color, ...args });
    const texture = (c) => {
      const t = new T.CanvasTexture(c);
      t.colorSpace = T.SRGBColorSpace;
      return t;
    };
    const skyTex = texture(sky()),
      dusk = texture(Surface.nightSky(rng(152)));
    const skybox = mesh(
      scene,
      new T.SphereGeometry(5400, 40, 32),
      plain(0xffffff, {
        side: T.BackSide,
        map: skyTex,
        fog: false,
        depthWrite: false,
        toneMapped: false,
      }),
    );
    skybox.renderOrder = -2;
    // Sky is a regular UV texture in the skybox, while PMREM supplies the reflective water.
    const lighting = skyTex.clone();
    lighting.mapping = T.EquirectangularReflectionMapping;
    const pmrem = new T.PMREMGenerator(renderer);
    scene.environment = pmrem.fromEquirectangular(lighting).texture;
    pmrem.dispose();
    lighting.dispose();
    const horizon = Surface.landscape(data);
    const backing = mesh(
      scene,
      new T.PlaneGeometry(40960, 36864),
      plain(0xffffff, { map: texture(horizon.map), depthWrite: false, toneMapped: false }),
      4096,
      -1,
      2048,
    );
    backing.rotation.x = -PI / 2;
    backing.renderOrder = -1;
    const windows = texture(facade());
    windows.wrapS = windows.wrapT = T.RepeatWrapping;
    const topSheet = canvas(256),
      topCtx = topSheet.getContext("2d");
    topCtx.fillStyle = "#f8faf9";
    topCtx.fillRect(0, 0, 256, 256);
    for (let i = 0; i < 256; i += 32) {
      topCtx.fillStyle = "#d9e1e4";
      topCtx.fillRect(i, 0, 1, 256);
      topCtx.fillRect(0, i, 256, 1);
    }
    for (const [x, z] of [
      [31, 34],
      [75, 34],
      [118, 34],
      [166, 135],
    ]) {
      topCtx.fillStyle = "#91a3ac";
      topCtx.fillRect(x - 7, z + 6, 25, 25);
      topCtx.fillStyle = "#d4d6d3";
      topCtx.fillRect(x, z, 24, 24);
      topCtx.fillStyle = "#627789";
      topCtx.beginPath();
      topCtx.arc(x + 12, z + 12, 8, 0, TAU);
      topCtx.fill();
    }
    const roofMap = texture(topSheet);
    roofMap.wrapS = roofMap.wrapT = T.RepeatWrapping;
    const litWindows = texture(Surface.windows(rng(501), 32, 32));
    litWindows.wrapS = litWindows.wrapT = T.RepeatWrapping;
    litWindows.repeat.set(0.25, 0.125);
    const walls = new T.MeshStandardMaterial({
      emissiveMap: litWindows,
      color: 0xffffff,
      vertexColors: true,
      map: windows,
      side: T.DoubleSide,
      roughness: 0.55,
      metalness: 0.2,
    });
    const roofs = new T.MeshStandardMaterial({
      color: 0xffffff,
      vertexColors: true,
      side: T.DoubleSide,
      map: roofMap,
      roughness: 0.85,
      metalness: 0.05,
    });
    const rand = rng(961);
    const wallColors = [0xfff2dc, 0xe3d8ca, 0xe9ebee, 0xd3e7ed, 0xe9ddc4, 0xdad1bc];
    const roofColors = [0xf6f3e2, 0xe3dbcf, 0xbcc9cb, 0xdba38a, 0xe8e1cf, 0xe1e0d6];
    const tiles = new Set(),
      streets = new Map();
    function attach(data) {
      Surface.prepare(data);
      const land = terrain(data, low() ? 896 : 1408, true),
        [x, z, r, b] = data.bounds;
      const tex = texture(land.map);
      tex.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
      data.ground = mesh(
        scene,
        new T.PlaneGeometry(r - x, b - z),
        plain(0xffffff, { map: tex, toneMapped: false }),
        (x + r) / 2,
        0,
        (z + b) / 2,
      );
      data.ground.rotation.x = -PI / 2;
      if (data.streams.length || data.water.length) {
        data.waterSurface = mesh(
          scene,
          new T.PlaneGeometry(r - x, b - z),
          new T.MeshStandardMaterial({
            color: 0xffffff,
            map: texture(land.water),
            alphaTest: 0.5,
            roughness: 0.12,
            metalness: 0.1,
            polygonOffset: true,
            polygonOffsetFactor: -2,
            polygonOffsetUnits: -2,
          }),
          (x + r) / 2,
          0.05,
          (z + b) / 2,
        );
        data.waterSurface.rotation.x = -PI / 2;
      }
      data.parts = new Map();
      function cell(a, b) {
        const i = Math.floor(a / 512),
          j = Math.floor(b / 512),
          key = i + ":" + j;
        if (!data.parts.has(key)) {
          const p = { x: i * 512 + 256, z: j * 512 + 256, homes: [], trees: [] };
          data.parts.set(key, p);
          tiles.add(p);
        }
        return data.parts.get(key);
      }
      for (const p of data.buildings) cell(p[2], p[3]).homes.push(p);
      for (const t of land.trees) cell(t[0], t[1]).trees.push(t);
      const paths = [];
      streets.set(data.key, paths);
      for (const p of data.roads) {
        if (p[0] < 10 || p[0] > 26) continue;
        for (let j = 1; j < p.length - 3; j += 2) {
          const dx = p[j + 2] - p[j],
            dz = p[j + 3] - p[j + 1],
            d = Math.hypot(dx, dz);
          if (d > 38) paths.push([p[j], p[j + 1], dx, dz, d, rand(), rand() < 0.5 ? 1 : -1]);
        }
      }
      lastTileX = Infinity;
    }
    function release(data) {
      scene.remove(data.ground);
      data.ground.geometry.dispose();
      data.ground.material.map.dispose();
      data.ground.material.dispose();
      if (data.waterSurface) {
        scene.remove(data.waterSurface);
        data.waterSurface.geometry.dispose();
        data.waterSurface.material.map.dispose();
        data.waterSurface.material.dispose();
        data.waterSurface = null;
      }
      streets.delete(data.key);
      for (const tile of data.parts.values()) {
        tiles.delete(tile);
        if (tile.group) {
          scene.remove(tile.group);
          for (const obj of tile.group.children) {
            if (obj.isInstancedMesh) obj.dispose();
            else obj.geometry.dispose();
          }
        }
      }
    }
    const traffic = new T.InstancedMesh(new T.BoxGeometry(2, 1.55, 4.9), lit(0xffffff), 650);
    const lime = new T.Color();
    traffic.frustumCulled = false;
    for (let i = 0; i < 650; i++)
      traffic.setColorAt(
        i,
        lime.setHex([0xffffff, 0x28354b, 0xffae1b, 0xf6fafb, 0xf44b20, 0x3977b5][i % 6]),
      );
    const signals = new T.InstancedMesh(
      new T.BoxGeometry(1.8, 0.67, 1.5),
      plain(0xffffff, { toneMapped: false }),
      1300,
    );
    signals.frustumCulled = false;
    for (let i = 0; i < 1300; i++) signals.setColorAt(i, lime.setHex(i % 2 ? 0xff441c : 0xfff1b5));
    scene.add(traffic, signals);
    function trafficTick(x, z, t) {
      let n = 0;
      trafficLoop: for (const paths of streets.values())
        for (const [ax, az, dx, dz, d, f, k] of paths) {
          if (Math.abs(ax - x) > 620 || Math.abs(az - z) > 620) continue;
          const p = ((t * 10) / d + f) % 1,
            u = k === 1 ? p : 1 - p;
          transform.position.set(
            ax + u * dx - (2.6 * k * dz) / d,
            0.96,
            az + u * dz + (2.6 * k * dx) / d,
          );
          transform.rotation.set(0, Math.atan2(dx, dz), 0);
          transform.scale.set(1, 1, 1);
          transform.updateMatrix();
          traffic.setMatrixAt(n++, transform.matrix);
          if (signals.visible) {
            for (const side of [-1, 1]) {
              transform.position.x += (side * 2.22 * k * dx) / d;
              transform.position.z += (side * 2.22 * k * dz) / d;
              transform.position.y = 1.35;
              transform.updateMatrix();
              signals.setMatrixAt((n - 1) * 2 + (side < 0 ? 1 : 0), transform.matrix);
              transform.position.x -= (side * 2.22 * k * dx) / d;
              transform.position.z -= (side * 2.22 * k * dz) / d;
            }
          }
          if (n >= 650) break trafficLoop;
        }
      signals.count = n * 2;
      signals.instanceMatrix.needsUpdate = signals.visible;
      traffic.count = n;
      traffic.instanceMatrix.needsUpdate = true;
    }
    // Use one instanced, uneven canopy. Matching positions share an offset to avoid cracks.
    const treeGeo = new T.IcosahedronGeometry(1, low() ? 1 : 2),
      treeMat = new T.MeshLambertMaterial({ vertexColors: true });
    const leaves = treeGeo.getAttribute("position"),
      shades = [];
    for (let i = 0; i < leaves.count; i++) {
      const x = leaves.getX(i),
        y = leaves.getY(i),
        z = leaves.getZ(i);
      const lobe = sin(x * 8 + y * 2) * cos(z * 7 - y * 3) + 0.5 * sin(z * 13 + x * 17 + y * 9);
      const radius = 0.96 + 0.14 * lobe - 0.12 * y;
      leaves.setXYZ(i, x * radius, y + 0.11 * lobe, z * radius);
      const value = 0.61 + 0.32 * y + 0.21 * lobe;
      shades.push(value, value, 0.92 * value);
    }
    treeGeo.setAttribute("color", new T.Float32BufferAttribute(shades, 3));
    const transform = new T.Object3D();
    function form(tile) {
      const group = new T.Group(),
        pos = [],
        idx = [],
        uv = [],
        color = [],
        roof = [],
        tri = [],
        rc = [],
        ruv = [];
      const tint = new T.Color();
      for (const p of tile.homes) {
        // The mapped footprint of Nest One includes the entire podium.
        const h = isNest(p) ? 19 : p[0],
          n = p.length / 2 - 1;
        if (h === 375) continue;
        const base = roof.length / 3;
        const vertices = [];
        const colorIndex = Math.abs(17 * p[2] + 31 * p[3]) % 6;
        const top = tint.setHex(h >= 45 ? 0xcfe0e3 : roofColors[colorIndex]);
        for (let j = 2; j < p.length; j += 2) {
          vertices.push(new T.Vector2(p[j], p[j + 1]));
          roof.push(p[j], h, p[j + 1]);
          ruv.push(p[j] / 38, p[j + 1] / 38);
          rc.push(top.r, top.g, top.b);
        }
        const pitched =
          n === 4 &&
          h <= 9 &&
          vertices.every((v, i) => v.distanceTo(vertices[(i + 1) % 4]) < 34) &&
          vertices.every((v, i) => {
            const a = vertices[(i + 1) % 4].clone().sub(v),
              b = vertices[(i + 3) % 4].clone().sub(v);
            return Math.abs(a.dot(b)) < 0.42 * a.length() * b.length();
          });
        if (pitched) {
          // Hipped roof with a shorter ridge along the longest axis.
          roof.length = base * 3;
          rc.length = base * 3;
          ruv.length = base * 2;
          const [a, b, c, d] = vertices;
          const sides = a.distanceTo(b) < a.distanceTo(d) ? [a, b, c, d] : [b, c, d, a];
          const center = (u, v) => u.clone().lerp(v, 0.5);
          const left = center(sides[0], sides[1]),
            right = center(sides[2], sides[3]);
          const u = left.clone().lerp(right, 0.29),
            v = right.clone().lerp(left, 0.29);
          const rise = Math.min(3, sides[0].distanceTo(sides[1]) * 0.225);
          const tintRoof = new T.Color(
            [0xb9876e, 0xb6b5ae, 0x85919a, 0xab6253, 0x8b959d, 0xb7a489][colorIndex],
          );
          for (let j = 0; j < 4; j++) {
            const first = roof.length / 3,
              A = sides[j],
              B = sides[(j + 1) % 4];
            const face = [
              [A, B, u],
              [A, B, v, u],
              [A, B, v],
              [A, B, u, v],
            ][j];
            const shade = 0.89 + 0.29 * Math.sin(Math.atan2(B.y - A.y, B.x - A.x) + 0.66);
            for (const q of face) {
              roof.push(q.x, h + (q === u || q === v ? rise : 0), q.y);
              ruv.push(0.42, 0.46);
              rc.push(tintRoof.r * shade, tintRoof.g * shade, tintRoof.b * shade);
            }
            tri.push(first, first + 1, first + 2);
            if (face.length === 4) tri.push(first, first + 2, first + 3);
          }
        }
        const triangles = pitched
          ? []
          : n === 4
            ? [
                [0, 1, 2],
                [0, 2, 3],
              ]
            : T.ShapeUtils.triangulateShape(vertices, []);
        for (const f of triangles) tri.push(base + f[0], base + f[1], base + f[2]);
        const paint = tint.setHex(h >= 45 ? 0x99c4db : wallColors[colorIndex]);
        let sign = 0;
        for (let j = 0; j < n; j++) sign += vertices[j].cross(vertices[(j + 1) % n]);
        for (let j = 0; j < n; j++) {
          const a = vertices[j],
            b = vertices[(j + 1) % n],
            d = a.distanceTo(b) || 1,
            m = pos.length / 3;
          const shade = 0.81 + (0.24 * Math.sign(sign) * (0.76 * (b.y - a.y) + 0.64 * (b.x - a.x))) / d;
          pos.push(a.x, 0, a.y, b.x, 0, b.y, b.x, h, b.y, a.x, h, a.y);
          idx.push(m, m + 1, m + 2, m, m + 2, m + 3);
          const w = Math.max(1, Math.round(d / 3.4)) / 8,
            v = Math.max(1, Math.round(h / 3.4)) / 4;
          const u0 = (Math.abs(p[2] * 31 + p[3]) % 32) / 8,
            v0 = (Math.abs(p[3] * 17 - p[2]) % 32) / 4;
          uv.push(u0, v0, w + u0, v0, w + u0, v + v0, u0, v + v0);
          for (let k = 0; k < 4; k++) {
            const light = shade * (k < 2 ? 0.61 : 1.04);
            color.push(paint.r * light, paint.g * light, paint.b * light);
          }
        }
      }
      function batch(xyz, el, rgb, mat, tex) {
        if (!el.length) return;
        const geo = new T.BufferGeometry();
        geo.setAttribute("position", new T.Float32BufferAttribute(xyz, 3));
        geo.setAttribute("color", new T.Float32BufferAttribute(rgb, 3));
        if (tex) geo.setAttribute("uv", new T.Float32BufferAttribute(tex, 2));
        geo.setIndex(el);
        geo.computeVertexNormals();
        mesh(group, geo, mat);
      }
      batch(pos, idx, color, walls, uv);
      batch(roof, tri, rc, roofs, ruv);
      if (tile.trees.length) {
        const trees = new T.InstancedMesh(treeGeo, treeMat, tile.trees.length);
        tile.trees.forEach(([x, z, r], i) => {
          transform.position.set(x, r * 0.95, z);
          transform.rotation.set(0.1, rand() * TAU, 0.05);
          transform.scale.set(r, r * (0.94 + rand() * 0.58), r * (0.78 + rand() * 0.32));
          transform.updateMatrix();
          trees.setMatrixAt(i, transform.matrix);
          trees.setColorAt(
            i,
            tint.setHex([0x637842, 0x405e3c, 0x506e39, 0x87934e][Math.floor(rand() * 4)]),
          );
        });
        group.add(trees);
      }
      scene.add(group);
      tile.group = group;
    }

    const cube = new T.BoxGeometry(1, 1, 1);
    const matCache = new Map();
    function material(c) {
      if (typeof c !== "number") return c;
      if (!matCache.has(c)) matCache.set(c, lit(c));
      return matCache.get(c);
    }
    function box(p, c, x, y, z, sx, sy, sz) {
      const b = mesh(p, cube, material(c), x, y, z);
      b.scale.set(sx, sy, sz);
      return b;
    }
    function cylinder(p, c, x, y, z, rt, rb, h, n = 20) {
      return mesh(p, new T.CylinderGeometry(rt, rb, h, n), material(c), x, y, z);
    }
    function beam(p, c, a, b, w) {
      const dir = new T.Vector3(...b).sub(new T.Vector3(...a)),
        mid = dir
          .clone()
          .multiplyScalar(0.5)
          .add(new T.Vector3(...a));
      const m = box(p, c, mid.x, mid.y, mid.z, w, dir.length(), w);
      m.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), dir.normalize());
      return m;
    }
    function group(p, x = 0, y = 0, z = 0) {
      let g = new T.Group();
      g.position.set(x, y, z);
      p.add(g);
      return g;
    }
    const ivory = 0xe8e7df,
      steel = 0x607786,
      red = 0xe74321;
    // Polished metal finish for the tower shell.
    const towerIvory = new T.MeshStandardMaterial({ color: ivory, roughness: 0.35, metalness: 0.7 });
    const tower = group(scene, 428, 0, -3775);
    for (let j = 0; j < 3; j++) {
      const a = (j * TAU) / 3,
        leg = group(tower);
      leg.rotation.y = a;
      beam(leg, towerIvory, [0, 1, 56], [0, 104, 6], 8);
      beam(leg, steel, [0, 46, 34], [0, 64, 5], 3);
      cylinder(leg, towerIvory, 0, 4, 56, 8, 11, 8);
    }
    cylinder(tower, towerIvory, 0, 86, 0, 6, 12, 172);
    for (const [y, top, bottom, h, col] of [
      [94, 18, 8, 12, steel],
      [104, 19, 19, 8, towerIvory],
      [113, 19, 19, 11, 0x2e6787],
      [120, 22, 22, 3, towerIvory],
      [127, 12, 20, 11, steel],
      [152, 13, 11, 3, towerIvory],
      [173, 8, 10, 6, steel],
      [208, 4, 6, 68, towerIvory],
    ]) {
      cylinder(tower, col, 0, y, 0, top, bottom, h);
    }
    for (let j = 0; j < 10; j++)
      cylinder(
        tower,
        j % 2 ? red : towerIvory,
        0,
        248 + j * 13.3,
        0,
        3 - j * 0.24,
        3.24 - j * 0.24,
        13.4,
      );
    const beacon = plain(0xff431f);
    cylinder(tower, beacon, 0, 375, 0, 1.4, 1.4, 2);
    for (const y of [109, 113, 116, 159, 167, 181, 208, 228]) {
      const r = y < 119 ? 19.45 : y < 181 ? 9.6 : 6.6;
      cylinder(tower, towerIvory, 0, y, 0, r, r, 1.2, 32);
    }
    for (let i = 0; i < 18; i++) {
      const a = (i * TAU) / 18;
      box(tower, towerIvory, 19 * sin(a), 113, 19 * cos(a), 0.64, 12, 0.65);
    }
    // Tashkent City. Three stepped glazed volumes on a shared low podium.
    const nest = group(scene, -2321, 0, -41);
    nest.rotation.y = -0.081;
    const panes = canvas(256, 512),
      glass = panes.getContext("2d");
    for (let j = 0; j < 48; j++)
      for (let i = 0; i < 12; i++) {
        const start = (j * 512) / 48,
          xx = (i * 256) / 12;
        glass.fillStyle = rand() > 0.85 ? "#9bb7c6" : rand() > 0.5 ? "#638aa4" : "#5a7c97";
        glass.fillRect(xx, start, 22, 11);
        glass.fillStyle = "#dce3e3";
        glass.fillRect(xx, start, i % 3 === 0 ? 4 : 1, 11);
        glass.fillRect(xx, start, 22, 1.8);
        glass.fillStyle = "#1231488a";
        glass.fillRect(xx + 2, start + 2, 20, 1.5);
      }
    const curtain = lit(0xffffff, {
      map: texture(panes),
      emissiveMap: texture(Surface.windows(rng(2026), 12, 48)),
    });
    for (const [x, z, w, d, h, y] of [
      [-13, 0, 23, 42, 174, 94],
      [13, 0, 23, 42, 174, 81],
      [0, 0, 19, 49, 195, 64],
    ]) {
      box(nest, curtain, x, (h + 18) / 2, z, w, h - 18, d);
      box(nest, ivory, x, h, z, w + 1, 2, d + 1);
      box(nest, 0xb16b37, x, y, z, w + 1, 4, d + 1);
      for (const l of [-1, 1])
        for (const k of [-1, 1])
          box(nest, ivory, x + (w * l) / 2, (h + 18) / 2, z + (k * d) / 2, 1.35, h - 18, 1.35);
    }
    cylinder(nest, steel, 0, 206, 0, 0.24, 1.3, 22);
    for (const x of [-62, 62]) {
      box(nest, curtain, x, 40, 0, 37, 50, 41);
      box(nest, ivory, x, 66, 0, 38, 2, 43);
    }
    // Chorsu bazaar, glazed turquoise mosaic dome and roof lantern.
    const bazaar = group(scene, -3729, 0, -1675);
    const mosaic = canvas(512, 128),
      glaze = mosaic.getContext("2d");
    for (let i = 0; i < 128; i++)
      for (let j = 0; j < 32; j++) {
        const band = Math.abs((i % 8) - 4) + Math.abs((j % 8) - 4);
        glaze.fillStyle =
          band === 4
            ? "#a3e6d6"
            : j % 16 === 0 || band <= 1
              ? "#175a90"
              : rand() > 0.5
                ? "#19c3bf"
                : "#159fbc";
        glaze.fillRect(i * 4, j * 4, 4, 4);
      }
    const topDome = mesh(
      bazaar,
      new T.SphereGeometry(44.8, 64, 20, 0, TAU, 0, PI / 2),
      lit(0xffffff, { map: texture(mosaic) }),
      0,
      16,
    );
    topDome.scale.y = 0.49;
    cylinder(bazaar, 0x0f748b, 0, 16, 0, 46, 46, 2, 48);
    cylinder(bazaar, 0x387898, 0, 38, 0, 5, 7, 3);
    cylinder(bazaar, ivory, 0, 40, 0, 3, 6, 1);
    const museum = group(scene, -60, 0, -220);
    cylinder(museum, ivory, 0, 16, 0, 37, 37, 3, 40);
    cylinder(museum, 0x1c89a6, 0, 20, 0, 23, 24, 7, 36);
    const dome = mesh(
      museum,
      new T.SphereGeometry(23, 32, 12, 0, TAU, 0, PI / 2),
      lit(0x1eb5c1),
      0,
      23,
      0,
    );
    dome.scale.y = 0.72;
    cylinder(museum, 0xe2ac44, 0, 42, 0, 0.35, 1.1, 7);
    for (let j = 0; j < 20; j++)
      cylinder(
        museum,
        ivory,
        Math.cos((j * PI) / 10) * 36,
        8,
        Math.sin((j * PI) / 10) * 36,
        1.3,
        1.4,
        16,
        6,
      );
    const palace = group(scene, 243, 40, 239);
    mesh(palace, new T.SphereGeometry(39, 32, 10, 0, TAU, 0, PI / 2), lit(0xe9f0e5)).scale.y = 0.46;
    const stadium = group(scene, -1620, 0, -416);
    const stadiumMetal = new T.MeshStandardMaterial({ color: ivory, roughness: 0.35, metalness: 0.7 });
    cylinder(stadium, stadiumMetal, 0, 6, 0, 93, 86, 12, 48).scale.z = 1.29;
    cylinder(stadium, 0x5787b1, 0, 13, 0, 81, 84, 6, 48).scale.z = 1.3;
    cylinder(stadium, 0x51a559, 0, 16.3, 0, 69, 68, 2, 48).scale.z = 1.34;
    for (const k of [-1, 1]) box(stadium, ivory, k * 34, 17.5, 0, 1, 0.2, 104);
    for (const k of [-1, 0, 1]) box(stadium, ivory, 0, 17.5, k * 52, 69, 0.2, 1);
    const milliy = group(scene, -5610, 0, 3550);
    for (const obj of stadium.children) milliy.add(obj.clone());
    mesh(
      milliy,
      new T.RingGeometry(68, 98, 64),
      lit(ivory, { side: T.DoubleSide }),
      0,
      25,
      0,
    ).rotation.x = -PI / 2;
    milliy.children[milliy.children.length - 1].scale.y = 1.23;
    for (const place of [stadium, milliy]) {
      mesh(
        place,
        new T.RingGeometry(8.6, 9.4, 32),
        plain(ivory, { side: T.DoubleSide }),
        0,
        17.6,
      ).rotation.x = -PI / 2;
      for (const k of [-1, 1]) {
        box(place, ivory, 0, 17.6, k * 36, 39, 0.2, 0.75);
        for (const side of [-1, 1]) box(place, ivory, side * 19, 17.6, k * 44, 0.75, 0.2, 16);
      }
    }
    // Openwork screen on the two wings of the Hotel Uzbekistan.
    const hotel = group(scene, 0, 0, 0);
    for (const [ax, az, bx, bz] of [
      [232, 0, 248, 36],
      [248, 36, 238, 78],
    ]) {
      const span = Math.hypot(bx - ax, bz - az),
        wing = group(hotel, (ax + bx) * 0.5, 0, (az + bz) * 0.5);
      wing.rotation.y = -Math.atan2(bz - az, bx - ax);
      for (let i = -4; i <= 4; i++) box(wing, ivory, (i * span) / 9, 37, 0, 0.72, 62, 1.2);
      for (let j = 0; j < 13; j++) box(wing, 0xeadfbf, 0, 7 + j * 5, 0, span, 0.95, 1.25);
    }
    const plane = makeDrone(false),
      ghost = makeDrone(true);
    function makeDrone(isGhost) {
      const ship = group(scene),
        body = group(ship),
        rotors = [];
      const dark = new T.MeshStandardMaterial({ color: 0x14181e, roughness: 0.42, metalness: 0.25 }),
        white = new T.MeshStandardMaterial({
          color: isGhost ? 0x33daff : 0xedf2f5,
          roughness: 0.3,
          metalness: 0.05,
        }),
        orange = new T.MeshStandardMaterial({
          color: isGhost ? 0x19dafa : 0xff5914,
          roughness: 0.28,
          metalness: 0.6,
        });
      const light = plain(isGhost ? 0x18edff : 0xdfff5a, { fog: false });
      const glass = lit(0x16334d);
      const hull = mesh(body, new T.SphereGeometry(1, 20, 12), material(white), 0, 0.02, -0.05);
      hull.scale.set(0.72, 0.39, 1.25);
      box(body, dark, 0, -0.2, 0, 1.13, 0.38, 1.64);
      const shell = mesh(body, new T.SphereGeometry(1, 24, 12), material(orange), 0, 0.19, -0.14);
      shell.scale.set(0.59, 0.34, 1.16);
      box(body, dark, 0, 0.5, -0.23, 0.34, 0.064, 0.71);
      box(body, light, 0, 0.54, 0.01, 0.2, 0.025, 0.085);
      for (let j = 0; j < 4; j++) box(body, dark, 0, 0.428, 0.42 + j * 0.082, 0.51, 0.03, 0.036);
      box(body, dark, 0, -0.016, 0.98, 0.85, 0.29, 0.28);
      box(body, light, 0, -0.02, 1.13, 0.68, 0.085, 0.05);
      box(body, glass, 0, -0.24, -1.06, 0.78, 0.53, 0.51);
      cylinder(body, dark, 0, -0.26, -1.36, 0.25, 0.25, 0.22).rotation.x = PI / 2;
      cylinder(body, 0x2684b6, 0, -0.26, -1.49, 0.174, 0.174, 0.055).rotation.x = PI / 2;
      for (const a of [-1, 1])
        for (const b of [-1, 1]) {
          const x = a * 1.58,
            z = b * 1.23;
          beam(body, dark, [0.28 * a, -0.16, 0.3 * b], [x, 0.03, z], 0.29);
          beam(body, white, [0.37 * a, 0.015, 0.26 * b], [x, 0.15, z], 0.19);
          cylinder(body, dark, x, 0.02, z, 0.3, 0.21, 0.54);
          cylinder(body, orange, x, 0.19, z, 0.32, 0.3, 0.21);
          cylinder(body, light, x, -0.12, z, 0.26, 0.24, 0.09);
          cylinder(body, dark, x, 0.32, z, 0.21, 0.26, 0.14);
          const rotor = group(body, x, 0.44, z);
          cylinder(rotor, white, 0, 0, 0, 0.115, 0.135, 0.16);
          box(rotor, plain(0x102637, { transparent: true, opacity: 0.68 }), 0, 0, 0, 2.08, 0.04, 0.117);
          for (const t of [-1, 1]) box(rotor, light, t * 0.96, 0, 0, 0.14, 0.05, 0.126);
          mesh(
            rotor,
            new T.RingGeometry(0.17, 1.04, 40),
            plain(0xdffbff, { side: T.DoubleSide, transparent: true, opacity: 0.2, depthWrite: false }),
          ).rotation.x = PI / 2;
          mesh(
            rotor,
            new T.RingGeometry(1.008, 1.04, 40),
            plain(0xffffff, {
              side: T.DoubleSide,
              transparent: true,
              opacity: 0.54,
              depthWrite: false,
            }),
          ).rotation.x = PI / 2;
          rotors.push(rotor);
        }
      const trails = [];
      for (const k of [-1, 1]) {
        const plume = mesh(
          body,
          new T.ConeGeometry(0.14, 3, 9),
          plain(0x56faff, {
            transparent: true,
            opacity: 0.78,
            blending: T.AdditiveBlending,
            depthWrite: false,
          }),
          k * 0.42,
          -0.18,
          2.48,
        );
        plume.rotation.x = PI / 2;
        trails.push(plume);
      }
      return { ship, body, rotors, trails };
    }
    function hoop(color, r, broken = false) {
      const g = group(scene);
      for (const [size, opacity] of [
        [0.083, 1],
        [0.17, 0.19],
        [0.25, 0.07],
      ]) {
        mesh(
          g,
          new T.TorusGeometry(r, r * size, 8, 64),
          plain(color, { transparent: opacity < 1, opacity, depthWrite: opacity === 1, fog: false }),
        );
      }
      const teeth = group(g);
      for (let j = 0; j < 12; j++) {
        const a = (TAU * j) / 12;
        box(
          teeth,
          plain(0xffffff, { fog: false }),
          cos(a) * r * 1.16,
          sin(a) * r * 1.16,
          0,
          r * 0.15,
          r * 0.045,
          r * 0.04,
        ).rotation.z = a;
      }
      if (broken) {
        for (const a of [-0.785, 0.785]) box(g, plain(color), 0, 0, 0, 3, 50, 3).rotation.z = a;
      }
      g.teeth = teeth;
      return g;
    }
    const gate = hoop(0xd6ff22, 1),
      hazard = hoop(0xff3052, 31, true);
    const dots = Array.from({ length: 10 }, () =>
      mesh(scene, new T.OctahedronGeometry(1), plain(0x9cffff, { fog: false })),
    );
    let lastTileX = Infinity,
      lastTileZ = Infinity;
    function visible(x, z) {
      stream.update(x, z, attach, release);
      if (Math.hypot(x - lastTileX, z - lastTileZ) < 90) return;
      lastTileX = x;
      lastTileZ = z;
      for (const part of [tower, stadium, palace, museum, hotel, nest, bazaar, milliy])
        part.visible = Math.hypot(part.position.x - x, part.position.z - z) < 2110;
      const build = [];
      for (const tile of tiles) {
        const inside = Math.hypot(tile.x - x, tile.z - z) < (low() ? 1540 : 1990);
        if (inside && !tile.group) build.push(tile);
        if (tile.group) tile.group.visible = inside;
      }
      const dist = (t) => (t.x - x) ** 2 + (t.z - z) ** 2;
      build.sort((a, b) => dist(a) - dist(b));
      const end = performance.now() + 6;
      for (const tile of build) {
        form(tile);
        if (performance.now() > end) {
          lastTileX = Infinity;
          break;
        }
      }
    }
    function resize() {
      renderer.setPixelRatio(
        quality *
          Math.min(
            devicePixelRatio || 1,
            low() ? 1.35 : 1.5,
            Math.sqrt(1650000 / (innerWidth * innerHeight)),
          ),
      );
      renderer.setSize(innerWidth, innerHeight);
      camera.aspect = innerWidth / innerHeight;
      camera.updateProjectionMatrix();
    }
    resize();
    function drone(d, x, y, z, a, t, roll, scale) {
      d.ship.position.set(x, y, z);
      d.ship.rotation.set(0, -a, 0);
      d.body.rotation.set(-0.09 + sin(t * 2) * 0.026, 0, -roll * 0.34);
      d.body.position.y = sin(t * 3) * 0.07;
      d.ship.scale.setScalar(scale);
      d.rotors.forEach((r, i) => (r.rotation.y = t * (i % 2 ? 1 : -1) * 43));
    }
    const nightLights = [];
    function accent(parent, color, x, y, z, w, h, d) {
      const lamp = box(parent, plain(color, { toneMapped: false }), x, y, z, w, h, d);
      nightLights.push(lamp);
    }
    for (const [y, r, col] of [
      [104, 19.4, 0xffb167],
      [119, 22.2, 0x41cbff],
      [152, 13.2, 0x37dfff],
      [177, 7.2, 0xffde99],
    ]) {
      nightLights.push(cylinder(tower, plain(col), 0, y, 0, r, r, 1.8, 40));
    }
    for (const i of [-1, 1])
      for (const k of [-1, 1]) {
        accent(nest, 0xa7ebff, 9.5 * i, 108, 24.7 * k, 1, 173, 1);
        accent(nest, 0xffb158, 24.65 * i, 96, 21 * k, 1, 155, 1);
      }
    for (const [y, w, d, col] of [
      [195, 20, 50, 0xf9bb71],
      [174, 51, 43, 0x8dceff],
      [65, 20, 50, 0xff9143],
    ]) {
      accent(nest, col, 0, y, 0, w, 1.65, d);
    }
    for (const place of [stadium, milliy]) {
      nightLights.push(cylinder(place, plain(0x6ce1ff), 0, 11, 0, 93.5, 93.5, 1.1, 48));
      nightLights[nightLights.length - 1].scale.z = 1.29;
    }
    const over = new T.Vector3();
    let lastNight;
    function lightingMode() {
      const night = Surface.isNight();
      if (lastNight === night) return;
      lastNight = night;
      skybox.material.map = night ? dusk : skyTex;
      scene.environmentIntensity = night ? 0.032 : 0.65;
      scene.fog.color.setHex(night ? 0x202035 : 0xc4d9e8);
      scene.fog.density = night ? 0.00048 : 0.00061;
      sun.color.setHex(night ? 0x81adff : 0xfff1dc);
      sun.intensity = night ? 0.39 : 2.05;
      skyLight.color.setHex(night ? 0x788ecd : 0xdceeff);
      skyLight.intensity = night ? 0.29 : 1.21;
      skyLight.groundColor.setHex(night ? 0x694750 : 0x5d6e58);
      for (const mat of [roofs, walls]) mat.color.setHex(night ? 0x59698f : 0xffffff);
      towers(night);
      signals.visible = night;
      for (const lamp of nightLights) lamp.visible = night;
      for (const obj of [plane.body, ghost.body])
        obj.traverse((o) => {
          if (o.material?.emissive && o.material.color)
            o.material.emissive.copy(o.material.color).multiplyScalar(night ? 0.35 : 0);
        });
    }
    function towers(night) {
      walls.emissive.setHex(night ? 0xfff3df : 0);
      walls.emissiveIntensity = night ? 1.65 : 0;
      curtain.emissive.setHex(night ? 0xd7f3ff : 0);
      curtain.emissiveIntensity = night ? 2.1 : 0;
      towerIvory.emissive.setHex(night ? 0x276ba0 : 0);
      stadiumMetal.emissive.setHex(night ? 0x325080 : 0);
      dome.material.emissive.setHex(night ? 0x0f8292 : 0);
      topDome.material.emissive.setHex(night ? 0x035866 : 0);
    }
    function refreshSurface(x, z) {
      if (horizon.paint()) backing.material.map.needsUpdate = true;
      // Refresh the nearest dirty ground patch per frame, preserving all meshes.
      let best = null,
        range = Infinity;
      for (const tile of stream.ready.values())
        if (tile.loaded && Surface.changed(tile)) {
          const d = (tile.ground.position.x - x) ** 2 + (tile.ground.position.z - z) ** 2;
          if (d < range) {
            range = d;
            best = tile;
          }
        }
      if (best) {
        const tex = best.ground.material.map;
        tex.image = terrain(best, tex.image.width).map;
        tex.needsUpdate = true;
      }
    }
    function render(v) {
      const { state: s, c, menu, t, roll, rival, alt } = v;
      const wide = camera.aspect > 1;
      lightingMode();
      for (const plume of plane.trails) {
        plume.visible = !menu && s.speed > 60;
        plume.scale.y = 0.7 + 0.3 * sin(t * 24);
        plume.position.z = 0.98 + 1.5 * plume.scale.y;
      }
      for (const plume of ghost.trails) plume.visible = false;
      const fpv = !menu && v.look.fpv;
      plane.ship.visible = !fpv;
      const fov = fpv
        ? Flight.clamp(68 * v.look.zoom, 46, 100)
        : 56 + (menu ? 0 : Math.max(0, s.speed - 55) * 0.22);
      if (Math.abs(camera.fov - fov) > 0.04) {
        camera.fov = fov;
        camera.updateProjectionMatrix();
      }
      const now = performance.now();
      if (last && now - last < 1200 && quality > 0.76) {
        total += now - last;
        samples++;
        if (samples >= 18) {
          if (total / samples > 55) {
            quality = Math.max(0.74, quality * 0.84);
            resize();
          }
          samples = 0;
          total = 0;
        }
      }
      last = now;
      gate.visible = hazard.visible = ghost.ship.visible = false;
      for (const d of dots) d.visible = false;
      beacon.color.setHex(sin(t * 4) > 0.6 ? 0xfff5cb : 0xfa3114);
      if (menu) {
        const a = sin(t * 0.1) * 0.18 - 0.1;
        camera.position.set(428 + sin(a) * 780, 285 + 10 * cos(t * 0.28), -3775 + cos(a) * 780);
        camera.lookAt(wide ? 430 : 511, wide ? 112 : 113, -3775);
        camera.updateMatrixWorld();
        const k = wide ? 0.46 : 0.09;
        over.set(k * camera.aspect * 5.317, wide ? 0.02 : 0.16, -10).applyMatrix4(camera.matrixWorld);
        drone(
          plane,
          over.x,
          over.y + 0.09 * sin(t * 2),
          over.z,
          2.48 + sin(t * 0.59) * 0.17,
          t,
          0.3 * cos(t),
          wide ? Math.min(1.31, camera.aspect * 0.72) : Math.min(1.14, camera.aspect * 1.35),
        );
        plane.ship.quaternion.copy(camera.quaternion);
        plane.ship.rotateY(-2.63 + sin(t * 0.45) * 0.19);
        plane.ship.rotateX(-0.49);
        plane.body.rotation.x = 0.018 * sin(t * 1.4);
      } else {
        const orbit = s.yaw + v.look.yaw,
          pitch = 0.464 + v.look.pitch,
          dx = sin(orbit),
          dz = -cos(orbit),
          y = alt + sin(t * 2) * 0.45;
        drone(plane, s.x, y, s.z, s.yaw, t, roll, wide ? 1.48 : 1.15);
        const radius = fpv ? 0 : 26.83 * v.look.zoom;
        camera.position.set(
          s.x - dx * radius * cos(pitch),
          y + radius * sin(pitch),
          s.z - dz * radius * cos(pitch),
        );
        camera.rotation.order = "YXZ";
        camera.rotation.set(0.214 - pitch, -orbit, -roll * (fpv ? 0.115 : 0.04), "YXZ");
        if (rival && Math.hypot(s.x - rival.x, s.z - rival.z) > 6) {
          ghost.ship.visible = true;
          drone(ghost, rival.x, alt, rival.z, rival.yaw, t, 0, 1.3);
        }
        if (!v.free && s.gate < c.gates.length) {
          const [gx, gz] = c.gates[s.gate],
            distance = Math.hypot(gx - s.x, gz - s.z);
          gate.visible = true;
          gate.position.set(gx, alt, gz);
          gate.rotation.y = Math.atan2(s.x - gx, s.z - gz);
          gate.scale.setScalar(c.radius);
          gate.teeth.rotation.z = t * 0.46;
          if (c.obstacles.includes(s.gate) && s.hit !== s.gate) {
            const [px, pz] = c.gates[s.gate - 1];
            hazard.visible = true;
            hazard.position.set((px + gx) / 2, alt, (pz + gz) / 2);
            hazard.rotation.y = gate.rotation.y;
            hazard.teeth.rotation.z = -t;
          }
          for (let j = 0; j < dots.length; j++) {
            const u = (j + 1) / 11,
              d = dots[j];
            d.visible = distance * u > 28 && distance * (1 - u) > c.radius;
            d.position.set(s.x + (gx - s.x) * u, alt - 4 + sin(t * 4 - j) * 1.5, s.z + (gz - s.z) * u);
            d.scale.setScalar(1.25 + 0.46 * sin(t * 6 - j));
          }
        }
      }
      skybox.position.copy(camera.position);
      refreshSurface(camera.position.x, camera.position.z);
      visible(camera.position.x, camera.position.z);
      trafficTick(camera.position.x, camera.position.z, t);
      renderer.render(scene, camera);
    }
    return {
      render,
      resize,
      view,
      maxFilmSize: renderer.capabilities.maxTextureSize,
      renderFilm: (world, eye) => renderer.render(world, eye),
    };
  }
  // Software projection for Telegram WebViews without WebGL2.
  function initLite(host, data, stream) {
    const view = canvas(1),
      g = view.getContext("2d", { alpha: false, willReadFrequently: true });
    host.replaceChildren(view);
    function attach(tile) {
      Surface.prepare(tile);
      tile.surface = terrain(tile, 768).map;
      tile.buildings.sort((p, q) => p[3] - q[3]);
    }
    function resize() {
      view.width = innerWidth;
      view.height = innerHeight;
    }
    resize();

    function render({ state: s, c, menu, t, alt, free, rival, look }) {
      const w = view.width,
        h = view.height,
        wide = w > h;
      const x = menu ? 428 : s.x,
        z = menu ? -3760 : s.z,
        a = menu ? 0.4 + sin(t * 0.1) * 0.2 : s.yaw + look.yaw;
      stream.update(x, z, attach, () => {});
      for (const tile of stream.ready.values())
        if (tile.loaded && Surface.changed(tile)) {
          tile.surface = terrain(tile, 768).map;
          break;
        }
      const scale = menu ? 1 : (Math.min(w / 500, h / 730) * 100) / (alt * look.zoom);
      const cx = w * (menu && wide ? 0.66 : 0.5),
        cy = h * (menu ? 0.52 : wide ? 0.62 : 0.72),
        pitch = menu ? 0.68 : Flight.clamp(0.68 + 0.45 * look.pitch, 0.39, 1);
      const rx = (u, v) => cx + scale * ((u - x) * cos(a) + (v - z) * sin(a));
      const ry = (u, v) => cy + pitch * scale * ((v - z) * cos(a) - (u - x) * sin(a));
      g.fillStyle = Surface.isNight() ? "#131c32" : "#93af9a";
      g.fillRect(0, 0, w, h);
      g.save();
      g.translate(cx, cy);
      g.scale(scale, scale * pitch);
      g.rotate(-a);
      for (const tile of stream.ready.values())
        if (tile.surface) {
          const [a, b, u, v] = tile.bounds;
          g.drawImage(tile.surface, a - x, b - z, u - a, v - b);
        }
      g.restore();
      for (const tile of stream.ready.values())
        for (const p of tile.buildings) {
          const xx = rx(p[2], p[3]),
            zz = ry(p[2], p[3]);
          if (xx < -120 || xx > w + 120 || zz < -110 || zz > h + 220) continue;
          const high = Math.min(150, p[0]) * 0.55 * scale;
          for (const pass of [0, 1]) {
            g.beginPath();
            for (let j = 2; j < p.length; j += 2)
              g.lineTo(rx(p[j], p[j + 1]), ry(p[j], p[j + 1]) - high * pass);
            g.closePath();
            g.fillStyle = Surface.isNight()
              ? pass
                ? "#43516c"
                : "#101429"
              : pass
                ? "#ece6cd"
                : "#586e78";
            g.fill();
            if (!pass) {
              g.lineWidth = Math.min(20, high);
              g.strokeStyle = Surface.isNight() ? "#2b2d42" : "#72838a";
              g.stroke();
            }
          }
        }
      if (!menu && !free && s.gate < c.gates.length) {
        const [u, v] = c.gates[s.gate];
        g.setLineDash([6, 10]);
        g.strokeStyle = "#eeff9c";
        g.lineWidth = 3;
        g.beginPath();
        g.moveTo(cx, cy);
        g.lineTo(rx(u, v), ry(u, v));
        g.stroke();
        g.setLineDash([]);
        function ring(px, pz, r, color) {
          g.beginPath();
          g.ellipse(rx(px, pz), ry(px, pz), r * scale, r * scale * pitch, 0, 0, TAU);
          g.fillStyle = color + "55";
          g.fill();
          g.lineWidth = 6;
          g.strokeStyle = color;
          g.stroke();
        }
        ring(u, v, c.radius, "#deff41");
        if (c.obstacles.includes(s.gate) && s.hit !== s.gate) {
          const prev = c.gates[s.gate - 1];
          ring((u + prev[0]) / 2, (v + prev[1]) / 2, 31, "#ff2945");
        }
      }
      if (rival) {
        g.fillStyle = "#24cbff";
        g.beginPath();
        g.arc(rx(rival.x, rival.z), ry(rival.x, rival.z), 11, 0, TAU);
        g.fill();
      }
      g.save();
      g.translate(cx, cy + sin(t * 2) * 3);
      g.scale(menu ? Math.min(3, w / 160) : 0.68, menu ? Math.min(2.4, w / 210) : 0.68);
      g.rotate(menu ? -0.28 : -look.yaw);
      for (let ax of [-42, 42])
        for (let az of [-32, 32]) {
          g.strokeStyle = "#102239";
          g.lineWidth = 9;
          g.beginPath();
          g.moveTo(0, 0);
          g.lineTo(ax, az);
          g.stroke();
          g.fillStyle = "#102239ad";
          g.beginPath();
          g.arc(ax, az, 23, 0, TAU);
          g.fill();
          g.strokeStyle = "#f1fcff";
          g.lineWidth = 2;
          g.stroke();
          g.save();
          g.translate(ax, az);
          g.rotate(t * 23);
          g.fillStyle = "#edf4ff";
          g.fillRect(-21, -2, 42, 4);
          g.fillStyle = "#fc6524";
          g.beginPath();
          g.arc(0, 0, 6, 0, TAU);
          g.fill();
          g.restore();
        }
      g.fillStyle = "#081a2a";
      g.beginPath();
      g.ellipse(0, 2, 18, 37, 0, 0, TAU);
      g.fill();
      g.fillStyle = "#ff6828";
      g.beginPath();
      g.ellipse(0, 0, 15, 31, 0, 0, TAU);
      g.fill();
      g.fillStyle = "#182535";
      g.fillRect(-10, -24, 20, 14);
      g.fillStyle = "#c8ff47";
      g.fillRect(-10, 20, 20, 4);
      g.restore();
    }
    return { render, resize, view, lite: true };
  }

  async function create(host, data, region) {
    const stream = Atlas.stream(region),
      minimap = Atlas.overview(region, data);
    // A stalled tile request must not hold the loading screen forever.
    await Promise.race([stream.prime(428, -3000), new Promise((done) => setTimeout(done, 12000))]);
    const extras = { minimap, bounds: region.bounds, safeAltitude: stream.safeAltitude, region };
    if (typeof T !== "undefined" && typeof WebGL2RenderingContext !== "undefined") {
      try {
        return { ...init3D(host, data, stream), ...extras };
      } catch (e) {
        console.warn("WebGL2", e.message);
      }
    }
    return { ...initLite(host, data, stream), ...extras };
  }
  return { create };
})();
