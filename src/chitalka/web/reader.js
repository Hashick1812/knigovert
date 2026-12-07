"use strict";

const $ = (id) => document.getElementById(id);
const scroller = $("scroller");
const bookEl = $("book");

let state = null;      // ответ /api/state
let settings = {};
let blocks = [];       // элементы с data-block по порядку
let chapters = [];     // { id, title, el, link }
let saveTimer = 0;
let lastScroll = 0;

// --- Сервер ---

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), keepalive: true,
  };
  const response = await fetch(path, options);
  if (!response.ok) throw new Error(response.status);
  const type = response.headers.get("Content-Type") || "";
  return type.includes("json") ? response.json() : response.text();
}

// --- Настройки ---

function applySettings() {
  const root = document.documentElement.style;
  root.setProperty("--size", settings.size + "px");
  root.setProperty("--width", settings.width + "em");
  root.setProperty("--spacing", settings.spacing);
  document.body.classList.remove("theme-light", "theme-sepia", "theme-dark");
  document.body.classList.add("theme-" + settings.theme);
  bookEl.classList.toggle("font-sans", settings.font === "sans");
  $("size-value").textContent = settings.size;
  const mark = (attr, value) => document.querySelectorAll(`[${attr}]`).forEach((b) => {
    b.classList.toggle("on", b.getAttribute(attr) === String(value));
  });
  mark("data-font", settings.font);
  mark("data-theme", settings.theme);
  mark("data-width", settings.width);
  mark("data-spacing", settings.spacing);
}

function changeSettings(patch) {
  const anchor = currentBlock();
  Object.assign(settings, patch);
  settings.size = Math.max(12, Math.min(40, Number(settings.size)));
  applySettings();
  if (state && state.book) goToBlock(anchor);
  api("/api/settings", patch).catch(() => {});
}

// --- Положение в книге ---

function blockTop(el) {
  return el.getBoundingClientRect().top - scroller.getBoundingClientRect().top + scroller.scrollTop;
}

function currentBlock() {
  if (!blocks.length) return 0;
  // Первый абзац, нижний край которого ниже верха окна: бинарный поиск по порядку в документе.
  // Запас больше отступа в goToBlock (8 px), иначе место при каждом открытии съезжало бы на абзац назад.
  const top = scroller.getBoundingClientRect().top + 12;
  let lo = 0, hi = blocks.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (blocks[mid].getBoundingClientRect().bottom <= top) lo = mid + 1; else hi = mid;
  }
  return Number(blocks[lo].dataset.block);
}

function percent() {
  const max = scroller.scrollHeight - scroller.clientHeight;
  return max > 0 ? Math.min(100, (scroller.scrollTop / max) * 100) : 100;
}

function goToBlock(index) {
  const el = blocks[Math.max(0, Math.min(index, blocks.length - 1))];
  if (!el || index <= 0) { scroller.scrollTop = 0; return; }
  scroller.scrollTop = blockTop(el) - 8;
}

function savePosition() {
  if (!state || !state.book) return;
  api("/api/pos", { key: state.book.key, block: currentBlock(), percent: percent() }).catch(() => {});
}

function onScroll() {
  const now = scroller.scrollTop;
  if (now > lastScroll + 4 && now > 200) document.body.classList.add("calm");
  else if (now < lastScroll - 4) document.body.classList.remove("calm");
  lastScroll = now;
  updateStatus();
  clearTimeout(saveTimer);
  saveTimer = setTimeout(savePosition, 500);
}

let statusFrame = 0;
function updateStatus() {
  if (statusFrame) return;
  statusFrame = requestAnimationFrame(() => {
    statusFrame = 0;
    $("status-percent").textContent = Math.floor(percent()) + "%";
    const top = scroller.getBoundingClientRect().top + 60;
    let current = null;
    for (const chapter of chapters) {
      if (chapter.el.getBoundingClientRect().top <= top) current = chapter; else break;
    }
    $("status-chapter").textContent = current ? current.title : "";
    for (const chapter of chapters) chapter.link.classList.toggle("current", chapter === current);
  });
}

// --- Книга ---

