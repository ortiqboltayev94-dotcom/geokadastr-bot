/* GeoPoyga. Coordinates are metres east and south of the local map origin.
 * Realistik GLB qatlami: assets/model.glb (dron) + assets/buildings/*.glb (22 ta Toshkent binosi)
 * + lazy loading, exclusionRadius va DRACOLoader qo'llab-quvvatlashi.
 */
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

  const low = () => Math.min(innerWidth, innerHeight) < 600 || matchMedia("(pointer:coarse)").matches;
  const isNest = (p) => p[0] === 195 && Math.abs(p[2] + 2321) < 102 && Math.abs(p[3] + 41) < 44;

  // models.json dan olingan 22 ta haqiqiy Toshkent binosi (x, z, scale, rotationY, exclusionRadius)
  const LANDMARK_MODELS = [
    { id: "telebashka", name: "Tashkent Tower", file: "buildings/telebashka.glb", x: 478.24, z: -3831.83, scale: 0.33, rotationY: 0.4, exclusionRadius: 20, fallback: "tower" },
    { id: "nestone", name: "Nest One", file: "buildings/nestone.glb", x: -2258.32, z: -125.72, scale: 15, rotationY: 1.5, exclusionRadius: 22, fallback: "nest" },
    { id: "amurtemur", name: "Amur Temur Xiyoboni", file: "buildings/amurtemur.glb", x: 60.45, z: -23.11, scale: 1.2, rotationY: 2.6, exclusionRadius: 12 },
    { id: "uz_hotel", name: "Hotel Uzbekistan", file: "buildings/uz_hotel.glb", x: 320.25, z: -39.14, scale: 1.1, rotationY: -0.005, exclusionRadius: 42, fallback: "hotel" },
    { id: "drujba", name: "Xalqlar Do'stligi saroyi", file: "buildings/drujba.glb", x: -3157.36, z: 263.39, scale: 1.05, rotationY: -0.005, exclusionRadius: 48 },
    { id: "chorsubozor_dark", name: "Chorsu", file: "buildings/chorsubozor_dark.glb", x: -3660.48, z: -1709.47, scale: 0.75, rotationY: -0.005, exclusionRadius: 60, fallback: "bazaar" },
    { id: "Hazrati_Imam_Base_light_v", name: "Hazrat Imam Ansambli", file: "buildings/Hazrati_Imam_Base_light_v.glb", x: -3162.46, z: -2935.74, scale: 0.75, rotationY: 0.005, exclusionRadius: 31 },
    { id: "Barakkhan_Madrasah_light_v", name: "Baroqxon madrasasi", file: "buildings/Barakkhan_Madrasah_light_v.glb", x: -3305.03, z: -2906.33, scale: 0.76, rotationY: 0.005, exclusionRadius: 25 },
    { id: "Muyi_Muborak_light_v", name: "Muyi-Muborak Madrasasi", file: "buildings/Muyi_Muborak_light_v.glb", x: -3238.89, z: -2880.56, scale: 0.76, rotationY: 0.005, exclusionRadius: 18 },
    { id: "TillyaSheikh_dark_v", name: "Tillashayx masjidi", file: "buildings/TillyaSheikh_dark_v.glb", x: -3266.65, z: -2798.52, scale: 0.76, rotationY: 0.01, exclusionRadius: 28 },
    { id: "Kukeldash_Tashkent", name: "Ko'kaldosh madrasasi", file: "buildings/Kukeldash_Tashkent.glb", x: -3577.04, z: -1364.93, scale: 0.76, rotationY: -0.03, exclusionRadius: 38 },
    { id: "Mosque_Khoja_NIGHT_Corona_Beauty", name: "Xo'ja Axror Vali jome masjidi", file: "buildings/Mosque_Khoja_NIGHT_Corona_Beauty.glb", x: -3441.33, z: -1403.63, scale: 0.76, rotationY: 0.01, exclusionRadius: 35 },
    { id: "ezkgulik_arkasi", name: "Ezgulik arkasi", file: "buildings/ezkgulik_arkasi.glb", x: -829.31, z: -521.8, scale: 0.76, rotationY: 0.005, exclusionRadius: 15 },
    { id: "uz_tarix_muziyi", name: "Uzbekistan tarixi muzeyi", file: "buildings/uz_tarix_muziyi.glb", x: -807.74, z: -58.49, scale: 0.76, rotationY: 0.005, exclusionRadius: 42 },
    { id: "Shayx_xovandi_maqbarasi", name: "Shayx Xovandi Tohur maqbarasi", file: "buildings/Shayx_xovandi_maqbarasi.glb", x: -1716.31, z: -1325.12, scale: 0.76, rotationY: 0.005, exclusionRadius: 15 },
    { id: "Tolebi_maqbarasi", name: "Tolebi maqbarasi", file: "buildings/Tolebi_maqbarasi.glb", x: -1716.98, z: -1325.01, scale: 0.76, rotationY: 0.005, exclusionRadius: 12 },
    { id: "7331-humo-arina", name: "Humo Arena", file: "buildings/7331-humo-arina.glb", x: -2253.65, z: 348.67, scale: 5.024, rotationY: 0.966814692820414, exclusionRadius: 105 },
    { id: "6880-temuriylar-tarixi-davlat-muzeyi", name: "Temuriylar tarixi davlat muzeyi", file: "buildings/6880-temuriylar-tarixi-davlat-muzeyi.glb", x: 2.24, z: -292.55, scale: 4.7341, rotationY: 0.666814692820414, exclusionRadius: 31, fallback: "museum" },
    { id: "7244-oq-machit", name: "Oq machit", file: "buildings/7244-oq-machit.glb", x: -315.3, z: -2707.15, scale: 5.024, rotationY: 2.37681469282041, exclusionRadius: 33 },
    { id: "4980-islom-sivilizatsiyasi-markazi", name: "Islom sivilizatsiyasi markazi", file: "buildings/4980-islom-sivilizatsiyasi-markazi.glb", x: -3225.7, z: -2666.42, scale: 0.7503, rotationY: 0, exclusionRadius: 75 },
    { id: "paxtakor-std", name: "Paxtakor stadioni", file: "buildings/paxtakor-std.glb", x: -1567.65, z: -497.8, scale: 0.7, rotationY: 0, exclusionRadius: 95, fallback: "stadium" },
    { id: "bunyodkor", name: "Bunyodkor stadioni", file: "buildings/bunyodkor.glb", x: -5549.38, z: 3414.08, scale: 0.7, rotationY: 0, exclusionRadius: 130, fallback: "milliy" },
  ];

  // Karbon fiber bump/albedo naqshi (assets/model.glb dron korpusi uchun)
  function carbonPattern() {
    const c = canvas(64, 64),
      g = c.getContext("2d");
    g.fillStyle = "#181c22";
    g.fillRect(0, 0, 64, 64);
    for (let y = 0; y < 64; y += 8) {
      for (let x = 0; x < 64; x += 8) {
        const alt = ((x + y) / 8) % 2 === 0;
        g.fillStyle = alt ? "#252b34" : "#12151a";
        g.fillRect(x, y, 7, 3);
        g.fillStyle = alt ? "#151920" : "#2b323d";
        g.fillRect(x, y + 4, 7, 3);
      }
    }
    return c;
  }

  // GLTFLoader + ixtiyoriy DRACOLoader yaratish (vendor/ ichida mavjud bo'lsa)
  function createGLTFLoader(lib) {
    const root = lib || window.THREE || {};
    const Loader = root.GLTFLoader || (window.THREE && window.THREE.GLTFLoader) || window.GLTFLoader;
    if (!Loader) {
      console.warn("[GeoPoyga] GLTFLoader topilmadi — index.html ga GLTFLoader qo'shilmagan.");
      return null;
    }
    const loader = new Loader();
    const Draco = root.DRACOLoader || (window.THREE && window.THREE.DRACOLoader) || window.DRACOLoader;
    if (Draco && typeof loader.setDRACOLoader === "function") {
      try {
        const draco = new Draco();
        draco.setDecoderPath("/game/assets/draco/");
        loader.setDRACOLoader(draco);
      } catch (e) {
        console.warn("DRACOLoader", e.message);
      }
    }
    return loader;
  }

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
      g.fillStyle = ["#465b36", "#637345", "#55683d", "#364a2e", "#67704d"][Math.floor(random() * 5)];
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
            ? "#acaa9a99"
            : pass === 1
              ? p[0] <= 3
                ? "#b4aca099"
                : p[0] < 7
                  ? "#95958ccd"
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
    g.fillStyle = "#16273f2e";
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
      g.fillStyle = random() < 0.5 ? "#465b36" : "#364a2e";
      g.beginPath();
      g.arc(t[0], t[1], t[2], 0, TAU);
      g.fill();
    }
    Surface.illuminate(g, data);
    if (!buildWater) return { map: c, trees };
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
    const grad = g.createLinearGradient(0, 125, 0, 517);
    for (const [f, col] of [
      [0, "#385e82"],
      [0.48, "#6b94b2"],
      [0.8, "#a8c2d2"],
      [0.97, "#d5d9d6"],
      [1, "#b6cad6"],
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
    for (let i = 0; i < 4; i++) {
      g.beginPath();
      g.moveTo(0, 598);
      for (let x = 0; x <= 2048; x++) {
        const a = (x * TAU) / 2048;
        let h = 0;
        for (let j = 0; j < 6; j++) h += sin((9 + i + j * 3) * 2 ** j * a + i * 4 + j) * 0.52 ** j;
        const relief = 0.19 + 0.81 * (0.5 - 0.5 * cos(a + 0.6)) ** 2;
        g.lineTo(x, 508 + 3 * i - relief * (1 - i * 0.2) * (20 + 8 * h));
      }
      g.lineTo(2048, 598);
      g.closePath();
      g.fillStyle = ["#afc7d884", "#9bb7ce9d", "#a5bece", "#b8cfd8"][i];
      g.fill();
    }
    const haze = g.createLinearGradient(0, 487, 0, 515);
    haze.addColorStop(0, "#b6cad600");
    haze.addColorStop(1, "#b6cad6");
    g.fillStyle = haze;
    g.fillRect(0, 487, 2048, 537);
    return c;
  }

  function weather(g, rand, amount) {
    const im = g.getImageData(0, 0, g.canvas.width, g.canvas.height);
    for (let i = 0; i < im.data.length; i += 4) {
      const variation = (rand() + rand() - 1) * amount;
      for (let c = 0; c < 3; c++) im.data[i + c] += variation;
    }
    g.putImageData(im, 0, 0);
  }

  function facade() {
    const c = canvas(512, 256),
      g = c.getContext("2d"),
      rand = rng(905);
    g.fillStyle = "#baafa0";
    g.fillRect(0, 0, 512, 256);
    for (let y = 0; y < 256; y += 64)
      for (let x = 0; x < 512; x += 64) {
        const plaster = g.createLinearGradient(x, y, x + 3, y + 64);
        plaster.addColorStop(0, "#aeaba3");
        plaster.addColorStop(0.16, "#d6cec0");
        plaster.addColorStop(0.94, rand() < 0.55 ? "#c6beb3" : "#d1c7b6");
        plaster.addColorStop(1, "#aba499");
        g.fillStyle = plaster;
        g.fillRect(x, y, 63, 63);
        g.fillStyle = "#ffffff37";
        g.fillRect(x, y + 2, 63, 1);
        for (let j = 0; j < 16; j++) {
          g.fillStyle = "rgba(72,57,33," + rand() * 0.1 + ")";
          g.fillRect(x + 8 + rand() * 46, y + 51, rand() * 2, rand() * 12);
        }
        g.fillStyle = "#514c45";
        g.fillRect(x + 9, y + 9, 46, 44);
        g.fillStyle = "#89857c";
        g.fillRect(x + 11, y + 12, 43, 40);
        g.fillStyle = "#c4bfb3";
        g.fillRect(x + 12, y + 14, 40, 36);
        const reflection = g.createLinearGradient(0, y + 15, 0, y + 49);
        const tint = rand();
        reflection.addColorStop(0, "#30414a");
        reflection.addColorStop(0.1, tint < 0.3 ? "#78929b" : "#96adb6");
        reflection.addColorStop(0.58, tint < 0.6 ? "#596c73" : "#485c65");
        reflection.addColorStop(1, "#253237");
        for (const u of [x + 14, x + 33]) {
          g.fillStyle = reflection;
          g.fillRect(u, y + 15, 17, 33);
          g.fillStyle = "#23292d";
          g.fillRect(u, y + 23, 17, 1);
          g.fillStyle = "#171e2459";
          g.fillRect(u, y + 15, 2, 33);
          if (rand() < 0.29) {
            g.fillStyle = "#c8beaa8a";
            g.fillRect(u, y + 16, 17, 6 + rand() * 23);
          }
        }
        g.fillStyle = "#51463765";
        g.fillRect(x + 7, y + 52, 48, 4);
        g.fillStyle = "#e2ddd5";
        g.fillRect(x + 8, y + 50, 48, 2);
      }
    weather(g, rand, 14);
    return c;
  }

  function roofSurface() {
    const c = canvas(512),
      g = c.getContext("2d"),
      rand = rng(112);
    g.fillStyle = "#99958d";
    g.fillRect(0, 0, 512, 512);
    for (let y = 0; y < 512; y += 32) {
      g.fillStyle = rand() < 0.5 ? "#493e3611" : "#f7f5ee13";
      g.fillRect(0, y, 512, 32);
      g.fillStyle = "#27241b49";
      g.fillRect(0, y, 512, 1);
      g.fillRect(Math.floor(rand() * 512), y, 1, 32);
      g.fillStyle = "#fef9f639";
      g.fillRect(0, y + 1, 512, 1);
    }
    for (let k = 0; k < 75; k++) {
      const x = rand() * 512,
        y = rand() * 512;
      g.fillStyle = "#5546330e";
      g.fillRect(x, y, rand() * 50, rand() * 31);
    }
    weather(g, rand, 48);
    for (const [x, y, w, h] of [
      [58, 86, 28, 32],
      [92, 86, 28, 32],
      [126, 86, 28, 32],
      [336, 312, 34, 42],
      [376, 312, 34, 42],
      [182, 412, 21, 25],
    ]) {
      g.fillStyle = "#3d393582";
      g.fillRect(x - 8, y + 7, w + 4, h);
      g.fillStyle = "#555653";
      g.fillRect(x - 2, y + 1, w + 3, h + 2);
      g.fillStyle = "#bcbdb5";
      g.fillRect(x, y, w, h);
      g.fillStyle = "#404343";
      g.beginPath();
      g.arc(x + w / 2, y + w / 2, w * 0.38, 0, TAU);
      g.fill();
      g.fillStyle = "#a3a5a3";
      for (let j = 3; j < w - 2; j += 3) g.fillRect(x + j, y + 2, 1, h - 4);
      g.fillRect(x + 3, y + h - 6, w - 6, 2);
    }
    return c;
  }

  function foliage() {
    const c = canvas(512, 256),
      g = c.getContext("2d"),
      rand = rng(137);
    for (let layer = 0; layer < 2; layer++) {
      const cx = 128 + layer * 256;
      const lobes = [];
      for (let i = 0; i < 39; i++) {
        const angle = i * 2.4,
          rad = Math.sqrt((i + 0.5) / 39) * (80 + rand() * 13);
        const x = cx + cos(angle) * rad,
          y = 128 + sin(angle) * rad;
        lobes.push([x, y, 18 + rand() * 14]);
        g.lineWidth = 1 + rand() * 2.4;
        g.strokeStyle = "#7f6952";
        g.beginPath();
        g.moveTo(cx, layer ? 128 : 245);
        g.quadraticCurveTo(cx, 148, x, y);
        g.stroke();
      }
      lobes.sort((a, b) => b[1] - a[1]);
      for (const [x, y, r] of lobes) {
        const light = (0.86 + rand() * 0.23) * (layer ? 1.09 : 1.16 - y * 0.0012);
        for (let k = 0; k < 195; k++) {
          const a = rand() * TAU,
            s = rand() ** 0.54 * r,
            dx = cos(a) * s,
            dy = sin(a) * s;
          const l = Math.min(255, Math.round(light * (195 + rand() * 75 - dy * 1.8 + dx * 0.6)));
          g.fillStyle = "rgb(" + l + "," + l + "," + Math.round(l * 0.91) + ")";
          g.beginPath();
          g.ellipse(x + dx, y + dy, 1.6 + rand() * 3, 0.95 + rand() * 2.4, a, 0, TAU);
          g.fill();
        }
      }
    }
    return c;
  }

  function crownGeometry() {
    const xyz = [],
      uv = [],
      normals = [],
      index = [];
    for (let k = 0; k < 4; k++) {
      const a = (k * PI) / 3,
        top = k === 3;
      for (const [u, v] of [
        [0, 0],
        [1, 0],
        [1, 1],
        [0, 1],
      ]) {
        const x = (2 * u - 1) * (top ? 0.94 : 1.1),
          z = (1 - 2 * v) * 0.94;
        if (top) xyz.push(x, 1.39 + x * 0.09, z);
        else xyz.push(x * cos(a), 0.29 + v * 2.06, x * sin(a));
        uv.push((top ? 0.5 : 0) + 0.01 + u * 0.48, 0.01 + 0.98 * v);
        normals.push(top ? 0 : x * cos(a) * 0.5, 1, top ? 0 : x * sin(a) * 0.5);
      }
      const i = k * 4;
      index.push(i, i + 1, i + 2, i, i + 2, i + 3);
    }
    const geo = new T.BufferGeometry();
    geo.setAttribute("position", new T.Float32BufferAttribute(xyz, 3));
    geo.setAttribute("normal", new T.Float32BufferAttribute(normals, 3));
    geo.setAttribute("uv", new T.Float32BufferAttribute(uv, 2));
    geo.setIndex(index);
    return geo;
  }

  function sedanGeometry(profile) {
    const xyz = [],
      idx = [];
    for (const [z, w, b, h] of profile) xyz.push(-w, b, z, w, b, z, w * 0.89, h, z, -w * 0.89, h, z);
    for (let i = 0; i < profile.length - 1; i++)
      for (let j = 0; j < 4; j++) {
        const a = i * 4 + j,
          b = i * 4 + ((j + 1) % 4);
        idx.push(a, b, b + 4, a, b + 4, a + 4);
      }
    const n = xyz.length / 3 - 4;
    idx.push(0, 2, 1, 0, 3, 2, n, n + 1, n + 2, n, n + 2, n + 3);
    const geo = new T.BufferGeometry();
    geo.setAttribute("position", new T.Float32BufferAttribute(xyz, 3));
    geo.setIndex(idx);
    geo.computeVertexNormals();
    return geo;
  }

  function rotorBlur() {
    const c = canvas(128),
      g = c.getContext("2d");
    const radial = g.createRadialGradient(64, 64, 0, 64, 64, 64);
    for (const [at, a] of [
      [0, 0],
      [0.14, 0.06],
      [0.28, 0.28],
      [0.64, 0.16],
      [0.86, 0.12],
      [0.94, 0.22],
      [1, 0],
    ])
      radial.addColorStop(at, "rgba(193,201,205," + a + ")");
    g.fillStyle = radial;
    g.fillRect(0, 0, 128, 128);
    return c;
  }

  function worldImagery(scene, renderer, [lon0, lat0], mobile, stream) {
    const base = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/";
    const credit = document.getElementById("esri");
    const visible = new Map();
    const outgoing = [];
    let fadeAt = 0;
    const parallel = mobile ? 2 : 3;
    let active = 0,
      errors = 0,
      retryAt = 0,
      lastX = Infinity,
      lastZ = Infinity,
      zoom = 0;
    const lon = (x) => lon0 + x / 83616;
    const lat = (z) => lat0 - z / 111100;
    const worldX = (i, n) => ((360 * i) / n - 180 - lon0) * 83616;
    const worldZ = (j, n) =>
      (lat0 - (Math.atan(Math.sinh(PI * (1 - (2 * j) / n))) * 180) / PI) * 111100;
    function release(t) {
      t.controller?.abort();
      if (!t.plane) return;
      scene.remove(t.plane);
      t.plane.material.map.dispose();
      t.plane.material.dispose();
      t.plane.geometry.dispose();
    }
    function drape(t, image) {
      const side = mobile ? 384 : 512;
      const patch = canvas(side),
        g = patch.getContext("2d");
      g.drawImage(image, 0, 0, side, side);
      const left = t.x - t.w * 0.5,
        top = t.z - t.h * 0.5;
      g.scale(side / t.w, side / t.h);
      g.translate(-left, -top);
      g.globalCompositeOperation = "destination-out";
      g.lineCap = g.lineJoin = "round";
      for (const sector of stream.ready.values()) {
        const [x, z, r, b] = sector.bounds;
        if (r < left || b < top || x > left + t.w || z > top + t.h) continue;
        for (const p of sector.roads) {
          const width = p[0];
          if (width < 5 || width > 30) continue;
          g.beginPath();
          g.moveTo(p[1], p[2]);
          for (let k = 3; k < p.length; k += 2) g.lineTo(p[k], p[k + 1]);
          g.lineWidth = width;
          g.strokeStyle = width >= 10 ? "#000a" : "#0006";
          g.stroke();
        }
      }
      return patch;
    }
    function mount(t, image) {
      const map = new T.CanvasTexture(drape(t, image));
      map.colorSpace = T.SRGBColorSpace;
      map.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
      map.needsUpdate = true;
      const geo = new T.PlaneGeometry(t.w, t.h, 6, 6);
      geo.rotateX(-PI / 2);
      const colors = new Float32Array(geo.attributes.position.count * 4).fill(1);
      geo.setAttribute("color", new T.Float32BufferAttribute(colors, 4));
      const mat = new T.MeshStandardMaterial({
        map,
        roughness: 0.94,
        vertexColors: true,
        transparent: true,
        depthWrite: false,
        polygonOffset: true,
        polygonOffsetFactor: -1,
        polygonOffsetUnits: -1,
      });
      t.plane = new T.Mesh(geo, mat);
      t.plane.position.set(t.x, 0, t.z);
      t.plane.receiveShadow = true;
      t.loaded = performance.now();
      mat.opacity = 0;
      t.plane.renderOrder = -1;
      scene.add(t.plane);
    }
    async function load(t) {
      active++;
      const ctrl = (t.controller = new AbortController());
      const timer = setTimeout(() => ctrl.abort(), 7000);
      let localURL;
      try {
        const res = await fetch(base + t.key, {
          mode: "cors",
          credentials: "omit",
          referrerPolicy: "no-referrer",
          cache: "no-store",
          signal: ctrl.signal,
        });
        if (!res.ok || !res.headers.get("Content-Type")?.startsWith("image/"))
          throw Error("Imagery unavailable");
        const img = new Image();
        localURL = URL.createObjectURL(await res.blob());
        img.src = localURL;
        await img.decode();
        if (visible.get(t.key) !== t) return;
        if (ctrl.signal.aborted) throw Error("Imagery timeout");
        if (img.naturalWidth !== 256 || img.naturalHeight !== 256) throw Error("Invalid imagery");
        t.image = img;
        errors = 0;
      } catch {
        if (visible.get(t.key) === t) {
          t.retryAt = performance.now() + 30000;
          if (++errors >= parallel) {
            retryAt = t.retryAt;
            errors = 0;
          }
        }
      } finally {
        active--;
        clearTimeout(timer);
        if (localURL) URL.revokeObjectURL(localURL);
        t.controller = null;
      }
    }
    function update(x, z, alt, night) {
      const now = performance.now();
      if (night) {
        if (zoom) {
          for (const t of outgoing.splice(0)) release(t);
          for (const t of visible.values()) release(t);
          visible.clear();
          zoom = 0;
          if (credit) credit.hidden = true;
        }
        return;
      }
      const level = alt < (zoom === 16 ? 180 : 155) ? 16 : 15;
      const n = 2 ** level;
      const radius = (mobile ? 451 : 630) * (65536 / n);
      const moved = zoom !== level || Math.hypot(lastX - x, lastZ - z) > 26;
      if (moved) {
        const nearby = Math.hypot(lastX - x, lastZ - z) < radius;
        if (!nearby || zoom !== level) {
          for (const t of outgoing.splice(0)) release(t);
          if (nearby && zoom !== level) {
            for (const [key, t] of visible) {
              if (!t.plane || Math.abs(t.x - x) > t.w || Math.abs(t.z - z) > t.h) continue;
              visible.delete(key);
              t.plane.renderOrder = -2;
              t.opacity = t.plane.material.opacity;
              outgoing.push(t);
            }
            fadeAt = now + 6000;
          }
        }
        lastX = x;
        lastZ = z;
        zoom = level;
        const a = (n * (lon(x) + 180)) / 360,
          b = (n * (1 - Math.asinh(Math.tan((lat(z) * PI) / 180)) / PI)) / 2;
        const keep = new Set();
        for (let i = Math.floor(a) - 2; i <= Math.floor(a) + 2; i++)
          for (let j = Math.floor(b) - 2; j <= Math.floor(b) + 2; j++) {
            const left = worldX(i, n),
              right = worldX(i + 1, n),
              north = worldZ(j, n),
              south = worldZ(j + 1, n);
            if (
              Math.hypot(Math.max(0, left - x, x - right), Math.max(0, north - z, z - south)) >= radius
            )
              continue;
            const key = level + "/" + j + "/" + i;
            keep.add(key);
            if (!visible.has(key))
              visible.set(key, {
                key,
                x: (left + right) / 2,
                z: (north + south) / 2,
                w: right - left,
                h: south - north,
              });
          }
        for (const [key, t] of visible)
          if (!keep.has(key)) {
            visible.delete(key);
            release(t);
          }
      }
      let show = false,
        uploaded = false;
      const pending = [];
      for (const t of visible.values()) {
        let added = false;
        if (!uploaded && t.image) {
          mount(t, t.image);
          t.image = null;
          added = uploaded = true;
        }
        if (t.plane) {
          show = true;
          t.plane.material.opacity = Flight.clamp((now - t.loaded) / 360, 0, 1);
          if (outgoing.length && Math.abs(t.x - x) <= t.w / 2 && Math.abs(t.z - z) <= t.h / 2)
            fadeAt = Math.min(fadeAt, t.loaded + 120);
          if (moved || added) {
            const { position, color } = t.plane.geometry.attributes;
            for (let u = 0; u < position.count; u++) {
              const d =
                Math.hypot(t.x + position.getX(u) - lastX, t.z + position.getZ(u) - lastZ) / radius;
              color.setW(u, 0.78 * Flight.clamp((1 - d) * 2.5, 0, 1));
            }
            color.needsUpdate = true;
          }
        } else if (!t.controller && !t.image && (!t.retryAt || now >= t.retryAt)) pending.push(t);
      }
      if (outgoing.length) {
        const mix = Flight.clamp((now - fadeAt) / 360, 0, 1);
        if (mix >= 1) for (const t of outgoing.splice(0)) release(t);
        else {
          show = true;
          for (const t of outgoing) t.plane.material.opacity = t.opacity * (1 - mix);
        }
      }
      if (credit && credit.hidden === show) credit.hidden = !show;
      if (navigator.onLine === false || now < retryAt || active >= parallel || !pending.length) return;
      const distance = (t) => (t.x - x) ** 2 + (t.z - z) ** 2;
      pending.sort((a, b) => distance(a) - distance(b));
      for (const t of pending) {
        if (active >= parallel) break;
        load(t);
      }
    }
    return update;
  }

  function init3D(host, data, stream, region) {
    const renderer = new T.WebGLRenderer({
      antialias: !low(),
      alpha: false,
      powerPreference: "high-performance",
    });
    renderer.toneMapping = T.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 0.94;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = T.PCFSoftShadowMap;
    const mobile = low();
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
    scene.fog = new T.FogExp2(0xb6cad6, 0.00075);
    const sun = new T.DirectionalLight(0xfff1dc, 2.4);
    sun.castShadow = true;
    const shadowSize = mobile ? 1024 : 2048;
    sun.shadow.mapSize.set(shadowSize, shadowSize);
    const extent = mobile ? 340 : 490;
    Object.assign(sun.shadow.camera, {
      left: -extent,
      right: extent,
      top: extent,
      bottom: -extent,
      near: 20,
      far: 2600,
    });
    sun.shadow.camera.updateProjectionMatrix();
    sun.shadow.bias = -0.00016;
    sun.shadow.normalBias = 0.52;
    sun.shadow.autoUpdate = false;
    let dirtyShadow = true,
      lastShadow = -Infinity;
    scene.add(sun.target);

    function followSun(x, z, now) {
      const q = mobile ? 40 : 24;
      const a = Math.round(x / q) * q,
        b = Math.round(z / q) * q;
      if (!dirtyShadow && a === sun.target.position.x && b === sun.target.position.z) return;
      if (
        now - lastShadow < (mobile ? 175 : 96) &&
        Math.hypot(x - sun.target.position.x, z - sun.target.position.z) < extent * 0.5
      )
        return;
      sun.position.set(a + 704, 1088, b - 538);
      sun.target.position.set(a, 0, b);
      sun.shadow.needsUpdate = true;
      lastShadow = now;
      dirtyShadow = false;
    }

    const imagery = worldImagery(scene, renderer, region.center, mobile, stream);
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
    const roofMap = texture(roofSurface());
    windows.anisotropy = roofMap.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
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
    const groundMaterial = new T.MeshStandardMaterial({ roughness: 0.94, metalness: 0 });
    function lightGround(ground, night) {
      ground.emissive.setHex(night ? 0xfff5e9 : 0);
      ground.emissiveIntensity = night ? 0.88 : 0;
    }

    // Yuklangan realistik 3D binolar exclusionRadius ro'yxati
    const activeExclusions = [];
    function isExcludedBuilding(p) {
      if (!activeExclusions.length) return false;
      const bx = p[2],
        bz = p[3];
      for (const [ex, ez, er] of activeExclusions) {
        if ((bx - ex) ** 2 + (bz - ez) ** 2 < er * er) return true;
      }
      return false;
    }

    const tiles = new Set(),
      streets = new Map();
    function attach(data) {
      Surface.prepare(data);
      const land = terrain(data, low() ? 896 : 1408, true),
        [x, z, r, b] = data.bounds;
      const tex = texture(land.map);
      tex.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
      const mat = groundMaterial.clone();
      mat.map = mat.emissiveMap = tex;
      lightGround(mat, data.lighting);
      data.ground = mesh(scene, new T.PlaneGeometry(r - x, b - z), mat, (x + r) / 2, 0, (z + b) / 2);
      data.ground.rotation.x = -PI / 2;
      data.ground.receiveShadow = true;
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
      dirtyShadow = true;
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

    const bodyShape = sedanGeometry([
      [-2.33, 0.79, 0.23, 0.77],
      [-1.9, 0.93, 0.18, 0.89],
      [1.12, 0.94, 0.18, 0.85],
      [2.05, 0.91, 0.2, 0.74],
      [2.29, 0.76, 0.24, 0.59],
    ]);
    const cabinShape = sedanGeometry([
      [-1.63, 0.83, 0.78, 0.87],
      [-0.91, 0.77, 0.83, 1.39],
      [0.32, 0.76, 0.81, 1.41],
      [1.25, 0.82, 0.78, 0.83],
    ]);
    const traffic = new T.InstancedMesh(
      bodyShape,
      new T.MeshStandardMaterial({ roughness: 0.43, metalness: 0.3 }),
      650,
    );
    const cabins = new T.InstancedMesh(
      cabinShape,
      new T.MeshStandardMaterial({ color: 0x34434e, roughness: 0.2, metalness: 0.38 }),
      650,
    );
    const paintColor = new T.Color();
    traffic.frustumCulled = cabins.frustumCulled = false;
    for (let i = 0; i < 650; i++)
      traffic.setColorAt(
        i,
        paintColor.setHex([0xbfc3c4, 0x171a1f, 0x5d6165, 0x223447, 0x6b2a28, 0x9ea1a5][i % 6]),
      );
    const signals = new T.InstancedMesh(
      new T.BoxGeometry(1.56, 0.32, 0.29),
      plain(0xffffff, { toneMapped: false }),
      1300,
    );
    signals.frustumCulled = false;
    for (let i = 0; i < 1300; i++)
      signals.setColorAt(i, paintColor.setHex(i % 2 ? 0xff441c : 0xfff1b5));
    scene.add(traffic, cabins, signals);

    function trafficTick(x, z, t) {
      let n = 0;
      trafficLoop: for (const paths of streets.values())
        for (const [ax, az, dx, dz, d, f, k] of paths) {
          if (Math.abs(ax - x) > 620 || Math.abs(az - z) > 620) continue;
          const p = ((t * 10) / d + f) % 1,
            u = k === 1 ? p : 1 - p;
          transform.position.set(ax + u * dx - (2.6 * k * dz) / d, 0, az + u * dz + (2.6 * k * dx) / d);
          transform.rotation.set(0, Math.atan2(k * dx, k * dz), 0);
          transform.scale.set(1, 1, 1);
          transform.updateMatrix();
          cabins.setMatrixAt(n, transform.matrix);
          traffic.setMatrixAt(n++, transform.matrix);
          if (signals.visible) {
            for (const side of [-1, 1]) {
              transform.position.x += (side * 2.22 * k * dx) / d;
              transform.position.z += (side * 2.22 * k * dz) / d;
              transform.position.y = 0.62;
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
      cabins.count = traffic.count = n;
      cabins.instanceMatrix.needsUpdate = true;
      traffic.instanceMatrix.needsUpdate = true;
    }

    const treeGeo = crownGeometry(),
      trunkGeo = new T.CylinderGeometry(0.036, 0.075, 1.12, 6, 1, true);
    trunkGeo.translate(0, 0.56, 0);
    const bark = canvas(64, 128),
      wood = bark.getContext("2d"),
      barkRand = rng(42);
    wood.fillStyle = "#594737";
    wood.fillRect(0, 0, 64, 128);
    for (let i = 0; i < 180; i++) {
      wood.fillStyle = barkRand() < 0.6 ? "#382b204f" : "#ba977245";
      wood.fillRect(barkRand() * 64, barkRand() * 128, 1 + barkRand() * 2, barkRand() * 65);
    }
    const trunkMat = lit(0xffffff, { map: texture(bark) });
    const leaves = texture(foliage());
    const treeMat = new T.MeshLambertMaterial({
      map: leaves,
      emissiveMap: leaves,
      emissive: 0x344423,
      alphaTest: 0.42,
      side: T.DoubleSide,
      shadowSide: T.DoubleSide,
    });
    const treePalette = [0x465b36, 0x364a2e, 0x55683d, 0x637345];
    const transform = new T.Object3D();

    function form(tile) {
      if (tile.group) {
        scene.remove(tile.group);
        for (const obj of tile.group.children) {
          if (obj.isInstancedMesh) obj.dispose();
          else obj.geometry.dispose();
        }
        tile.group = null;
        tile.trunks = null;
      }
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
        if (isExcludedBuilding(p)) continue;
        const h = isNest(p) ? 19 : p[0],
          n = p.length / 2 - 1;
        if (h === 375) continue;
        const base = roof.length / 3;
        const vertices = [];
        const colorIndex = Math.abs(17 * p[2] + 31 * p[3]) % 6;
        const top = tint.setHex(h >= 45 ? 0xcfe0e3 : roofColors[colorIndex]);
        const angle = Math.atan2(p[5] - p[3], p[4] - p[2]),
          span = 45 + colorIndex * 5;
        const ax = cos(angle) / span,
          az = sin(angle) / span;
        const roofUV = (x, z) => ruv.push(x * ax + z * az, z * ax - x * az);
        for (let j = 2; j < p.length; j += 2) {
          vertices.push(new T.Vector2(p[j], p[j + 1]));
          roof.push(p[j], h, p[j + 1]);
          roofUV(p[j], p[j + 1]);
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
              roofUV(q.x, q.y);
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
            const light = shade * (k < 2 ? 0.44 : 1.02);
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
        const batchMesh = mesh(group, geo, mat);
        batchMesh.castShadow = batchMesh.receiveShadow = true;
      }
      batch(pos, idx, color, walls, uv);
      batch(roof, tri, rc, roofs, ruv);
      if (tile.trees.length) {
        const trees = new T.InstancedMesh(treeGeo, treeMat, tile.trees.length);
        const trunks = new T.InstancedMesh(trunkGeo, trunkMat, tile.trees.length);
        const variation = rng(tile.x * 273 + tile.z);
        tile.trees.forEach(([x, z, r], i) => {
          transform.position.set(x, 0, z);
          transform.rotation.set(0, variation() * TAU, 0);
          transform.scale.set(r, r * (0.86 + variation() * 0.49), r * (0.75 + variation() * 0.4));
          transform.updateMatrix();
          trunks.setMatrixAt(i, transform.matrix);
          trees.setMatrixAt(i, transform.matrix);
          trees.setColorAt(i, tint.setHex(treePalette[Math.floor(variation() * treePalette.length)]));
        });
        trunks.castShadow = trees.castShadow = true;
        trees.receiveShadow = true;
        tile.trunks = trunks;
        group.add(trees, trunks);
      }
      dirtyShadow = true;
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

    const fallbackLandmarks = { tower, stadium, palace, museum, hotel, nest, bazaar, milliy };
    const replacedFallbacks = new Set();

    for (const landmark of Object.values(fallbackLandmarks)) {
      landmark.traverse((obj) => {
        if (obj.isMesh && !obj.material.transparent) {
          obj.castShadow = obj.receiveShadow = true;
        }
      });
    }

    // GLTFLoader + DRACOLoader (assets/buildings/*.glb va assets/model.glb uchun)
    const gltfLoader = createGLTFLoader(T);
    const landmarkStates = new Map();
    const loadedLandmarkMats = [];

    function updateLandmarks(x, z) {
      if (!gltfLoader) return;
      const loadRadius = mobile ? 1850 : 2400;
      for (const item of LANDMARK_MODELS) {
        const d = Math.hypot(item.x - x, item.z - z);
        const st = landmarkStates.get(item.id);
        if (st && st.obj) {
          st.obj.visible = d < loadRadius + 300;
          continue;
        }
        if (st || d > loadRadius) continue;
        landmarkStates.set(item.id, { loading: true });
        gltfLoader.load(
          "/game/assets/" + item.file,
          (gltf) => {
            const obj = gltf.scene;
            obj.position.set(item.x, 0, item.z);
            obj.rotation.y = item.rotationY || 0;
            obj.scale.setScalar(item.scale || 1);
            const isNightModel = /night|light/i.test(item.file);
            obj.traverse((child) => {
              if (!child.isMesh) return;
              child.castShadow = !mobile;
              child.receiveShadow = true;
              const mats = Array.isArray(child.material) ? child.material : [child.material];
              for (const m of mats) {
                if (m && isNightModel && m.emissive) {
                  loadedLandmarkMats.push(m);
                }
              }
            });
            scene.add(obj);
            landmarkStates.set(item.id, { obj, item });

            // Agar muvaffaqiyatli yuklansa, eski primitive fallbackni o'chirish
            if (item.fallback && fallbackLandmarks[item.fallback]) {
              replacedFallbacks.add(item.fallback);
              fallbackLandmarks[item.fallback].visible = false;
            }
            // Shu bino radiusidagi eski OSM qutilarni olib tashlash
            if (item.exclusionRadius) {
              activeExclusions.push([item.x, item.z, item.exclusionRadius]);
              for (const tile of tiles) {
                if (tile.group && Math.hypot(tile.x - item.x, tile.z - item.z) < 420 + item.exclusionRadius) {
                  form(tile);
                }
              }
            }
            dirtyShadow = true;
          },
          undefined,
          (err) => {
            console.warn("[GeoPoyga] Bino yuklanmadi:", item.file, err && (err.message || err));
            landmarkStates.set(item.id, { failed: true });
          },
        );
      }
    }

    const blurMap = texture(rotorBlur());
    const carbonTex = texture(carbonPattern());
    carbonTex.wrapS = carbonTex.wrapT = T.RepeatWrapping;
    carbonTex.repeat.set(4, 4);

    const plane = makeDrone(false),
      ghost = makeDrone(true);

    // assets/model.glb realistik dron modelini yuklash (2,928 uchburchak, DRACOsiz)
    if (gltfLoader) {
      gltfLoader.load(
        "/game/assets/model.glb",
        (gltf) => {
          const root = gltf.scene;
          const rotors = [];
          const statusLights = [];
          let gimbalPitch = null,
            gimbalYaw = null;

          // Modelni eski dron o'lchamiga moslash
          const box3 = new T.Box3().setFromObject(root);
          const sz = new T.Vector3();
          box3.getSize(sz);
          const maxDim = Math.max(sz.x, sz.y, sz.z) || 1;
          root.scale.setScalar(3.5 / maxDim);
          const center = new T.Vector3();
          box3.getCenter(center);
          root.position.sub(center.multiplyScalar(3.5 / maxDim));

          root.traverse((obj) => {
            const n = obj.name || "";
            if (/^ROTOR_(FL|FR|RL|RR)$/i.test(n)) {
              rotors.push({ obj, dir: /FL|RR/i.test(n) ? 1 : -1 });
              // Pervanel motion-blur diski
              const blur = mesh(
                obj,
                new T.PlaneGeometry(0.95, 0.95),
                plain(0xffffff, {
                  map: blurMap,
                  side: T.DoubleSide,
                  transparent: true,
                  opacity: 0.65,
                  depthWrite: false,
                  toneMapped: false,
                }),
              );
              blur.rotation.x = -PI / 2;
            }
            if (n === "Gimbal_Pitch") gimbalPitch = obj;
            if (n === "Gimbal_Yaw") gimbalYaw = obj;

            if (obj.isMesh) {
              obj.castShadow = true;
              obj.receiveShadow = true;
              const mat = obj.material;
              if (!mat) return;
              const mn = mat.name || "";
              if (/MAT_Body_Main|MAT_Arms/i.test(mn)) {
                mat.color.setHex(0x20262f);
                mat.map = carbonTex;
                mat.bumpMap = carbonTex;
                mat.bumpScale = 0.015;
                mat.roughness = 0.36;
                mat.metalness = 0.45;
              } else if (/MAT_Motors|MAT_Gimbal/i.test(mn)) {
                mat.roughness = 0.24;
                mat.metalness = 0.85;
              } else if (/MAT_Lens/i.test(mn)) {
                mat.color.setHex(0x0b1622);
                mat.roughness = 0.05;
                mat.metalness = 0.9;
              } else if (/MAT_Accent/i.test(mn)) {
                mat.color.setHex(0xc94a1c);
                mat.roughness = 0.32;
                mat.metalness = 0.5;
              } else if (/MAT_StatusLight|FrontLight_Diffuser/i.test(mn) || /Light_Diffuser|StatusLight/i.test(n)) {
                if (mat.emissive) {
                  statusLights.push(mat);
                }
              } else if (/MAT_Rotors/i.test(mn)) {
                mat.transparent = true;
                mat.opacity = 0.45;
              }
            }
          });

          // Eski primitive korpusni almashtirish
          while (plane.body.children.length) plane.body.remove(plane.body.children[0]);
          plane.body.add(root);
          plane.glb = { rotors, gimbalPitch, gimbalYaw, statusLights };
        },
        undefined,
        () => {
          // model.glb yuklanmasa, eski makeDrone() qoladi
        },
      );
    }

    function makeDrone(isGhost) {
      const ship = group(scene),
        body = group(ship),
        rotors = [];
      const dark = new T.MeshStandardMaterial({ color: 0x1a1f26, roughness: 0.78, metalness: 0.19 }),
        titanium = new T.MeshStandardMaterial({
          color: isGhost ? 0x33daff : 0xb8c2cc,
          roughness: 0.45,
          metalness: 0.52,
        }),
        orange = new T.MeshStandardMaterial({
          color: isGhost ? 0x19dafa : 0xc94a1c,
          roughness: 0.28,
          metalness: 0.6,
        });
      const light = plain(isGhost ? 0x18edff : 0xaad4d2, { fog: false });
      const glass = lit(0x16334d);
      const hull = mesh(body, new T.SphereGeometry(1, 20, 12), material(titanium), 0, 0.02, -0.05);
      hull.scale.set(0.72, 0.39, 1.25);
      box(body, dark, 0, -0.2, 0, 1.13, 0.38, 1.64);
      const shell = mesh(body, new T.SphereGeometry(1, 24, 12), material(dark), 0, 0.19, -0.14);
      shell.scale.set(0.59, 0.34, 1.16);
      box(body, dark, 0, 0.5, -0.23, 0.34, 0.064, 0.71);
      for (const k of [-1, 1]) {
        box(body, orange, k * 0.585, 0.155, -0.28, 0.035, 0.066, 0.64);
        box(body, titanium, k * 0.42, -0.22, -1.01, 0.065, 0.42, 0.33);
        for (let j = 0; j < 6; j++)
          box(body, dark, k * 0.68, 0.03, 0.13 + j * 0.064, 0.05, 0.145, 0.029);
      }
      box(body, light, 0, 0.54, 0.01, 0.2, 0.025, 0.085);
      for (let j = 0; j < 4; j++) box(body, dark, 0, 0.428, 0.42 + j * 0.082, 0.51, 0.03, 0.036);
      box(body, dark, 0, -0.016, 0.98, 0.85, 0.29, 0.28);
      box(body, light, 0, -0.02, 1.13, 0.54, 0.038, 0.05);
      box(body, glass, 0, -0.24, -1.06, 0.78, 0.53, 0.51);
      cylinder(body, dark, 0, -0.26, -1.36, 0.25, 0.25, 0.22).rotation.x = PI / 2;
      cylinder(body, 0x1c4155, 0, -0.26, -1.49, 0.174, 0.174, 0.055).rotation.x = PI / 2;
      for (const a of [-1, 1])
        for (const b of [-1, 1]) {
          const x = a * 1.58,
            z = b * 1.23;
          beam(body, dark, [0.28 * a, -0.16, 0.3 * b], [x, 0.03, z], 0.29);
          beam(body, titanium, [0.37 * a, 0.015, 0.26 * b], [x, 0.15, z], 0.19);
          cylinder(body, dark, x, 0.02, z, 0.3, 0.21, 0.54);
          cylinder(body, orange, x, 0.21, z, 0.307, 0.307, 0.049);
          cylinder(body, light, x, -0.12, z, 0.26, 0.24, 0.09);
          cylinder(body, dark, x, 0.32, z, 0.21, 0.26, 0.14);
          const rotor = group(body, x, 0.44, z);
          cylinder(rotor, titanium, 0, 0, 0, 0.115, 0.135, 0.16);
          box(
            rotor,
            plain(0x171d23, { transparent: true, opacity: 0.35, depthWrite: false }),
            0,
            0,
            0,
            2.08,
            0.023,
            0.095,
          );
          mesh(
            rotor,
            new T.PlaneGeometry(2.12, 2.12),
            plain(0xffffff, {
              map: blurMap,
              side: T.DoubleSide,
              transparent: true,
              depthWrite: false,
              toneMapped: false,
            }),
          ).rotation.x = -PI / 2;
          rotors.push(rotor);
        }
      const trails = [];
      for (const k of [-1, 1]) {
        const plume = mesh(
          body,
          new T.ConeGeometry(0.14, 3, 9),
          plain(0xb7d4da, {
            transparent: true,
            opacity: 0.22,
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
      for (const [key, part] of Object.entries(fallbackLandmarks)) {
        part.visible = !replacedFallbacks.has(key) && Math.hypot(part.position.x - x, part.position.z - z) < 2110;
      }
      updateLandmarks(x, z);
      const build = [];
      for (const tile of tiles) {
        const inside = Math.hypot(tile.x - x, tile.z - z) < (low() ? 1540 : 1990);
        if (inside && !tile.group) build.push(tile);
        if (tile.group) tile.group.visible = inside;
        if (tile.trunks)
          tile.trunks.visible = inside && Math.hypot(tile.x - x, tile.z - z) < (mobile ? 660 : 930);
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
      if (d.glb) {
        for (const r of d.glb.rotors) r.obj.rotation.y = t * r.dir * 45;
        if (d.glb.gimbalPitch) d.glb.gimbalPitch.rotation.x = 0.09 - sin(t * 2) * 0.02;
        if (d.glb.gimbalYaw) d.glb.gimbalYaw.rotation.y = roll * 0.25;
      } else {
        d.rotors.forEach((r, i) => (r.rotation.y = t * (i % 2 ? 1 : -1) * 43));
      }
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
      treeMat.emissiveIntensity = night ? 0.055 : 0.85;
      renderer.toneMappingExposure = night ? 1.03 : 0.94;
      dirtyShadow = true;
      scene.environmentIntensity = night ? 0.032 : 0.65;
      scene.fog.color.setHex(night ? 0x091322 : 0xb6cad6);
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
      for (const m of loadedLandmarkMats) m.emissiveIntensity = night ? 1.15 : 0.15;
      if (plane.glb) {
        for (const m of plane.glb.statusLights) {
          m.emissive.setHex(night ? 0xff4422 : 0xaad4d2);
          m.emissiveIntensity = night ? 2.2 : 0.5;
        }
      }
      for (const obj of [plane.body, ghost.body])
        obj.traverse((o) => {
          if (o.material?.emissive && o.material.color)
            o.material.emissive.copy(o.material.color).multiplyScalar(night ? 0.35 : 0);
        });
    }
    function towers(night) {
      walls.emissive.setHex(night ? 0xffe5c8 : 0);
      walls.emissiveIntensity = night ? 0.91 : 0;
      curtain.emissive.setHex(night ? 0xffe8d2 : 0);
      curtain.emissiveIntensity = night ? 1.06 : 0;
      towerIvory.emissive.setHex(night ? 0x276ba0 : 0);
      stadiumMetal.emissive.setHex(night ? 0x325080 : 0);
      dome.material.emissive.setHex(night ? 0x0f8292 : 0);
      topDome.material.emissive.setHex(night ? 0x035866 : 0);
    }
    function refreshSurface(x, z) {
      if (horizon.paint()) backing.material.map.needsUpdate = true;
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
        lightGround(best.ground.material, best.lighting);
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
      imagery(camera.position.x, camera.position.z, camera.position.y, Surface.isNight());
      followSun(camera.position.x, camera.position.z, now);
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
          g.fillStyle = "#b8c2cc";
          g.fillRect(-21, -2, 42, 4);
          g.fillStyle = "#c94a1c";
          g.beginPath();
          g.arc(0, 0, 6, 0, TAU);
          g.fill();
          g.restore();
        }
      g.fillStyle = "#081a2a";
      g.beginPath();
      g.ellipse(0, 2, 18, 37, 0, 0, TAU);
      g.fill();
      g.fillStyle = "#1a1f26";
      g.beginPath();
      g.ellipse(0, 0, 15, 31, 0, 0, TAU);
      g.fill();
      g.fillStyle = "#c94a1c";
      g.fillRect(-10, -24, 20, 14);
      g.fillStyle = "#b8c2cc";
      g.fillRect(-10, 20, 20, 4);
      g.restore();
    }
    return { render, resize, view, lite: true };
  }

  async function create(host, data, region) {
    const stream = Atlas.stream(region),
      minimap = Atlas.overview(region, data);
    await Promise.race([stream.prime(428, -3000), new Promise((done) => setTimeout(done, 12000))]);
    const extras = { minimap, bounds: region.bounds, safeAltitude: stream.safeAltitude, region };
    if (typeof T !== "undefined" && typeof WebGL2RenderingContext !== "undefined") {
      try {
        return { ...init3D(host, data, stream, region), ...extras };
      } catch (e) {
        console.warn("WebGL2", e.message);
      }
    }
    return { ...initLite(host, data, stream), ...extras };
  }
  return { create };
})();
