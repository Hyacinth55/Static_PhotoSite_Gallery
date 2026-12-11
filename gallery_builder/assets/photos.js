"use strict";
const popup = document.querySelector("dialog");
if (popup && typeof popup.showModal === "function") {
  const full = popup.querySelector("img");
  const caption = popup.querySelector("p");
  document.querySelector(".gallery")?.addEventListener("click", event => {
    const link = event.target.closest("a[data-full]");
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button > 0) return;
    event.preventDefault();
    full.src = link.href;
    full.alt = link.querySelector("img").alt;
    caption.textContent = full.alt;
    popup.showModal();
  });
  popup.querySelector("button").addEventListener("click", () => popup.close());
  popup.addEventListener("close", () => full.removeAttribute("src"));
}
