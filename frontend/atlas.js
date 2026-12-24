/* Local OpenStreetMap sectors. Keep nearby geometry only, including on long flights. */
const Atlas = (() => {
  const $ = (id) => document.getElementById(id);
  function overview(region, data) {
    const [x, z, r, b] = region.bounds;
    const map = document.createElement("canvas");
    map.width = 2048;
    map.height = Math.round((2048 * (b - z)) / (r - x));
    const g = map.getContext("2d", { willReadFrequently: true });
    g.scale(map.width / (r - x), map.height / (b - z));
    g.translate(-x, -z);

    const outline = new Path2D();
    for (const ring of region.rings) {
      outline.moveTo(...ring[0]);
      for (const p of ring) outline.lineTo(...p);
      outline.closePath();
    }
    g.fillStyle = "#173a4c";
    g.fill(outline);
    g.save();
    for (const [items, col] of [
      [data.parks, "#285d4d"],
      [data.water, "#237c9a"],
    ]) {
      g.fillStyle = col;
      for (const p of items) {
        g.beginPath();
        for (let i = 0; i < p.length; i += 2) g.lineTo(p[i], p[i + 1]);
        g.fill();
      }
    }
    for (const [items, col] of [
      [data.roads, "#618398"],
      [data.streams, "#30b4de"],
    ]) {
      g.strokeStyle = col;
      g.lineJoin = "round";
      for (const p of items) {
        g.beginPath();
        g.lineWidth = Math.max(p[0], 16);
        for (let i = 1; i < p.length; i += 2) g.lineTo(p[i], p[i + 1]);
        g.stroke();
      }
    }
    g.globalCompositeOperation = "destination-in";
    g.fillStyle = "#fff";
    g.fill(outline);
    g.globalCompositeOperation = "destination-over";
    g.fillStyle = "#07192d";
    g.fillRect(x, z, r - x, b - z);
    g.restore();
    g.strokeStyle = "#c4fa68";
    g.lineWidth = 85;
    g.stroke(outline);
    return map;
  }
  function stream(region) {
    const size = region.size,
      ready = new Map(),
      pending = new Map(),
      retry = new Map();
    let wanted = [],
      active = 0,
      lastX = Infinity,
      lastZ = Infinity;
    function distance(x, z, i, j) {
      return Math.hypot(
        Math.max(0, Math.abs(x - (i + 0.5) * size) - size / 2),
        Math.max(0, Math.abs(z - (j + 0.5) * size) - size / 2),
      );
    }
    function neighbourhood(x, z) {
      const i = Math.floor(x / size),
        j = Math.floor(z / size),
        list = [];
      for (let u = i - 1; u <= i + 1; u++)
        for (let v = j - 1; v <= j + 1; v++) {
          const key = u + "_" + v,
            d = distance(x, z, u, v);
          if (region.index[key] && d < 2020) list.push({ key, i: u, j: v, d });
        }
      return list.sort((a, b) => a.d - b.d);
    }
    async function load({ key, i, j }) {
      if (ready.has(key)) return ready.get(key);
      if (pending.has(key)) return pending.get(key);
      const ctrl = new AbortController(),
        timer = setTimeout(() => ctrl.abort(), 12000);
      active++;
      const job = fetch("/game/tiles/" + key + "?v=2", { signal: ctrl.signal })
        .then((r) => {
          if (!r.ok) throw Error("Hudud yuklanmadi");
          return r.json();
        })
        .then((data) => {
          data.bounds = [i * size, j * size, (i + 1) * size, (j + 1) * size];
          data.key = key;
          data.high = [];
          for (const p of data.buildings) {
            if (p[0] <= 74) continue;
            if (p[0] === 195 && Math.abs(p[2] + 2321) < 102 && Math.abs(p[3] + 41) < 44) {
              data.high.push([217, -2348, -2294, -66, -16]);
              continue;
            }
            let ax = Infinity,
              az = Infinity,
              bx = -Infinity,
              bz = -Infinity;
            for (let k = 2; k < p.length; k += 2) {
              ax = Math.min(p[k], ax);
              bx = Math.max(p[k], bx);
              az = Math.min(p[k + 1], az);
              bz = Math.max(p[k + 1], bz);
            }
            data.high.push([p[0], ax, bx, az, bz]);
          }
          if (wanted.some((t) => t.key === key)) ready.set(key, data);
          retry.delete(key);
          return data;
        })
        .catch(() => {
          retry.set(key, performance.now() + 3500);
        })
        .finally(() => {
          pending.delete(key);
          active--;
          clearTimeout(timer);
        });
      pending.set(key, job);
      return job;
    }
    function update(x, z, attach, release) {
      if (Math.hypot(lastX - x, lastZ - z) > 55) {
        lastX = x;
        lastZ = z;
        wanted = neighbourhood(x, z);
        for (const [key, data] of ready) {
          const [a, b] = data.bounds;
          if (distance(x, z, a / size, b / size) > 2220) {
            if (data.loaded) release(data);
            ready.delete(key);
          }
        }
      }
      let budget = 1,
        missing = false;
      for (const t of wanted) {
        const data = ready.get(t.key);
        if (data) {
          if (!data.loaded && budget > 0) {
            attach(data);
            data.loaded = true;
            budget--;
          }
        } else {
          if (t.d === 0) missing = true;
          if (active < 3 && !pending.has(t.key) && !(retry.get(t.key) > performance.now())) load(t);
        }
      }
      $("sectorStatus").hidden = !missing;
    }
    async function prime(x, z) {
      wanted = neighbourhood(x, z);
      await load(wanted[0]);
      if (!ready.has(wanted[0].key)) throw Error("Shahar ma’lumotlari yuklanmadi");
    }
    function safeAltitude(s, alt) {
      for (const data of ready.values())
        for (const [h, x0, x1, z0, z1] of data.high) {
          const d = Math.hypot(Math.max(0, x0 - s.x, s.x - x1), Math.max(0, z0 - s.z, s.z - z1));
          if (d < 205 && alt < h + 15)
            alt = Math.max(alt, h + 15 - Math.max(0, d - 50) * (h < 250 ? 1.05 : 2.05));
        }
      return alt;
    }
    return { update, prime, safeAltitude, ready };
  }

  const sights = [
    ["Xiyobon", 5, 420],
    ["Teleminora", 428, -2750],
    ["Chorsu", -3729, -1110],
    ["Nest One", -2321, 500],
    ["Milliy stadion", -5610, 4180],
    ["Yangi O‘zbekiston", 13000, -1550],
    ["Sergeli", -2010, 9470],
    ["Yunusobod", 1040, -6860],
    ["Chilonzor", -8100, 3920],
    ["Yangi Toshkent", 15300, 6730],
    ["Sharq", 14655, -11000],
    ["City bog‘i", -2540, -110],
  ];
  // Open the original tours only on a user's click. No embedded remote images or scripts.
  const tours = new Map([
    ["Xiyobon", "amir-temur-square"],
    ["Teleminora", "tv-tower"],
    ["Chorsu", "chorsu-bazaar"],
    ["Nest One", "nestoneG7w"],
    ["Milliy stadion", "milliy-stadium"],
    ["City bog‘i", "tashkent-city3Iz"],
  ]);
  function picker(city, state, done, cancel) {
    const panel = $("picker"),
      canvas = $("fullMap"),
      g = canvas.getContext("2d");
    const [x, z, r, b] = city.bounds;
    let point = [state.x, state.z],
      label = "";
    const px = (u) => ((u - x) * canvas.width) / (r - x),
      py = (v) => ((v - z) * canvas.height) / (b - z);
    canvas.width = 1100;
    canvas.height = Math.round((1100 * (b - z)) / (r - x));
    panel.hidden = false;
    panel.querySelector(".mapPanel").scrollTop = 0;
    function draw() {
      const link = $("panorama"),
        slug = tours.get(label);
      link.hidden = !slug;
      if (slug) link.href = "https://uzbekistan360.uz/uzb/location/" + slug;
      else link.removeAttribute("href");
      for (const button of $("sights").children)
        button.setAttribute("aria-pressed", String(button.textContent === label));
      $("flyHere").disabled = false;
      g.drawImage(city.minimap, 0, 0, canvas.width, canvas.height);
      g.lineJoin = "round";
      g.textAlign = "center";
      g.font = "bold 31px Arial";
      const labels = [
        [1, 0, -22],
        [2, -72, -26],
        [4, 0, 48],
        [5, 0, -26],
        [6, 0, 50],
        [9, 0, 49],
        [10, -6, 54],
      ];
      for (const [i, dx, dy] of labels) {
        const [name, a, c] = sights[i];
        g.fillStyle = "white";
        g.beginPath();
        g.arc(px(a), py(c), 7, 0, Math.PI * 2);
        g.fill();
        g.lineWidth = 7;
        g.strokeStyle = "#071a2a";
        g.strokeText(name, px(a) + dx, py(c) + dy);
        g.fillText(name, px(a) + dx, py(c) + dy);
      }
      const [u, v] = point;
      g.beginPath();
      g.arc(px(u), py(v), 27, 0, Math.PI * 2);
      g.strokeStyle = "#dbff42";
      g.fillStyle = "#d9ff4250";
      g.lineWidth = 5;
      g.fill();
      g.stroke();
      g.beginPath();
      g.arc(px(u), py(v), 10, 0, Math.PI * 2);
      g.fillStyle = "#e3ff41";
      g.fill();
      $("picked").textContent =
        label || (41.3117 - v / 111100).toFixed(4) + "° N　" + (69.2797 + u / 83616).toFixed(4) + "° E";
    }
    function choose(u, v, name) {
      if (!Flight.inside(u, v)) {
        $("picked").textContent = "Yashil chegara ichidan joy tanlang";
        $("flyHere").disabled = true;
        $("panorama").hidden = true;
        return;
      }
      point = [u, v];
      label = name;
      draw();
    }
    canvas.onclick = (e) => {
      const rect = canvas.getBoundingClientRect();
      choose(
        x + ((e.clientX - rect.left) / rect.width) * (r - x),
        z + ((e.clientY - rect.top) / rect.height) * (b - z),
        "",
      );
    };
    $("sights").replaceChildren();
    for (const [name, x, z] of sights) {
      const b = document.createElement("button");
      b.textContent = name;
      b.onclick = () => choose(x, z, name);
      $("sights").append(b);
    }
    $("flyHere").onclick = () => {
      panel.hidden = true;
      done(...point);
    };
    $("leaveMap").onclick = () => {
      panel.hidden = true;
      cancel();
    };
    draw();
  }
  return { stream, overview, picker };
})();
