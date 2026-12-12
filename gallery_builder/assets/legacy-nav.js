(() => {
  const regions = [...document.querySelectorAll('.design-nav')];
  for (const region of regions) {
    const groups = [...region.querySelectorAll('.design-submenu')];
    const close = (keep) => groups.forEach((group) => {
      if (group !== keep) group.open = false;
    });
    for (const group of groups) {
      group.addEventListener('toggle', () => { if (group.open) close(group); });
    }
    region.addEventListener('keydown', (event) => {
      if (event.key !== 'Escape') return;
      const active = groups.find((group) => group.open);
      if (active) {
        close();
        active.querySelector('summary').focus();
      } else if (region instanceof HTMLDetailsElement && region.open) {
        region.open = false;
        region.querySelector('summary').focus();
      }
    });
    document.addEventListener('pointerdown', (event) => {
      if (!region.contains(event.target)) {
        close();
        if (region instanceof HTMLDetailsElement) region.open = false;
      }
    });
  }
})();