async function showBook() {
  const book = state.book;
  document.title = book.title;
  $("bar-title").textContent = book.authors ? `${book.authors} · ${book.title}` : book.title;
  bookEl.innerHTML = await api("/api/book");
  bookEl.lang = "ru";
  blocks = Array.from(bookEl.querySelectorAll("[data-block]"));

  const list = $("toc-list");
  list.textContent = "";
  chapters = [];
  for (const item of book.toc) {
    const el = document.getElementById(item.id);
    if (!el) continue;
    const link = document.createElement("a");
    link.href = "#" + item.id;
    link.textContent = item.title;
    link.className = "l" + Math.min(item.level, 4);
    link.addEventListener("click", (event) => {
      event.preventDefault();
      scroller.scrollTop = blockTop(el) - 8;
      if (innerWidth < 900) togglePanel("toc", false);
      scroller.focus();
    });
    list.appendChild(link);
    chapters.push({ id: item.id, title: item.title, el, link });
  }
  chapters.sort((a, b) => blockTop(a.el) - blockTop(b.el));

  $("home").hidden = true;
  bookEl.hidden = false;
  $("status").hidden = false;
  $("btn-toc").hidden = !chapters.length;
  $("btn-settings").hidden = false;
  document.body.classList.add("reading");
  // Шрифты влияют на высоту абзацев: место восстанавливаем, когда они загрузились.
  await document.fonts.ready;
  goToBlock(book.block || 0);
  lastScroll = scroller.scrollTop;
  updateStatus();
  scroller.focus();
}

function showHome() {
  document.title = "Читалка";
  document.body.classList.remove("reading", "calm");
  bookEl.hidden = true;
  $("status").hidden = true;
  $("btn-toc").hidden = true;
  $("btn-settings").hidden = true;
  $("bar-title").textContent = "";
  $("home").hidden = false;
  const error = $("error");
  error.hidden = !state.error;
  error.textContent = state.error || "";
  $("setup").hidden = !state.can_register;
  const list = $("recent");
  list.textContent = "";
  $("recent-head").hidden = !state.recent.length;
  for (const item of state.recent) {
    const li = document.createElement("li");
    const button = document.createElement("button");
    const text = document.createElement("span");
    text.className = "t";
    const title = document.createElement("b");
    title.textContent = item.title;
    const author = document.createElement("span");
    author.textContent = item.authors || "";
    text.append(title, author);
    const done = document.createElement("span");
    done.className = "p";
    done.textContent = Math.floor(item.percent || 0) + "%";
    button.append(text, done);
    button.title = item.path;
    button.addEventListener("click", () => openBook({ path: item.path }));
    li.appendChild(button);
    list.appendChild(li);
  }
}

async function render() {
  state = await api("/api/state");
  settings = state.settings;
  applySettings();
  $("loading").hidden = true;
  if (state.book) {
    await showBook();
    if (state.error) alert(state.error);
  } else {
    showHome();
  }
}

async function openBook(request) {
  savePosition();
  const result = await api("/api/open", request);
  if (result.cancelled) return;
  if (!result.ok) {
    state = await api("/api/state");
    if (state.book) {
      alert(result.error);
    } else {
      state.error = result.error;
      showHome();
    }
    return;
  }
  $("loading").hidden = false;
  bookEl.hidden = true;
  await render();
}

// --- Сноски ---

function showNote(link) {
  const target = document.getElementById(decodeURIComponent(link.hash.slice(1)));
  if (!target) return;
  const pop = $("note-pop");
  pop.innerHTML = target.innerHTML;
  pop.hidden = false;
  const rect = link.getBoundingClientRect();
  const width = pop.offsetWidth, height = pop.offsetHeight;
  let left = Math.min(Math.max(8, rect.left - width / 2), innerWidth - width - 8);
  let top = rect.bottom + 8;
  if (top + height > innerHeight - 8) top = Math.max(8, rect.top - height - 8);
  pop.style.left = left + "px";
  pop.style.top = top + "px";
}

function hideNote() { $("note-pop").hidden = true; }

// --- Панели ---

function togglePanel(name, force) {
  const panel = $(name);
  const show = force === undefined ? panel.hidden : force;
  panel.hidden = !show;
  $(name === "toc" ? "btn-toc" : "btn-settings").classList.toggle("active", show);
  if (show && name === "toc") {
    const current = $("toc-list").querySelector(".current");
    if (current) current.scrollIntoView({ block: "center" });
  }
}

// --- Листание ---

function page(direction) {
  const line = settings.size * settings.spacing;
  scroller.scrollBy({ top: direction * (scroller.clientHeight - line * 2), behavior: "instant" });
}

