"use strict";

// Restore the original consent contract: external fonts are never requested before consent.
(function () {
  const banner = document.getElementById("cookie-consent-banner");
  const fontLink = document.querySelector("link[data-gallery-fonts]");
  if (!banner || !fontLink) return;
  const key = "cookie_consent";
  let saved = null;
  try { saved = localStorage.getItem(key); } catch (_) { /* file preview may restrict storage */ }
  function apply(state) {
    const accepted = state === "accepted";
    if (accepted) {
      fontLink.rel = "stylesheet";
      fontLink.href = fontLink.dataset.href;
      document.documentElement.dataset.fontConsent = "accepted";
    } else {
      fontLink.removeAttribute("rel");
      fontLink.removeAttribute("href");
      delete document.documentElement.dataset.fontConsent;
    }
    banner.hidden = accepted || state === "declined";
  }
  function choose(state) {
    try { localStorage.setItem(key, state); } catch (_) { /* still honor choice on this page */ }
    apply(state);
  }
  document.getElementById("cookie-accept-btn").addEventListener("click", () => choose("accepted"));
  document.getElementById("cookie-decline-btn").addEventListener("click", () => choose("declined"));
  for (const control of document.querySelectorAll(".cookie-manage-link")) {
    control.addEventListener("click", event => {
      event.preventDefault();
      try { localStorage.removeItem(key); } catch (_) { /* no saved choice is accessible */ }
      apply(null);
      document.getElementById("cookie-decline-btn").focus();
    });
  }
  apply(saved === "accepted" || saved === "declined" ? saved : null);
})();

// The same horizontal dropdown navigation as on the established site.
for (const region of document.querySelectorAll(".design-nav")) {
  const groups = [...region.querySelectorAll(".design-submenu")];
  const closeGroups = (keep) => groups.forEach(group => {
    if (group !== keep) group.open = false;
  });
  for (const group of groups) {
    group.addEventListener("toggle", () => { if (group.open) closeGroups(group); });
  }
  region.addEventListener("keydown", event => {
    if (event.key !== "Escape") return;
    const active = groups.find(group => group.open);
    if (active) {
      closeGroups();
      active.querySelector("summary").focus();
      event.preventDefault();
    } else if (region instanceof HTMLDetailsElement && region.open) {
      region.open = false;
      region.querySelector("summary").focus();
      event.preventDefault();
    }
  });
  document.addEventListener("pointerdown", event => {
    if (!region.contains(event.target)) {
      closeGroups();
      if (region instanceof HTMLDetailsElement) region.open = false;
    }
  });
}

const featured = document.querySelector("[data-featured]");
const featuredCount = featured && Number.isInteger(window.galleryMainCount) && window.galleryMainCount > 0
  ? window.galleryMainCount : featured?.childElementCount || 0;
if (featured && Array.isArray(window.galleryHomePhotos) && window.galleryHomePhotos.length > featuredCount && featuredCount > 0) {
  const pool = window.galleryHomePhotos.slice();
  const items = [];
  for (let n = 0; n < featuredCount; n += 1) {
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
  function bindControl(button, activate) {
    // A rapid tap after a swipe can arrive without a compatibility click.
    let tap = null;
    button.addEventListener("touchstart", event => {
      const touch = event.touches[0];
      tap = event.touches.length === 1 ? {id: touch.identifier, x: touch.clientX, y: touch.clientY} : null;
    }, {passive: true});
    button.addEventListener("touchcancel", () => { tap = null; }, {passive: true});
    button.addEventListener("touchend", event => {
      const start = tap;
      tap = null;
      if (!start || event.touches.length || !event.cancelable) return;
      const touch = Array.from(event.changedTouches).find(finger => finger.identifier === start.id);
      if (!touch || Math.hypot(touch.clientX - start.x, touch.clientY - start.y) > 12 ||
          !button.contains(document.elementFromPoint(touch.clientX, touch.clientY))) return;
      event.preventDefault();
      activate();
    }, {passive: false});
    button.addEventListener("click", activate);
  }

  bindControl(previous, () => move(-1));
  bindControl(next, () => move(1));
  bindControl(closer, () => { if (popup.open) popup.close(); });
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
  stage.addEventListener("pointerdown", event => {
    if (event.pointerType !== "touch") return;
    if (!event.isPrimary || (window.visualViewport?.scale || 1) > 1.02) {
      gesture = null;
      return;
    }
    gesture = {x: event.clientX, y: event.clientY, id: event.pointerId};
  });
  stage.addEventListener("pointercancel", () => { gesture = null; });
  stage.addEventListener("pointerup", event => {
    const start = gesture;
    gesture = null;
    if (!start || event.pointerId !== start.id || (window.visualViewport?.scale || 1) > 1.02) return;
    const dx = event.clientX - start.x;
    const dy = event.clientY - start.y;
    if (Math.abs(dx) >= 48 && Math.abs(dx) > 1.35 * Math.abs(dy)) {
      move(dx < 0 ? 1 : -1);
    }
  });
}
