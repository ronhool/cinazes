const timeNodes = document.querySelectorAll("[data-moscow-time]");
const disabledNavLinks = document.querySelectorAll("[data-disabled-link]");
const mobileMenus = document.querySelectorAll("[data-mobile-menu]");

const englishPage = document.documentElement.lang === "en";

function moscowTimeLabel() {
  const time = new Intl.DateTimeFormat("ru-RU", {
    timeZone: "Europe/Moscow",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date());

  const [hours = "--", minutes = "--"] = time.split(":");
  return `${englishPage ? "moscow" : "москва"} ${hours}<span class="time-colon">:</span>${minutes}`;
}

function updateMoscowTime() {
  const label = moscowTimeLabel();
  for (const node of timeNodes) {
    node.innerHTML = label;
  }
}

function scheduleMoscowTime() {
  updateMoscowTime();

  const now = new Date();
  const delay = (60 - now.getSeconds()) * 1000 - now.getMilliseconds();

  window.setTimeout(() => {
    updateMoscowTime();
    window.setInterval(updateMoscowTime, 60000);
  }, delay);
}

function setupLabMenu(menu) {
  const trigger = menu.querySelector("[data-lab-trigger]");
  if (!trigger) return;

  function setPinned(isPinned) {
    menu.classList.toggle("is-pinned", isPinned);
    trigger.setAttribute("aria-expanded", String(isPinned));
  }

  trigger.addEventListener("click", (event) => {
    event.preventDefault();
    setPinned(!menu.classList.contains("is-pinned"));
  });

  document.addEventListener("click", (event) => {
    if (!menu.contains(event.target)) setPinned(false);
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") setPinned(false);
  });
}

function setupMobileMenu(menu) {
  const toggle = menu.querySelector("[data-mobile-toggle]");
  const panel = menu.querySelector("[data-mobile-panel]");
  const close = menu.querySelector("[data-mobile-close]");
  const labTrigger = menu.querySelector("[data-mobile-lab-trigger]");
  const labSection = menu.querySelector("[data-mobile-lab]");

  if (!toggle || !panel) return;

  function setMenuOpen(isOpen) {
    const restoreFocus = !isOpen && panel.contains(document.activeElement);
    menu.classList.toggle("is-mobile-open", isOpen);
    if (restoreFocus) toggle.focus();
    toggle.setAttribute("aria-expanded", String(isOpen));
  }

  function setLabOpen(isOpen) {
    if (!labSection || !labTrigger) return;
    labSection.classList.toggle("is-open", isOpen);
    labTrigger.setAttribute("aria-expanded", String(isOpen));
  }

  toggle.addEventListener("click", () => {
    setMenuOpen(!menu.classList.contains("is-mobile-open"));
  });

  if (close) {
    close.addEventListener("click", () => setMenuOpen(false));
  }

  if (labTrigger) {
    labTrigger.addEventListener("click", () => {
      setLabOpen(!labSection.classList.contains("is-open"));
    });
  }

  document.addEventListener("click", (event) => {
    if (!menu.contains(event.target)) setMenuOpen(false);
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      setMenuOpen(false);
      setLabOpen(false);
    }
  });
}

function findNavLinkByText(selector, text) {
  for (const link of document.querySelectorAll(selector)) {
    if (link.textContent.trim() === text) return link;
  }
  return null;
}

function syncFontsNavActive() {
  const path = window.location.pathname;
  const isFontsSection =
    path === "/fonts-test" ||
    path.startsWith("/fonts-test/") ||
    path.startsWith("/fonts/");
  if (!isFontsSection) return;

  const desktopLink = findNavLinkByText(".nav-group a", "шрифты");
  if (desktopLink) desktopLink.classList.add("nav-active");
}

function syncMobileNavActive() {
  const activeLink = document.querySelector(".nav-group a.nav-active");
  if (activeLink) {
    const href = activeLink.getAttribute("href");
    if (href === "#") {
      const mobileLink = findNavLinkByText(".head-mobile-nav a", activeLink.textContent.trim());
      if (mobileLink) mobileLink.classList.add("nav-active");
    } else {
      for (const mobileLink of document.querySelectorAll(".head-mobile-nav a")) {
        if (mobileLink.getAttribute("href") === href) {
          mobileLink.classList.add("nav-active");
        }
      }
    }
  }

  const activeTrigger = document.querySelector(".nav-trigger.nav-active");
  if (activeTrigger) {
    const mobileTrigger = document.querySelector(".mobile-lab-trigger");
    if (mobileTrigger) mobileTrigger.classList.add("nav-active");
  }
}

