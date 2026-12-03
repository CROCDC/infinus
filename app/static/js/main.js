(() => {
  "use strict";

  const FOLLOW = "infinus:follow";
  const VISITED = "infinus:visited";
  const LEAVE = 1.5;

  const store = {
    get(key) {
      try { return localStorage.getItem(key); } catch (error) { return null; }
    },
    set(key, value) {
      try { localStorage.setItem(key, value); } catch (error) { return; }
    },
    drop(key) {
      try { localStorage.removeItem(key); } catch (error) { return; }
    }
  };

  document.querySelectorAll("[data-gallery]").forEach((track) => {
    const box = track.closest(".gallery");
    const count = box.querySelector("[data-count]");
    const steps = box.querySelectorAll("[data-step]");
    const total = track.children.length;
    const index = () => Math.round(track.scrollLeft / Math.max(track.clientWidth, 1));
    const show = () => {
      const at = index();
      if (count) count.textContent = String(at + 1);
      steps.forEach((step) => {
        const delta = Number(step.dataset.step);
        step.disabled = at + delta < 0 || at + delta >= total;
      });
    };
    steps.forEach((step) => {
      step.addEventListener("click", () => {
        const at = Math.min(Math.max(index() + Number(step.dataset.step), 0), total - 1);
        track.scrollTo({ left: at * track.clientWidth });
      });
    });
    track.addEventListener("scroll", show, { passive: true });
    track.addEventListener("keydown", (event) => {
      const delta = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
      if (!delta) return;
      event.preventDefault();
      const at = Math.min(Math.max(index() + delta, 0), total - 1);
      track.scrollTo({ left: at * track.clientWidth });
    });
    show();
  });

  const source = document.getElementById("stops");
  const button = document.querySelector("[data-locate]");
  if (!source || !button) return;

  const stops = JSON.parse(source.textContent);
  const status = document.querySelector("[data-status]");
  const label = button.querySelector("[data-locate-label]");
  const here = document.querySelector("[data-here]");
  const pageStop = document.body.dataset.pageStop || "";
  const map = document.querySelector("[data-projection]");
  const you = document.querySelector("[data-you]");
  const idle = status.textContent;
  let watch = null;
  let current = null;

  const visited = new Set((store.get(VISITED) || "").split(" ").filter(Boolean));

  const distance = (lat1, lon1, lat2, lon2) => {
    const rad = Math.PI / 180;
    const dlat = (lat2 - lat1) * rad;
    const dlon = (lon2 - lon1) * rad;
    const a = Math.sin(dlat / 2) ** 2 +
      Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dlon / 2) ** 2;
    return 2 * 6371000 * Math.asin(Math.sqrt(a));
  };

  const metres = (value) => value < 1000
    ? `${Math.round(value / 10) * 10} m`
    : `${(value / 1000).toFixed(1).replace(".", ",")} km`;

  const link = (stop) => {
    const anchor = document.createElement("a");
    anchor.href = stop.url;
    anchor.textContent = stop.title;
    return anchor;
  };

  const say = (...parts) => {
    status.replaceChildren(...parts);
  };

  const mark = () => {
    document.querySelectorAll("[data-stop]").forEach((node) => {
      node.classList.toggle("is-here", current !== null && node.dataset.stop === current.slug);
      node.classList.toggle("is-visited", visited.has(node.dataset.stop));
    });
  };

  const place = (lat, lon) => {
    if (!map || !you) return;
    const [lat0, lon0, kx, ky, x0, y0] = map.dataset.projection.split(" ").map(Number);
    const box = map.viewBox.baseVal;
    const x = x0 + (lon - lon0) * kx;
    const y = y0 - (lat - lat0) * ky;
    const inside = x >= 0 && y >= 0 && x <= box.width && y <= box.height;
    you.toggleAttribute("hidden", !inside);
    if (inside) you.setAttribute("transform", `translate(${x.toFixed(1)} ${y.toFixed(1)})`);
  };

  const banner = () => {
    if (!here) return;
    if (current === null) {
      here.hidden = true;
      return;
    }
    here.hidden = false;
    if (current.slug === pageStop) {
      here.replaceChildren("Estás en esta parada.");
    } else {
      here.replaceChildren("Estás en ", link(current), `, la parada ${current.number}.`);
    }
  };

  const locate = (position) => {
    const { latitude, longitude } = position.coords;
    let nearest = null;
    stops.forEach((stop) => {
      stop.away = distance(latitude, longitude, stop.lat, stop.lon);
      if (nearest === null || stop.away < nearest.away) nearest = stop;
    });
    const inside = stops.filter((stop) => stop.away <= stop.radius)
      .sort((a, b) => a.away - b.away)[0];
    if (inside) {
      current = inside;
    } else if (current !== null && current.away > current.radius * LEAVE) {
      current = null;
    }
    if (current !== null) {
      visited.add(current.slug);
      store.set(VISITED, [...visited].join(" "));
      say("Estás en ", link(current), `, la parada ${current.number}.`);
    } else {
      say("La parada más cercana es ", link(nearest), `, a ${metres(nearest.away)}.`);
    }
    mark();
    place(latitude, longitude);
    banner();
  };

  const fail = (error) => {
    if (error.code === 1) {
      stop();
      say("La guía no tiene permiso para usar tu ubicación. Podés darlo en los ajustes del navegador.");
    } else {
      say("Buscando señal de GPS…");
    }
  };

  const start = () => {
    if (!("geolocation" in navigator)) {
      say("Este navegador no informa la ubicación.");
      return;
    }
    store.set(FOLLOW, "on");
    button.setAttribute("aria-pressed", "true");
    label.textContent = "Dejar de seguirme";
    say("Buscando señal de GPS…");
    watch = navigator.geolocation.watchPosition(locate, fail, {
      enableHighAccuracy: true,
      maximumAge: 5000,
      timeout: 20000
    });
  };

  function stop() {
    if (watch !== null) navigator.geolocation.clearWatch(watch);
    watch = null;
    current = null;
    store.drop(FOLLOW);
    button.setAttribute("aria-pressed", "false");
    label.textContent = "Usar mi ubicación";
    say(idle);
    if (you) you.toggleAttribute("hidden", true);
    mark();
    banner();
  }

  button.addEventListener("click", () => (watch === null ? start() : stop()));
  mark();
  if (store.get(FOLLOW) === "on") start();
})();
