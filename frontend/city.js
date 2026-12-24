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

  function terrain(data, size) {
    const c = canvas(size),
      g = c.getContext("2d", { willReadFrequently: true }),
      random = rng(2026 + data.bounds[0] * 713 + data.bounds[1]);
    const [x, z, r, b] = data.bounds;
    g.scale(size / (r - x), size / (b - z));
    g.translate(-x, -z);
    // Tabiiyroq yer foni (sun'iy yo'ldosh rangiga yaqin)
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
      g.fillStyle = ["#5d7a56", "#6b8252", "#628258", "#517860", "#63784d"][Math.floor(random() * 5)];
      g.fill();
      for (let i = 0; i < p.length; i += 4) {
        tree(p[i] + random() * 9, p[i + 1] + random() * 9);
      }
    }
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
      g.fillStyle = random() > 0.5 ? "#3863271d" : "#d9d0a020";
      g.fillRect(x + random() * (r - x), z + random() * (b - z), random() * 13, random() * 12);
    }
    g.lineJoin = "round";
    g.lineCap = "round";
    // Haqiqiy Anhor/kanal suv rangi
    for (const p of data.water) {
      trace(p);
      g.fillStyle = "#2c6d7a";
      g.fill();
    }
    for (const p of data.streams) {
      trace(p, 1);
      g.lineWidth = p[0];
      g.strokeStyle = "#28616d";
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
            ? "#c9bfb0"
            : pass === 1
              ? p[0] <= 3
                ? "#c9c0b2"
                : p[0] < 7
                  ? "#8a8d87"
                  : "#45494f"
              : "#ebe6cc";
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
      g.fillStyle = "#22333357";
      g.beginPath();
      g.arc(t[0] - 5, t[1] + 4, t[2] + 0.8, 0, TAU);
      g.fill();
      g.fillStyle = random() < 0.5 ? "#3f693e" : "#346647";
      g.beginPath();
      g.arc(t[0], t[1], t[2], 0, TAU);
      g.fill();
    }
    return { map: c, trees };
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
      [1, "#c4d9e8"],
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
    haze.addColorStop(0, "#c4d9e800");
    haze.addColorStop(1, "#c4d9e8");
    g.fillStyle = haze;
    g.fillRect(0, 487, 2048, 537);
    return c;
  }

  function facade() {
    const c = canvas(128, 64),
      ctx = c.getContext("2d"),
      rand = rng(9);
    ctx.fillStyle = "#f2f0ea";
    ctx.fillRect(0, 0, 128, 64);
    for (let y = 0; y < 64; y += 16) {
      ctx.fillStyle = "#c8cbd1";
      ctx.fillRect(0, y + 14, 128, 2);
      for (let x = 0; x < 128; x += 16) {
        ctx.fillStyle = rand() > 0.66 ? "#6489a1" : "#3f5d78";
        ctx.fillRect(x + 2, y + 2, 12, 10);
        ctx.fillStyle = "#243a4f";
        ctx.fillRect(x + 2, y + 2, 12, 2);
        ctx.fillStyle = "#b8cbd6";
        ctx.fillRect(x + 8, y + 3, 1, 9);
        ctx.fillStyle = "#e8d8b566";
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
    // Kinodek ranglar (ACESFilmic ToneMapping)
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
    // Tabiiy atmosfera tumani
    scene.fog = new T.FogExp2(0xc4d9e8, 0.00075);

    // Issiq quyosh + sovuq osmon aksi
    const sun = new T.DirectionalLight(0xfff1dc, 2.4);
    sun.position.set(160, 220, -110);
    scene.add(new T.HemisphereLight(0xdceeff, 0x5d6e58, 1.35), sun);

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
    const skybox = mesh(
      scene,
      new T.SphereGeometry(5400, 40, 32),
      plain(0xffffff, { side: T.BackSide, map: texture(sky()), fog: false, depthWrite: false }),
    );
    skybox.renderOrder = -2;
    const backing = mesh(
      scene,
      new T.PlaneGeometry(9000, 9000),
      plain(0x8a997f, { depthWrite: false }),
      0,
      -2,
      0,
    );
    backing.rotation.x = -PI / 2;
    backing.renderOrder = -1;
    const windows = texture(facade());
    windows.wrapS = windows.wrapT = T.RepeatWrapping;
    const topSheet = canvas(256),
      topCtx = topSheet.getContext("2d");
    topCtx.fillStyle = "#e8eceb";
    topCtx.fillRect(0, 0, 256, 256);
    for (let i = 0; i < 256; i += 32) {
      topCtx.fillStyle = "#cbd3d6";
      topCtx.fillRect(i, 0, 1, 256);
      topCtx.fillRect(0, i, 256, 1);
    }
    for (const [x, z] of [
      [31, 34],
      [75, 34],
      [118, 34],
      [166, 135],
    ]) {
      topCtx.fillStyle = "#7f9099";
      topCtx.fillRect(x - 7, z + 6, 25, 25);
      topCtx.fillStyle = "#c2c4c0";
      topCtx.fillRect(x, z, 24, 24);
      topCtx.fillStyle = "#526575";
      topCtx.beginPath();
      topCtx.arc(x + 12, z + 12, 8, 0, TAU);
      topCtx.fill();
    }
    const roofMap = texture(topSheet);
    roofMap.wrapS = roofMap.wrapT = T.RepeatWrapping;

    // Realistik PBR binolar (quyosh va oyna aksini qabul qiladi)
    const walls = new T.MeshStandardMaterial({
      vertexColors: true,
      map: windows,
      roughness: 0.55,
      metalness: 0.2,
      side: T.DoubleSide,
    });
    const roofs = new T.MeshStandardMaterial({
      vertexColors: true,
      map: roofMap,
      roughness: 0.85,
      metalness: 0.05,
      side: T.DoubleSide,
    });

    const rand = rng(961);
    const wallColors = [0xf5ebd8, 0xd9cec0, 0xdce0e5, 0xc7dce3, 0xded3bb, 0xcfc6b2];
    const roofColors = [0xe8e5d5, 0xd4ccc0, 0xaebbc0, 0xc9937a, 0xd9d2c0, 0xd1d0c6];
    const tiles = new Set(),
      streets = new Map();

    function attach(data) {
      const land = terrain(data, low() ? 896 : 1408),
        [x, z, r, b] = data.bounds;
      const tex = texture(land.map);
      tex.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
      data.ground = mesh(
        scene,
        new T.PlaneGeometry(r - x, b - z),
        lit(0xffffff, { map: tex }),
        (x + r) / 2,
        0,
        (z + b) / 2,
      );
      data.ground.rotation.x = -PI / 2;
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
    scene.add(traffic);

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
          if (n >= 650) break trafficLoop;
        }
      traffic.count = n;
      traffic.instanceMatrix.needsUpdate = true;
    }

    // Silliqroq va tabiiyroq daraxtlar
    const treeGeo = new T.IcosahedronGeometry(1, 2),
      treeMat = new T.MeshStandardMaterial({
        color: 0xffffff,
        roughness: 0.92,
        metalness: 0.0,
        flatShading: false,
      });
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
        const h = isNest(p) ? 19 : p[0],
          n = p.length / 2 - 1;
        if (h === 375) continue;
        const base = roof.length / 3;
        const vertices = [];
        const colorIndex = Math.abs(17 * p[2] + 31 * p[3]) % 6;
        const top = tint.setHex(h >= 45 ? 0xc2d4d9 : roofColors[colorIndex]);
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
            [0xa87861, 0xa3a29b, 0x76828a, 0x995648, 0x7d878f, 0xa6947a][colorIndex],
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
        const paint = tint.setHex(h >= 45 ? 0x8bb6cc : wallColors[colorIndex]);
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
          uv.push(0, 0, w, 0, w, v, 0, v);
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
          transform.scale.set(r, r * 1.24, r);
          transform.updateMatrix();
          trees.setMatrixAt(i, transform.matrix);
          trees.setColorAt(
            i,
            tint.setHex([0x47612c, 0x20523a, 0x2e6637, 0x5c7830][Math.floor(rand() * 4)]),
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
    // <-- Shu yerdan pastga o'zingizdagi eski city.js ning qolgan qismini qoldiring