function syncYearRange() {
  const startYear = 2015;
  const currentYear = new Date().getFullYear();

  const label =
    currentYear > startYear
      ? `${startYear}–${currentYear}`
      : `${startYear}`;

  for (const element of document.querySelectorAll("[data-year-range]")) {
    element.textContent = label;
  }
}

scheduleMoscowTime();
syncFontsNavActive();
syncMobileNavActive();
syncYearRange();

for (const menu of document.querySelectorAll("[data-lab-menu]")) {
  setupLabMenu(menu);
}

for (const menu of mobileMenus) {
  setupMobileMenu(menu);
}

for (const link of disabledNavLinks) {
  link.addEventListener("click", (event) => {
    event.preventDefault();
  });
}

// One visual language for text links. Media and full preview rows keep their own layout.
function formatTextLink(link) {
  // Menus, header and footer retain their quiet navigation style.
  if (!link.closest('main') || link.closest('nav, [role="navigation"], .head-nav, .head-mobile-nav, .cases-row')) return;
  if (link.classList.contains('text-link')) return;
  // Inline prose links stay typographic; directional arrows are reserved for
  // calls to action and navigation controls.
  if (link.matches('.typefeed-link, [data-no-link-arrow], .about-contact a, .home-contact, .tp-back')) return;
  if (link.matches('.skip, .brand, [aria-disabled="true"], [data-disabled-link], .research-row, .tool-card')) return;
  const href = link.getAttribute('href');
  if (!href || href === '#') return;
  link.querySelectorAll('.cases-icon, .cases-row__status-arrow').forEach(node => node.remove());
  if (link.querySelector('img, picture, video, h1, h2, h3, p')) return;
  if (!link.textContent.trim()) return;
  const walker = document.createTreeWalker(link, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    walker.currentNode.textContent = walker.currentNode.textContent.replace(/[←→↗↖↘↙]/g, '');
  }
  // Trim only the outer edges; preserve spacing between nested text spans.
  const texts = [];
  const trimmed = document.createTreeWalker(link, NodeFilter.SHOW_TEXT);
  while (trimmed.nextNode()) texts.push(trimmed.currentNode);
  if (texts.length) {
    texts[0].textContent = texts[0].textContent.trimStart();
    texts[texts.length - 1].textContent = texts[texts.length - 1].textContent.trimEnd();
  }
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.classList.add('text-link__arrow');
  svg.setAttribute('viewBox', '0 0 20 20');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('focusable', 'false');
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  path.setAttribute('d', 'M1 19 19 1M1 1h18v18');
  svg.append(path);
  const icon = document.createElement('span');
  icon.className = 'text-link__icon';
  icon.setAttribute('aria-hidden', 'true');
  icon.append(svg);
  link.append(icon);
  link.classList.add('text-link');
}

function formatTextLinks(root) {
  if (root instanceof HTMLAnchorElement) formatTextLink(root);
  if (root.querySelectorAll) root.querySelectorAll('a[href]').forEach(formatTextLink);
}
formatTextLinks(document);
new MutationObserver(records => {
  for (const record of records) {
    for (const node of record.addedNodes) {
      if (node.nodeType === Node.ELEMENT_NODE) formatTextLinks(node);
    }
  }
}).observe(document.body, {childList: true, subtree: true});

for (const image of document.querySelectorAll("img[data-motion-src]")) {
  const poster = image.getAttribute("src");
  const button = document.createElement("button");
  button.type = "button";
  const playLabel = englishPage ? "Play animation" : "Запустить анимацию";
  const stopLabel = englishPage ? "Stop animation" : "Остановить анимацию";
  button.textContent = playLabel;
  button.addEventListener("click", () => {
    const playing = image.getAttribute("src") === image.dataset.motionSrc;
    image.src = playing ? poster : image.dataset.motionSrc;
    button.textContent = playing ? playLabel : stopLabel;
  });
  const container = image.closest("figure");
  if (container) {
    container.classList.add("case-motion");
    image.after(button);
  }
}
