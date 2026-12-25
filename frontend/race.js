"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const url = new URLSearchParams(location.search);
  const bot = url.get("bot"),
    challenge = url.get("duel");
  const tg = () => window.Telegram?.WebApp;
  const { HZ, initial, step, offset, clamp } = Flight;
  let city,
    courses,
    c,
    course = 0,
    state,
    mode = "loading",
    free = false,
    alt = 96,
    log = "",
    roll = 0,
    rival,
    opponent,
    share;
  let stamp = 0,
    elapsed = 0,
    acc = 0,
    notice = 0,
    session = 0,
    hold = 0,
    frame = 0,
    surge = 0;
  const isMobile = () => matchMedia("(pointer:coarse)").matches;
  const pressed = new Set(),
    pointers = new Map();
  const look = { yaw: 0, pitch: 0, zoom: 1, fpv: false };
  let drag = null,
    takeoff = null;
  const resetLook = () => {
    look.yaw = look.pitch = 0;
    look.zoom = 1;
    drag = null;
    city?.view.classList.remove("looking");
  };
  const active = () => mode === "play" || mode === "countdown";
  function positionCamera(dx, dy) {
    look.yaw = (look.yaw + dx) % (2 * Math.PI);
    look.pitch = clamp(look.pitch + dy, look.fpv ? -1.76 : -0.58, look.fpv ? 1.31 : 1.08);
  }
  function toggleView() {
    if (!active() || city.lite) return;
    look.fpv = !look.fpv;
    look.zoom = 1;
    positionCamera(0, 0);
    $("camMode").setAttribute("aria-pressed", String(look.fpv));
    note(look.fpv ? "Dron kamerasi" : "Tashqi kamera", 0.8);
  }
  function lighting(night) {
    Surface.choose(night);
    for (const btn of document.querySelectorAll("[data-lighting]")) {
      const label = night ? "Kunduz" : "Tun";
      btn.querySelector("use").setAttribute("href", night ? "#sun" : "#moon");
      btn.setAttribute("aria-label", label + " rejimiga o‘tish");
      const span = btn.querySelector("span");
      if (span) span.textContent = label;
    }
    $("titleSub").textContent = night ? "TUNGI TOSHKENT" : "KUNDUZGI TOSHKENT";
    document.body.classList.toggle("night", night);
  }
  function toggleLight() {
    const next = !Surface.isNight();
    lighting(next);
    try {
      localStorage.setItem("gp-light", next ? "night" : "day");
    } catch {}
    if (active()) note(next ? "Tungi Toshkent" : "Kunduzgi Toshkent", 0.8);
  }
  let firstNight = true;
  try {
    firstNight = localStorage.getItem("gp-light") !== "day";
  } catch {}
  lighting(firstNight);
  for (const btn of document.querySelectorAll("[data-lighting]")) btn.onclick = toggleLight;
  function setupCamera() {
    $("camMode").hidden = !!city.lite;
    Panorama.setup(
      city,
      () => {
        $("picker").hidden = true;
        change("film");
      },
      () => {
        change("map");
        $("picker").hidden = false;
      },
    );
    const view = city.view;
    view.onpointerdown = (e) => {
      if (!active() || drag) return;
      view.setPointerCapture(e.pointerId);
      drag = { id: e.pointerId, x: e.clientX, y: e.clientY };
      view.classList.add("looking");
    };
    view.onpointermove = (e) => {
      if (!active() || drag?.id !== e.pointerId) return;
      positionCamera(
        ((e.clientX - drag.x) * Math.PI * 1.75) / Math.min(870, innerWidth),
        ((e.clientY - drag.y) * 2) / innerHeight,
      );
      drag.x = e.clientX;
      drag.y = e.clientY;
    };
    view.onpointerup =
      view.onpointercancel =
      view.onlostpointercapture =
        (e) => {
          if (e.pointerId === drag?.id) drag = null;
          if (!drag) view.classList.remove("looking");
        };
    view.oncontextmenu = (e) => e.preventDefault();
    view.onwheel = (e) => {
      if (active()) {
        e.preventDefault();
        look.zoom = clamp(look.zoom + e.deltaY * 0.001, 0.72, 1.85);
      }
    };
    view.ondblclick = resetLook;
  }
  function openMap() {
    const before = mode;
    if (mode !== "home" && !(free && active())) return;
    change("map");
    Atlas.picker(
      city,
      state,
      (x, z) => {
        start(true, [x, z]);
      },
      () => {
        if (before === "home") home();
        else {
          change("play");
          acc = 0;
        }
      },
    );
  }
  const pad = (x) => String(x).padStart(2, "0");
  const format = (ticks) => (ticks / HZ).toFixed(2) + " s";
  function haptic(type) {
    try {
      if (tg()?.isVersionAtLeast("6.1")) tg().HapticFeedback.impactOccurred(type);
    } catch {}
  }
  function record() {
    try {
      return Number(localStorage.getItem("gp1-" + course)) || 0;
    } catch {
      return 0;
    }
  }
  function remember(ticks) {
    try {
      localStorage.setItem("gp1-" + course, String(ticks));
    } catch {}
  }
  function note(text, time = 1.7) {
    $("popup").textContent = text;
    notice = elapsed + time;
  }
  function clearControls() {
    drag = null;
    city?.view.classList.remove("looking");
    pressed.clear();
    pointers.clear();
    document.querySelectorAll(".held").forEach((el) => el.classList.remove("held"));
  }
  function change(next) {
    if (next !== "play") clearControls();
    mode = next;
    $("home").hidden = mode !== "home";
    $("hud").hidden = !["play", "countdown"].includes(mode);
    $("overlay").hidden = !["paused", "results", "info", "board"].includes(mode);
    $("loading").hidden = mode !== "loading";
  }
  async function api(path, data) {
    const init = tg()?.initData;
    if (!init) throw Error("Reyting uchun Telegramda /game buyrug‘ini yuboring.");
    const ctrl = new AbortController(),
      timer = setTimeout(() => ctrl.abort(), 10000);
    try {
      const res = await fetch("/game/api/" + path, {
        method: data ? "POST" : "GET",
        signal: ctrl.signal,
        headers: { "Content-Type": "application/json", "X-Telegram-Init-Data": init },
        body: data ? JSON.stringify(data) : undefined,
      });
      if (res.status === 401) throw Error("Sessiya tugadi. Botda /game orqali qayta oching.");
      if (res.status === 404) throw Error("Raqib rekordi topilmadi.");
      if (!res.ok) throw Error("Server natijani qabul qilmadi.");
      return await res.json();
    } finally {
      clearTimeout(timer);
    }
  }
  function modal(which, kicker, title, text, buttons) {
    change(which);
    $("kicker").textContent = kicker;
    $("heading").textContent = title;
    $("bodyText").textContent = text;
    $("dialogActions").replaceChildren();
    for (const [i, [label, go]] of buttons.entries()) {
      const b = document.createElement("button");
      b.textContent = label;
      if (i === 0) b.className = "primary";
      b.onclick = go;
      $("dialogActions").append(b);
    }
    $("overlay").firstElementChild.scrollTop = 0;
  }
  function select(n) {
    course = (n + courses.length) % courses.length;
    c = courses[course];
    state = initial(c);
    rival = null;
    free = false;
    alt = c.alt;
    $("course").textContent = c.name;
    $("level").textContent = pad(course + 1) + " / " + pad(courses.length) + "　·　" + c.level;
    let total = 0,
      prev = c.start;
    for (const g of c.gates) {
      total += Math.hypot(g[0] - prev[0], g[1] - prev[1]);
      prev = g;
    }
    $("stats").textContent =
      c.gates.length + " halqa　·　" + (total / 1000).toFixed(1) + " km　·　" + c.duration + " soniya";
    $("best").textContent = record()
      ? "Shaxsiy rekord　" + format(record())
      : "Yashil halqalardan vaqt tugamasidan uchib o‘ting";
    $("duel").hidden = !opponent || opponent.course !== course;
    if (!$("duel").hidden)
      $("duel").textContent = "Raqib　" + opponent.display + " · " + format(opponent.ticks);
    $("start").lastChild.textContent = $("duel").hidden ? "Poygani boshlash" : "Duelni boshlash";
  }
  function home() {
    session++;
    select(course);
    change("home");
    $("flash").style.background = "";
  }
  function info() {
    modal(
      "info",
      "GeoPoyga 3D",
      "Qanday o‘ynaladi?",
      "Dron o‘zi oldinga uchadi. Yashil halqalarni ketma-ket nishonga oling. Qizil to‘siqqa urilsangiz 2 soniya yo‘qotasiz.\n\nTelefon  ·  Chap va o‘ng tugmalarni bosib buriling. Chaqmoq tezlashtiradi, pastga qo‘sh strelka sekinlashtiradi.\n\nKompyuter  ·  A va D yoki ← → bilan buriling. W yoki Space tezlashtiradi, S sekinlashtiradi. P o‘yinni to‘xtatadi.\n\nErkin parvozda + va − bilan balandlikni o‘zgartiring.\n\nKamera uchun tasvirni istalgan tomonga suring. Q/E bilan atrofga, R/F bilan yuqori va pastga qarang. C yoki 360° tugmasi kamerani oldinga qaytaradi. 3D rejimda V yoki FPV dron ko‘rinishini yoqadi. N tugmasi kunduz va tunni almashtiradi. M orqali erkin parvoz nuqtasini tanlang. 360° fayl tugmasi qurilmadagi 2:1 formatli panoramani o‘yin ichida ochadi.\n\n* Contains modified Copernicus Sentinel data 2025.\n\nToshkentning o‘yin modeli. Bino balandliklarining bir qismi taxminiy. Xarita navigatsiya uchun mo‘ljallanmagan.",
      [["Tushundim", home]],
    );
  }
  async function board() {
    const id = ++session;
    modal("board", c.name, "Eng tez parvozlar", "Yuklanmoqda…", [["Orqaga", home]]);
    const box = $("bodyText");
    try {
      const { items } = await api("board?course=" + course);
      if (session !== id) return;
      box.textContent = items.length ? "" : "Bu yo‘nalishda birinchi rekordni o‘rnating!";
      for (const [i, p] of items.entries()) {
        const row = document.createElement("div"),
          time = document.createElement("b");
        row.className = "entry";
        row.textContent = pad(i + 1) + "　" + p.display;
        time.textContent = format(p.ticks);
        row.append(time);
        box.append(row);
      }
    } catch (e) {
      if (session === id)
        box.textContent =
          (record() ? "Sizning rekordingiz　" + format(record()) + "\n\n" : "") + e.message;
    }
  }
  function start(roam = false, point = null) {
    session++;
    free = roam;
    takeoff = point;
    look.fpv = free && !city.lite;
    $("camMode").setAttribute("aria-pressed", String(look.fpv));
    resetLook();
    $("mapFlight").hidden = !free;
    state = initial(c);
    alt = c.alt;
    if (point) {
      [state.x, state.z] = point;
      state.yaw = 0;
      alt = 132;
    }
    roll = 0;
    log = "";
    share = null;
    acc = 0;
    rival = !free && opponent?.course === course ? initial(c) : null;
    $("height").hidden = !free;
    $("hint").textContent = isMobile()
      ? "Atrofga qarash uchun tasvirni suring"
      : "← → Burilish · Q/E yoki sichqoncha bilan atrofga qarang";
    $("hint").hidden = false;
    $("time").classList.remove("danger");
    $("flash").style.background = "";
    hold = elapsed + (free ? 0.7 : 2.35);
    change("countdown");
    hud();
    note(free ? "Erkin parvoz" : "3");
    haptic("light");
  }
  function pause() {
    if (mode !== "play" && mode !== "countdown") return;
    modal(
      "paused",
      free ? "Erkin parvoz" : c.name,
      "Tanaffus",
      free
        ? "Toshkentni yuqoridan tomosha qiling."
        : "Halqalar　" + state.gate + " / " + c.gates.length + "　　 Vaqt　" + format(left()),
      [
        [
          "Davom etish",
          () => {
            change("play");
            acc = 0;
            note("Davom etamiz", 0.55);
          },
        ],
        ["Qayta boshlash", () => start(free, takeoff)],
        ["Bosh menyu", home],
      ],
    );
  }
  function invite() {
    if (!share || !/^[a-zA-Z0-9_]{5,32}$/.test(bot || "")) return;
    const link = "https://t.me/" + bot + "?start=gp_" + share.share;
    const text =
      "GeoPoyga 3D · Toshkent. " +
      c.name +
      " — " +
      format(share.ticks) +
      ". Rekordimni yangilay olasizmi?";
    const href =
      "https://t.me/share/url?url=" + encodeURIComponent(link) + "&text=" + encodeURIComponent(text);
    if (tg()?.isVersionAtLeast("6.1")) tg().openTelegramLink(href);
    else window.open(href, "_blank", "noopener");
  }
  function end(won) {
    const time = state.elapsed + state.penalty,
      best = record(),
      better = won && (!best || time < best);
    if (better) remember(time);
    const actions = [["Yana uchish", () => start(false)]];
    if (won)
      actions.push([
        "Keyingi yo‘nalish",
        () => {
          select(course + 1);
          start(false);
        },
      ]);
    actions.push(["Bosh menyu", home]);
    const duel = rival
      ? time === opponent.ticks
        ? "Durrang"
        : time < opponent.ticks
          ? "Duelda g‘alaba!"
          : "Raqib tezroq uchdi"
      : null;
    modal(
      "results",
      c.name + " · " + state.gate + "/" + c.gates.length + " halqa",
      won ? duel || (better ? "Yangi rekord!" : "Marraga yetdingiz!") : "Vaqt tugadi",
      won ? "" : "Yashil strelkaga qarab buriling. Har bir halqa tezlatgichni to‘ldiradi.",
      actions,
    );
    haptic(won ? "medium" : "light");
    $("flash").style.background = "";
    if (!won) return;
    const score = document.createElement("strong");
    score.textContent = format(time);
    $("bodyText").append(score);
    const info = document.createElement("p");
    info.textContent =
      "Shaxsiy rekord　" +
      format(record()) +
      (state.penalty ? "\nJarima　+" + state.penalty / HZ + " s" : "") +
      (rival ? "\nRaqib　" + format(opponent.ticks) : "");
    $("bodyText").append(info);
    const status = document.createElement("p");
    $("bodyText").append(status);
    if (!tg()?.initData) {
      status.textContent = "Do‘st bilan bellashish va reyting uchun Telegramda /game orqali kiring.";
      return;
    }
    const id = session,
      body = { course, controls: log };
    async function save() {
      status.textContent = "Natija tekshirilmoqda…";
      try {
        const response = await api("finish", body);
        if (id !== session || mode !== "results") return;
        share = response;
        status.textContent = "Reytingdagi rekord　" + format(share.ticks);
        if (bot) {
          const b = document.createElement("button");
          b.textContent = "Do‘stni duelga chaqirish";
          b.onclick = invite;
          $("dialogActions").insertBefore(b, $("dialogActions").lastElementChild);
        }
      } catch (e) {
        if (id !== session || mode !== "results") return;
        status.textContent = "Reytingga yuborilmadi. ";
        const b = document.createElement("button");
        b.textContent = "Qayta yuborish";
        b.onclick = save;
        status.append(b);
      }
    }
    save();
  }
  const left = () => Math.max(0, c.duration * HZ - state.elapsed - state.penalty);
  const held = (k) => pressed.has(k) || [...pointers.values()].includes(k);
  function tick() {
    const turn = Number(held("right")) - Number(held("left")),
      brake = held("brake"),
      boost = held("boost");
    roll += (turn * 1.15 - roll) * (turn ? 0.14 : 0.08);
    const s = state;
    if (free) {
      s.elapsed++;
      s.yaw += (turn * 1.37) / HZ;
      s.speed += ((brake ? 0 : boost ? 93 : 34) - s.speed) * 0.1;
      if (!Flight.move(s)) note("Shahar chegarasi · Qaytdingiz", 1.2);
      alt = clamp(alt + (Number(held("up")) - Number(held("down"))) * 2.5, 82, 650);
      return;
    }
    const code = 1 + turn + (brake ? 6 : boost ? 3 : 0),
      last = s.gate,
      prev = s.hit;
    log += code;
    step(s, c, code);
    if (rival && rival.elapsed < opponent.controls.length)
      step(rival, c, +opponent.controls[rival.elapsed]);
    if (prev !== s.hit) {
      haptic("heavy");
      note("To‘siq!  +2 s");
      pulse("#ff214655");
    }
    if (s.gate > last) {
      haptic("medium");
      note("Halqa " + s.gate + " / " + c.gates.length + "   +32% ⚡", 0.86);
      pulse("#ddff6040");
    }
    if (left() <= 0 || s.gate === c.gates.length)
      end(s.gate === c.gates.length && s.elapsed + s.penalty <= c.duration * HZ);
  }
  function pulse(color) {
    $("flash").animate([{ background: color }, { background: "transparent" }], { duration: 380 });
  }
  const radar = $("radar").getContext("2d");
  function minimap() {
    const g = radar,
      s = state;
    g.clearRect(0, 0, 280, 280);
    g.save();
    g.translate(140, 140);
    g.save();
    g.rotate(-s.yaw);
    g.scale(0.145, 0.145);
    g.translate(-s.x, -s.z);
    const [x, z, r, b] = city.bounds;
    g.drawImage(city.minimap, x, z, r - x, b - z);
    g.restore();
    g.strokeStyle = "#8fb4da66";
    g.lineWidth = 2;
    for (const r of [50, 100, 132]) {
      g.beginPath();
      g.arc(0, 0, r, 0, Math.PI * 2);
      g.stroke();
    }
    g.beginPath();
    g.moveTo(0, -134);
    g.lineTo(0, 134);
    g.moveTo(-134, 0);
    g.lineTo(134, 0);
    g.stroke();
    g.save();
    g.rotate(-s.yaw);
    g.scale(0.145, 0.145);
    g.translate(-s.x, -s.z);
    if (!free) {
      g.beginPath();
      g.moveTo(...c.start);
      for (const [x, z] of c.gates) g.lineTo(x, z);
      g.lineWidth = 14;
      g.strokeStyle = "#e2f3ffac";
      g.stroke();
      for (const [i, [x, z]] of c.gates.entries()) {
        g.beginPath();
        g.arc(x, z, i === s.gate ? 66 : 35, 0, Math.PI * 2);
        g.fillStyle = i === s.gate ? "#daff43" : i < s.gate ? "#24c1c9" : "#fff";
        g.fill();
        if (c.obstacles.includes(i) && s.hit !== i) {
          const p = c.gates[i - 1];
          g.fillStyle = "#ff3455";
          g.fillRect((p[0] + x) / 2 - 30, (p[1] + z) / 2 - 30, 60, 60);
        }
      }
    }
    if (rival) {
      g.fillStyle = "#22caff";
      g.fillRect(rival.x - 45, rival.z - 45, 90, 90);
    }
    g.restore();
    g.beginPath();
    g.moveTo(0, 0);
    g.arc(0, 0, 116, look.yaw - Math.PI / 2 - 0.44, look.yaw - Math.PI / 2 + 0.44);
    g.closePath();
    g.fillStyle = "#d7ff4980";
    g.fill();
    g.beginPath();
    g.moveTo(0, -22);
    g.lineTo(-15, 16);
    g.lineTo(0, 10);
    g.lineTo(15, 16);
    g.closePath();
    g.fillStyle = "#fff";
    g.fill();
    g.fillStyle = "#fff";
    g.font = "bold 24px Arial";
    g.fillText("N", -9 - 113 * Math.sin(s.yaw), 9 - 113 * Math.cos(s.yaw));
    g.restore();
  }
  const landmarks = [
    ["Toshkent City", -2450, -230, 840],
    ["Teleminora", 428, -3775, 1000],
    ["Chorsu", -3729, -1675, 860],
    ["Milliy stadion", -5610, 3550, 790],
    ["Amir Temur xiyoboni", 5, 58, 690],
    ["Paxtakor", -1624, -422, 500],
    ["Chilonzor", -7300, 3820, 2500],
    ["Sergeli", -2010, 9470, 2100],
    ["Yunusobod", 1040, -6860, 1900],
    ["Yangi Toshkent", 15300, 6730, 3800],
    ["Yangi O‘zbekiston", 13000, -1550, 1500],
  ];
  function telemetry() {
    const visible = free && look.fpv;
    $("flightGlass").hidden = !visible;
    $("hud").classList.toggle("pilot", visible);
    if (!visible) return;
    const direction = ((Math.round(((state.yaw + look.yaw) * 180) / Math.PI) % 360) + 360) % 360;
    const landmark = landmarks.find(([, x, z, r]) => Math.hypot(x - state.x, z - state.z) < r);
    $("neighbourhood").textContent = landmark?.[0] || "Toshkent";
    $("cameraReadout").textContent =
      "FPV   /   " +
      String(direction).padStart(3, "0") +
      "°   /   " +
      (Surface.isNight() ? "TUN" : "KUN");
  }
  function hud() {
    telemetry();
    const degree = (Math.round((look.yaw * 180) / Math.PI) + 360) % 360;
    $("degrees").textContent = degree ? degree + "°" : "360°";
    $("resetLook").classList.toggle(
      "rotated",
      degree > 0 || Math.abs(look.pitch) > 0.02 || look.zoom !== 1,
    );
    const s = state,
      t = Math.ceil(left() / HZ),
      gate = c.gates[s.gate];
    $("time").textContent = free ? "ERKIN" : pad(Math.floor(t / 60)) + ":" + pad(t % 60);
    $("time").classList.toggle("danger", !free && t < 11);
    $("count").textContent = free
      ? Math.round(city.safeAltitude(s, alt)) + " m"
      : s.gate + " / " + c.gates.length + " ◯";
    $("speed").textContent = Math.round(s.speed * 3.6) + " km/h";
    $("energy").style.width = s.energy + "%";
    $("hint").hidden = s.elapsed > HZ * 6;
    let guide = "";
    if (free) {
      $("destination").textContent =
        (41.3117 - s.z / 111100).toFixed(4) + "° N　" + (69.2797 + s.x / 83616).toFixed(4) + "° E";
    } else if (gate) {
      const angle = offset(s, gate),
        error = Math.atan2(Math.sin(angle), Math.cos(angle));
      $("destination").textContent =
        gate[2] + "　" + Math.round(Math.hypot(gate[0] - s.x, gate[1] - s.z)) + " m";
      if (Math.abs(error) > 0.22) guide = error < 0 ? "◀  Chapga" : "O‘ngga  ▶";
      else if (c.obstacles.includes(s.gate) && s.hit !== s.gate) {
        const p = c.gates[s.gate - 1];
        if (Math.hypot(s.x - p[0], s.z - p[1]) < Math.hypot(gate[0] - p[0], gate[1] - p[1]) * 0.5)
          guide = "Qizildan qoching!";
      }
    }
    $("guidance").textContent = guide;
    if (elapsed > notice) $("popup").textContent = "";
    minimap();
  }
  function animate(now) {
    const dt = Math.min(0.25, (now - stamp) / 1000);
    stamp = now;
    elapsed += dt;
    const target = active() ? clamp((state.speed * 3.6 - 150) / 50, 0, 1) : 0;
    surge += (target - surge) * (1 - Math.exp(-dt * 4));
    if (mode === "countdown") {
      if (elapsed >= hold) {
        change("play");
        note("Uchdik!", 0.55);
      } else if (!free) note(String(Math.ceil(hold - elapsed)), 0.4);
    }
    if (mode === "play") {
      acc += dt;
      while (acc >= 1 / HZ && mode === "play") {
        acc -= 1 / HZ;
        tick();
      }
    }
    if (mode === "play" || mode === "countdown") {
      positionCamera(
        (Number(held("east")) - Number(held("west"))) * dt * 2.35,
        (Number(held("lower")) - Number(held("raise"))) * dt * 1.15,
      );
      hud();
    }
    const standby = mode === "home" || mode === "board" || mode === "info";
    if (mode === "film") {
      Panorama.frame();
      requestAnimationFrame(animate);
      return;
    }
    if (mode === "map") {
      requestAnimationFrame(animate);
      return;
    }
    if ((mode !== "paused" && mode !== "results" && (!standby || now - frame >= 33)) || frame === 0) {
      city.render({
        state,
        c,
        menu: standby,
        look: { ...look, zoom: look.zoom * (1 + 0.15 * surge) },
        free,
        t: elapsed,
        roll,
        rival,
        alt: city.safeAltitude(state, alt),
      });
      frame = now;
    }
    requestAnimationFrame(animate);
  }
  $("start").onclick = () => start();
  $("free").onclick = () => {
    // Start the sightseeing flight alongside the Nest One tower.
    start(true, [-2420, 490]);
  };
  $("rank").onclick = board;
  $("info").onclick = info;
  $("prev").onclick = () => select(course - 1);
  $("nextRoute").onclick = () => select(course + 1);
  $("pauseBtn").onclick = pause;
  $("reload").onclick = () => location.reload();
  $("mapHome").onclick = $("mapFlight").onclick = openMap;
  $("resetLook").onclick = resetLook;
  $("camMode").onclick = toggleView;
  const controls = {
    KeyQ: "west",
    KeyE: "east",
    KeyR: "raise",
    KeyF: "lower",
    ArrowLeft: "left",
    KeyA: "left",
    ArrowRight: "right",
    KeyD: "right",
    ArrowUp: "boost",
    KeyW: "boost",
    Space: "boost",
    ArrowDown: "brake",
    KeyS: "brake",
    Equal: "up",
    NumpadAdd: "up",
    Minus: "down",
    NumpadSubtract: "down",
  };
  document.addEventListener("keydown", (e) => {
    if (!city || (e.repeat && !(mode === "film" && e.code.startsWith("Arrow")))) return;
    if (mode === "film") {
      Panorama.key(e);
      return;
    }
    if (e.code === "KeyN" && (active() || mode === "home")) {
      toggleLight();
      return;
    }
    if (mode === "map") {
      if (["Escape", "KeyM"].includes(e.code)) $("leaveMap").click();
      return;
    }
    if (e.code === "KeyM") {
      openMap();
      return;
    }
    if (e.code === "KeyV" && active()) {
      toggleView();
      return;
    }
    if (e.code === "KeyC" && active()) {
      resetLook();
      return;
    }
    if (mode === "home") {
      if (e.code === "ArrowLeft") select(course - 1);
      if (e.code === "ArrowRight") select(course + 1);
      if (e.code === "Enter" && e.target === document.body) start();
      return;
    }
    if (e.code === "KeyP" || e.code === "Escape") {
      if (mode === "paused") $("dialogActions").firstElementChild.click();
      else if (["play", "countdown"].includes(mode)) pause();
      else if (mode !== "loading") home();
      return;
    }
    if (controls[e.code] && ["play", "countdown"].includes(mode)) {
      e.preventDefault();
      pressed.add(controls[e.code]);
    }
  });
  document.addEventListener("keyup", (e) => pressed.delete(controls[e.code]));
  for (const b of document.querySelectorAll("[data-key]")) {
    b.onpointerdown = (e) => {
      e.preventDefault();
      b.setPointerCapture(e.pointerId);
      pointers.set(e.pointerId, b.dataset.key);
      b.classList.add("held");
    };
    b.onlostpointercapture =
      b.onpointerup =
      b.onpointercancel =
        (e) => {
          pointers.delete(e.pointerId);
          b.classList.remove("held");
        };
    b.oncontextmenu = (e) => e.preventDefault();
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      pause();
      Panorama.suspend();
    }
  });
  window.addEventListener("blur", () => {
    Panorama.suspend();
    clearControls();
    pause();
  });
  window.addEventListener("resize", () => {
    city?.resize();
    frame = 0;
  });
  function error(text) {
    $("loadText").textContent = text;
    $("reload").hidden = false;
    change("loading");
  }
  let watchdog = 0;
  async function boot() {
    // If anything in the start-up chain stalls, show a message instead of an endless loading screen.
    watchdog = setTimeout(() => {
      if (mode === "loading")
        error("Yuklash juda uzoq davom etdi. Internetni tekshirib, qayta yuklang.");
    }, 45000);
    const fetchJSON = async (path) => {
      const ctrl = new AbortController(),
        timer = setTimeout(() => ctrl.abort(), 20000);
      try {
        const r = await fetch("/game/" + path + ".json?v=2", { signal: ctrl.signal });
        if (!r.ok) throw Error(path);
        return await r.json();
      } finally {
        clearTimeout(timer);
      }
    };
    const [routes, map, region] = await Promise.all([
      fetchJSON("routes"),
      fetchJSON("tashkent"),
      fetchJSON("region"),
    ]);
    Flight.setRegion(region);
    courses = routes;
    select(0);
    $("loadText").textContent = "3D shahar tayyorlanmoqda…";
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    city = await City.create($("scene"), map, region);
    setupCamera();
    city.view.addEventListener("webglcontextlost", (e) => {
      e.preventDefault();
      pause();
      error("3D tasvir uzildi. O‘yinni qayta yuklang.");
    });
    $("renderer").textContent = city.lite ? "Yengil rejim" : "";
    if (location.hash.includes("tgWebAppData")) {
      for (let i = 0; i < 45 && !tg(); i++) await new Promise((r) => setTimeout(r, 80));
    }
    try {
      tg()?.ready();
      tg()?.expand();
      if (tg()?.isVersionAtLeast("7.7")) tg().disableVerticalSwipes();
      tg()?.onEvent("deactivated", () => {
        pause();
        Panorama.suspend();
      });
    } catch {}
    if (challenge) {
      try {
        opponent = await api("challenge?code=" + encodeURIComponent(challenge));
        select(opponent.course);
      } catch (e) {
        $("best").textContent = e.message;
      }
    }
    clearTimeout(watchdog);
    change("home");
    stamp = performance.now();
    animate(stamp);
  }
  boot().catch((e) => {
    clearTimeout(watchdog);
    console.error(e);
    error("O‘yin yuklanmadi. Internetni tekshirib, qayta urinib ko‘ring.");
  });
})();
