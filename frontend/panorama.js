/* Local equirectangular imagery. Reuse the game renderer and never upload media. */
const Panorama = (() => {
  const $ = (id) => document.getElementById(id);
  let renderer, leave, current, drag;
  const types = new Set(["image/jpeg", "image/webp", "image/png", "video/mp4", "video/webm"]);

  function reset() {
    if (!current) return;
    Object.assign(current, { yaw: Math.PI / 2, pitch: 0, fov: 76 });
  }
  function turn(dx, dy) {
    if (!current) return;
    current.yaw += dx;
    current.pitch = Flight.clamp(current.pitch + dy, -1.55, 1.55);
  }
  function release() {
    const item = current;
    current = drag = null;
    if (!item) return;
    const { media, url, mesh } = item;
    if (media) {
      media.onloadeddata = media.onload = media.onerror = media.onpause = media.onplaying = null;
      if (item.video) media.pause();
      media.removeAttribute("src");
      if (item.video) media.load();
    }
    if (url) URL.revokeObjectURL(url);
    if (mesh) {
      mesh.geometry.dispose();
      mesh.material.map.dispose();
      mesh.material.dispose();
    }
    $("filmPlay").hidden = true;
  }
  function close() {
    release();
    $("film").hidden = true;
    leave();
    $("localFilm").focus({ preventScroll: true });
  }
  function fail(message) {
    release();
    $("filmType").textContent = "Fayl";
    $("filmText").textContent = message;
  }
  function suspend() {
    if (current?.video) current.media.pause();
  }
  function play() {
    const item = current;
    if (!item?.video || !item.mesh) return;
    if (!item.media.paused) return suspend();
    item.media.play().catch(() => {
      if (current === item) $("filmText").textContent = "Videoni boshlash uchun ijro tugmasini bosing.";
    });
  }
  function prepare(item) {
    if (item !== current || item.mesh) return;
    const { media, video } = item;
    const w = video ? media.videoWidth : media.naturalWidth;
    const h = video ? media.videoHeight : media.naturalHeight;
    if (!h || Math.abs(w / h - 2) > 0.02)
      return fail("360° panorama uchun 2:1 o‘lchamli foto yoki video kerak. Masalan, 4096 × 2048.");
    if (w > Math.min(renderer.maxFilmSize, 8192))
      return fail("Tasvir bu qurilma uchun katta. Kichikroq 2:1 fayl tanlang.");
    const texture = video ? new T.VideoTexture(media) : new T.Texture(media);
    texture.colorSpace = T.SRGBColorSpace;
    texture.generateMipmaps = false;
    texture.magFilter = texture.minFilter = T.LinearFilter;
    texture.needsUpdate = true;
    const geometry = new T.SphereGeometry(10, 64, 40);
    // Reverse winding so the equirectangular frame is legible from inside.
    geometry.scale(-1, 1, 1);
    item.mesh = new T.Mesh(geometry, new T.MeshBasicMaterial({ map: texture, toneMapped: false }));
    item.scene = new T.Scene();
    item.scene.add(item.mesh);
    item.camera = new T.PerspectiveCamera(item.fov, innerWidth / innerHeight, 0.1, 30);
    $("filmText").textContent = "Atrofga qarash uchun tasvirni suring";
    item.until = performance.now() + 3600;
    if (video) {
      $("filmPlay").hidden = false;
      $("filmPlay").textContent = "Ijro";
      media.onplaying = () => {
        $("filmPlay").textContent = "Pauza";
      };
      media.onpause = () => {
        $("filmPlay").textContent = "Ijro";
      };
      if (!document.hidden) play();
    }
  }
  function open(file) {
    $("film").hidden = false;
    $("filmText").textContent = "Qurilmadan ochilmoqda…";
    if (!types.has(file.type)) return fail("JPG, WebP, PNG, MP4 yoki WebM fayl tanlang.");
    const video = file.type.startsWith("video/");
    const media = video ? document.createElement("video") : new Image();
    const item = (current = { media, video });
    reset();
    $("filmType").textContent = video ? "Video" : "Foto";
    if (video) {
      media.muted = true;
      media.playsInline = true;
      media.preload = "auto";
      media.onloadeddata = () => prepare(item);
    } else media.onload = () => prepare(item);
    media.onerror = () => {
      if (current === item) fail("Faylni ochib bo‘lmadi. Boshqa formatni sinang.");
    };
    item.url = URL.createObjectURL(file);
    media.src = item.url;
  }
  function setup(city, enter, exit) {
    if (!city.renderFilm) return;
    renderer = city;
    leave = exit;
    const file = $("file360"),
      view = city.view;
    $("localFilm").hidden = false;
    $("localFilm").onclick = () => file.click();
    file.onchange = () => {
      const selection = file.files[0];
      file.value = "";
      if (selection) {
        enter();
        open(selection);
      }
    };
    $("filmClose").onclick = close;
    $("filmPlay").onclick = play;
    view.addEventListener("pointerdown", (e) => {
      if (!current?.mesh || drag) return;
      view.setPointerCapture(e.pointerId);
      drag = { id: e.pointerId, x: e.clientX, y: e.clientY };
    });
    view.addEventListener("pointermove", (e) => {
      if (drag?.id !== e.pointerId || !current) return;
      const scale = (current.fov * Math.PI) / (180 * innerHeight);
      turn((e.clientX - drag.x) * scale, (e.clientY - drag.y) * scale);
      drag.x = e.clientX;
      drag.y = e.clientY;
    });
    for (const name of ["pointerup", "pointercancel", "lostpointercapture"])
      view.addEventListener(name, (e) => {
        if (e.pointerId === drag?.id) drag = null;
      });
    view.addEventListener(
      "wheel",
      (e) => {
        if (!current) return;
        e.preventDefault();
        current.fov = Flight.clamp(current.fov + e.deltaY * 0.045, 35, 105);
      },
      { passive: false },
    );
    view.addEventListener("dblclick", reset);
    window.addEventListener("pagehide", suspend);
  }
  function key(e) {
    switch (e.code) {
      case "Escape":
        close();
        break;
      case "Space":
        play();
        break;
      case "KeyC":
        reset();
        break;
      case "ArrowLeft":
        turn(0.18, 0);
        break;
      case "ArrowRight":
        turn(-0.18, 0);
        break;
      case "ArrowUp":
        turn(0, 0.13);
        break;
      case "ArrowDown":
        turn(0, -0.13);
        break;
      default:
        return;
    }
    e.preventDefault();
  }
  function frame() {
    if (!current?.mesh) return;
    const { camera, scene, yaw, pitch, fov } = current;
    if (current.until && performance.now() > current.until) {
      $("filmText").textContent = "";
      current.until = 0;
    }
    camera.aspect = innerWidth / innerHeight;
    camera.fov = fov;
    camera.updateProjectionMatrix();
    camera.rotation.set(pitch, yaw, 0, "YXZ");
    renderer.renderFilm(scene, camera);
  }
  return { setup, frame, key, suspend };
})();
