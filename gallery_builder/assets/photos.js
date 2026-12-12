"use strict";

const featured = document.querySelector("[data-featured]");
if (featured && Array.isArray(window.galleryHomePhotos) && window.galleryHomePhotos.length > 4) {
  const pool = window.galleryHomePhotos.slice();
  const items = [];
  for (let n = 0; n < 4; n += 1) {
    const i = n + Math.floor(Math.random() * (pool.length - n));
    [pool[n], pool[i]] = [pool[i], pool[n]];
    const [href, src, label] = pool[n];
    const link = document.createElement("a");
    const image = document.createElement("img");
    link.href = href;
    link.dataset.full = "";
    image.src = src;
    image.alt = label;
    link.append(image);
    items.push(link);
  }
  featured.replaceChildren(...items);
}

const popup = document.querySelector("dialog[data-photo-viewer]");
if (popup && typeof popup.showModal === "function") {
  const stage = popup.querySelector(".viewer-stage");
  const full = popup.querySelector("img");
  const caption = popup.querySelector(".viewer-caption");
  const counter = popup.querySelector(".viewer-count");
  const previous = popup.querySelector("[data-prev]");
  const next = popup.querySelector("[data-next]");
  const closer = popup.querySelector("[data-close]");
  let group = [];
  let active = 0;
  let opener = null;
  let gesture = null;

  function show(index) {
    active = index;
    const link = group[index];
    const label = link.querySelector("img")?.alt || "";
    full.src = link.href;
    full.alt = label;
    caption.textContent = label;
    counter.textContent = `${index + 1} из ${group.length}`;
    previous.hidden = next.hidden = group.length < 2;
    previous.setAttribute("aria-disabled", String(index === 0));
    next.setAttribute("aria-disabled", String(index === group.length - 1));
  }

  function move(delta) {
    const target = active + delta;
    if (popup.open && target >= 0 && target < group.length) show(target);
  }

  document.addEventListener("click", event => {
    const link = event.target.closest("a[data-full]");
    const gallery = link?.closest("[data-photo-gallery]");
    if (!gallery || popup.open || event.defaultPrevented || event.ctrlKey || event.metaKey ||
        event.shiftKey || event.altKey || event.button > 0) return;
    group = Array.from(gallery.querySelectorAll("a[data-full]"));
    const index = group.indexOf(link);
    if (index < 0) return;
    event.preventDefault();
    opener = link;
    show(index);
    popup.showModal();
    closer.focus({preventScroll: true});
  });
  previous.addEventListener("click", () => move(-1));
  next.addEventListener("click", () => move(1));
  closer.addEventListener("click", () => popup.close());
  popup.addEventListener("keydown", event => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const delta = event.key === "ArrowLeft" ? -1 : event.key === "ArrowRight" ? 1 : 0;
    if (!delta) return;
    event.preventDefault();
    move(delta);
  });
  popup.addEventListener("click", event => {
    if (event.target !== popup) return;
    const rect = popup.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right ||
        event.clientY < rect.top || event.clientY > rect.bottom) popup.close();
  });
  popup.addEventListener("close", () => {
    full.removeAttribute("src");
    gesture = null;
    group = [];
    opener?.focus({preventScroll: true});
    opener = null;
  });
  stage.addEventListener("touchstart", event => {
    gesture = event.touches.length === 1 && (window.visualViewport?.scale || 1) <= 1.02 ?
      {x: event.touches[0].clientX, y: event.touches[0].clientY, id: event.touches[0].identifier} : null;
  }, {passive: true});
  stage.addEventListener("touchcancel", () => { gesture = null; }, {passive: true});
  stage.addEventListener("touchend", event => {
    const start = gesture;
    gesture = null;
    if (!start || event.touches.length || (window.visualViewport?.scale || 1) > 1.02) return;
    const finger = Array.from(event.changedTouches).find(touch => touch.identifier === start.id);
    if (!finger) return;
    const dx = finger.clientX - start.x;
    const dy = finger.clientY - start.y;
    if (Math.abs(dx) >= 48 && Math.abs(dx) > 1.35 * Math.abs(dy)) {
      if (event.cancelable) event.preventDefault();
      move(dx < 0 ? 1 : -1);
    }
  }, {passive: false});
}