document.addEventListener("keydown", (event) => {
  if (event.ctrlKey && (event.key === "=" || event.key === "+")) { event.preventDefault(); changeSettings({ size: settings.size + 1 }); return; }
  if (event.ctrlKey && event.key === "-") { event.preventDefault(); changeSettings({ size: settings.size - 1 }); return; }
  if (event.ctrlKey && (event.key === "o" || event.key === "щ")) { event.preventDefault(); openBook({ dialog: true }); return; }
  if (event.key === "Escape") { hideNote(); togglePanel("toc", false); togglePanel("settings", false); return; }
  if (!state || !state.book || event.ctrlKey || event.altKey) return;
  if (event.key === " " || event.key === "PageDown" || event.key === "ArrowRight") {
    event.preventDefault(); page(event.shiftKey ? -1 : 1);
  } else if (event.key === "PageUp" || event.key === "ArrowLeft") {
    event.preventDefault(); page(-1);
  } else if (event.key === "Home" ) {
    event.preventDefault(); scroller.scrollTop = 0;
  } else if (event.key === "End") {
    event.preventDefault(); scroller.scrollTop = scroller.scrollHeight;
  } else if (event.key === "t" || event.key === "е") {
    togglePanel("toc");
  }
});

scroller.addEventListener("wheel", (event) => {
  if (!event.ctrlKey) return;
  event.preventDefault();
  changeSettings({ size: settings.size + (event.deltaY < 0 ? 1 : -1) });
}, { passive: false });

scroller.addEventListener("scroll", () => { hideNote(); onScroll(); }, { passive: true });

document.addEventListener("mousemove", (event) => {
  if (event.clientY < 56) document.body.classList.remove("calm");
});

document.addEventListener("click", (event) => {
  const note = event.target.closest("a.noteref");
  if (note) { event.preventDefault(); event.stopPropagation(); showNote(note); return; }
  const link = event.target.closest("#book a[href^='#']");
  if (link) {
    event.preventDefault();
    const target = document.getElementById(decodeURIComponent(link.hash.slice(1)));
    if (target) scroller.scrollTop = blockTop(target) - 8;
    return;
  }
  if (!event.target.closest("#note-pop")) hideNote();
  if (!event.target.closest("#settings, #btn-settings")) togglePanel("settings", false);
  if (innerWidth < 900 && !event.target.closest("#toc, #btn-toc")) togglePanel("toc", false);
});

$("btn-toc").addEventListener("click", () => togglePanel("toc"));
$("btn-settings").addEventListener("click", () => togglePanel("settings"));
$("btn-open").addEventListener("click", () => openBook({ dialog: true }));
$("setup-btn").addEventListener("click", async () => {
  $("setup-btn").disabled = true;
  const result = await api("/api/register", {});
  const out = $("setup-result");
  out.textContent = result.message;
  out.hidden = false;
  $("setup-btn").hidden = result.ok;
  $("setup-btn").disabled = false;
});
$("home-open").addEventListener("click", () => openBook({ dialog: true }));
$("settings").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const d = button.dataset;
  if (d.act === "size-") changeSettings({ size: settings.size - 1 });
  else if (d.act === "size+") changeSettings({ size: settings.size + 1 });
  else if (d.font) changeSettings({ font: d.font });
  else if (d.theme) changeSettings({ theme: d.theme });
  else if (d.width) changeSettings({ width: Number(d.width) });
  else if (d.spacing) changeSettings({ spacing: Number(d.spacing) });
});

let resizeTimer = 0;
let resizeAnchor = null;
addEventListener("resize", () => {
  if (!state || !state.book) return;
  if (resizeAnchor === null) resizeAnchor = currentBlock();
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => { goToBlock(resizeAnchor); resizeAnchor = null; updateStatus(); }, 120);
});
addEventListener("pagehide", savePosition);
document.addEventListener("visibilitychange", () => { if (document.hidden) savePosition(); });

// Книгу могли передать окну извне (щелчок по файлу, новая загрузка): проверяем раз в секунду.
setInterval(async () => {
  if (!state) return;
  try {
    const { version } = await api("/api/version");
    if (version !== state.version) {
      savePosition();
      $("loading").hidden = false;
      bookEl.hidden = true;
      await render();
    }
  } catch (error) { /* окно закрывается */ }
}, 1000);

render().catch((error) => {
  $("loading").textContent = "Не удалось загрузить: " + error.message;
});
