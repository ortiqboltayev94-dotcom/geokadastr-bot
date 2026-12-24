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
    frame = 0;
  const isMobile = () => matchMedia("(pointer:coarse)").matches;
  const pressed = new Set(),
    pointers = new Map();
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
      "Dron o‘zi oldinga uchadi. Yashil halqalarni ketma-ket nishonga oling. Qizil to‘siqqa urilsangiz 2 soniya yo‘qotasiz.\n\nTelefon  ·  Chap va o‘ng tugmalarni bosib buriling. Chaqmoq tezlashtiradi, pastga qo‘sh strelka sekinlashtiradi.\n\nKompyuter  ·  A va D yoki ← → bilan buriling. W yoki Space tezlashtiradi, S sekinlashtiradi. P o‘yinni to‘xtatadi.\n\nErkin parvozda + va − bilan balandlikni o‘zgartiring.\n\nToshkent markazining o‘yin modeli. Bino balandliklarining bir qismi taxminiy. Xarita navigatsiya uchun mo‘ljallanmagan.",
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
  function start(roam = false) {
    session++;
    free = roam;
    state = initial(c);
    alt = c.alt;
    roll = 0;
    log = "";
    share = null;
    acc = 0;
    rival = !free && opponent?.course === course ? initial(c) : null;
    $("height").hidden = !free;
    $("hint").textContent = isMobile()
      ? "‹ ›  Burilish　 ·　 ϟ Tezlik　 ·　 ⌄ Tormoz"
      : "← →  Burilish　 ·　 W  Tezlik　 ·　 S  Tormoz　 ·　 P  Pauza";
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
        ["Qayta boshlash", () => start(free)],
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
    roll += (turn - roll) * 0.16;
    const s = state;
    if (free) {
      s.elapsed++;
      s.yaw += (turn * 1.37) / HZ;
      s.speed += ((brake ? 0 : boost ? 93 : 34) - s.speed) * 0.1;
      const x = s.x + (Math.sin(s.yaw) * s.speed) / HZ,
        z = s.z - (Math.cos(s.yaw) * s.speed) / HZ;
      s.x = clamp(x, -4100, 1500);
      s.z = clamp(z, -4440, 1200);
      if (x !== s.x || z !== s.z) note("Xarita chegarasi · Buriling", 0.5);
      alt = clamp(alt + (Number(held("up")) - Number(held("down"))) * 2.5, 82, 430);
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
  function hud() {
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
      hud();
    }
    const standby = mode === "home" || mode === "board" || mode === "info";
    if ((mode !== "paused" && mode !== "results" && (!standby || now - frame >= 33)) || frame === 0) {
      city.render({
        state,
        c,
        menu: standby,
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
  $("free").onclick = () => start(true);
  $("rank").onclick = board;
  $("info").onclick = info;
  $("prev").onclick = () => select(course - 1);
  $("nextRoute").onclick = () => select(course + 1);
  $("pauseBtn").onclick = pause;
  $("reload").onclick = () => location.reload();
  const controls = {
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
    if (e.repeat || !city) return;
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
    if (document.hidden) pause();
  });
  window.addEventListener("blur", () => {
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
  async function boot() {
    const fetchJSON = async (path) => {
      const r = await fetch("/game/" + path + ".json?v=1");
      if (!r.ok) throw Error(path);
      return r.json();
    };
    const [routes, map] = await Promise.all([fetchJSON("routes"), fetchJSON("tashkent")]);
    courses = routes;
    select(0);
    $("loadText").textContent = "3D shahar tayyorlanmoqda…";
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    city = City.create($("scene"), map);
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
      tg()?.onEvent("deactivated", () => pause());
    } catch {}
    if (challenge) {
      try {
        opponent = await api("challenge?code=" + encodeURIComponent(challenge));
        select(opponent.course);
      } catch (e) {
        $("best").textContent = e.message;
      }
    }
    change("home");
    stamp = performance.now();
    animate(stamp);
  }
  boot().catch((e) => {
    console.error(e);
    error("O‘yin yuklanmadi. Internetni tekshirib, qayta urinib ko‘ring.");
  });
})();
