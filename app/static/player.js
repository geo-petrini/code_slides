// Player pubblico (M4): sola lettura, navigazione manuale, nessun replay automatico.

const player = document.querySelector(".player[data-theme]");
const slides = JSON.parse(document.getElementById("slides-data").textContent);
const deckTheme = player.dataset.theme || "github-dark";

const prefsApi = window.codeSlidesPlayerPrefs;
const fallbackPlayerPrefs = { scale: "100", width: "standard" };
let playerPrefs = prefsApi ? prefsApi.read() : { ...fallbackPlayerPrefs };

const titleEl = document.getElementById("player-slide-title");
const counterEl = document.getElementById("player-counter");
const slideSlider = document.getElementById("player-slide-slider");
const readingScaleField = document.getElementById("player-reading-scale");
const playerWidthField = document.getElementById("player-width");
const codeEl = document.getElementById("player-code");

// Durante l'animazione Magic Move i token sono posizionati in assoluto: il
// contenitore non si adatta da solo. Un clone nascosto con lo stesso stile
// misura il testo di destinazione. Quando si torna a una slide più corta
// manteniamo l'altezza corrente finché il testo vecchio non è uscito: la
// riduzione avviene solo al termine dell'animazione.
const codeMeasure = document.createElement("div");
codeMeasure.className = "player-code player-code-measure";
codeMeasure.setAttribute("aria-hidden", "true");
codeEl.parentElement.append(codeMeasure);

function reserveCodeHeight(snapshot, keepCurrentHeight) {
  codeMeasure.style.width = `${codeEl.getBoundingClientRect().width}px`;
  codeMeasure.textContent = snapshot?.code || "";
  const targetHeight = codeMeasure.getBoundingClientRect().height;
  const currentHeight = codeEl.getBoundingClientRect().height;
  const height = keepCurrentHeight
    ? Math.max(currentHeight, targetHeight)
    : targetHeight;
  codeEl.style.height = `${height}px`;
}
const commentEl = document.getElementById("player-comment");
const prevButton = document.getElementById("player-prev");
const nextButton = document.getElementById("player-next");
const copyButton = document.getElementById("player-copy");
const copyStatus = document.getElementById("player-copy-status");
const assetsEl = document.getElementById("player-assets");
const imageModal = document.getElementById("image-modal");
const imageModalImg = document.getElementById("image-modal-img");
const imageModalClose = document.getElementById("image-modal-close");
const chaptersTab = document.getElementById("chapters-tab");
const chaptersPanel = document.getElementById("chapters-panel");
const chaptersList = document.getElementById("chapters-list");
const chaptersFilter = document.getElementById("chapters-filter");
const chaptersEmpty = document.getElementById("chapters-empty");
const chaptersPin = document.getElementById("chapters-pin");
const chaptersPinIcon = chaptersPin.querySelector("i");
const chaptersClose = document.getElementById("chapters-close");
const chaptersBackdrop = document.getElementById("chapters-backdrop");

const chaptersStorageKey = "code-slides-chapters";
let chaptersOpen = false;
let chaptersPinned = false;
let currentIndex = -1;
let bundledLanguages = null;
let coreApi = null;
let highlighter = null;
let renderer = null;
let previewQueue = Promise.resolve();
let markedLib = null;
let purifyLib = null;

document.body.dataset.theme = deckTheme;

function syncPlayerPrefsControls() {
  if (readingScaleField) readingScaleField.value = playerPrefs.scale;
  if (playerWidthField) playerWidthField.value = playerPrefs.width;
}

function setPlayerPrefs(next) {
  playerPrefs = prefsApi ? prefsApi.normalize(next) : { ...playerPrefs, ...next };
  if (prefsApi) {
    prefsApi.apply(playerPrefs);
    prefsApi.save(playerPrefs);
  } else {
    document.documentElement.dataset.playerScale = playerPrefs.scale;
    document.documentElement.dataset.playerWidth = playerPrefs.width;
  }
  syncPlayerPrefsControls();
}

function currentSlide() {
  return slides[currentIndex] || null;
}

function chapterTitle(slide, index) {
  return (slide.title || "").trim() || `Senza titolo ${index + 1}`;
}

function renderChapters() {
  const query = chaptersFilter.value.trim().toLocaleLowerCase();
  chaptersList.replaceChildren();
  let visible = 0;

  slides.forEach((slide, index) => {
    const label = chapterTitle(slide, index);
    if (query && !`${index + 1} ${label}`.toLocaleLowerCase().includes(query)) return;
    visible += 1;

    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "chapter-link w-100";
    button.dataset.index = String(index);

    const number = document.createElement("span");
    number.className = "chapter-number";
    number.textContent = String(index + 1).padStart(2, "0");
    const title = document.createElement("span");
    title.className = "chapter-title text-truncate";
    title.textContent = label;

    button.append(number, title);
    item.append(button);
    chaptersList.append(item);
  });

  chaptersEmpty.hidden = visible > 0;
  highlightChapter(currentIndex);
}

function highlightChapter(index) {
  let active = null;
  chaptersList.querySelectorAll(".chapter-link").forEach((link) => {
    const isActive = Number(link.dataset.index) === index;
    link.classList.toggle("active", isActive);
    if (isActive) {
      link.setAttribute("aria-current", "true");
      active = link;
    } else {
      link.removeAttribute("aria-current");
    }
  });
  if (chaptersOpen && active) active.scrollIntoView({ block: "nearest" });
}

function pinEffective() {
  return chaptersPinned && window.matchMedia("(min-width: 40.0625rem)").matches;
}

function applyChapterState() {
  const pinned = chaptersOpen && pinEffective();
  document.body.classList.toggle("chapters-open", chaptersOpen);
  document.body.classList.toggle("chapters-pinned", pinned);
  chaptersPanel.hidden = !chaptersOpen;
  chaptersBackdrop.hidden = !chaptersOpen || pinned;
  chaptersTab.setAttribute("aria-expanded", String(chaptersOpen));
  chaptersTab.setAttribute("aria-label", chaptersOpen ? "Nascondi capitoli" : "Mostra capitoli");
  chaptersTab.querySelector(".chapters-tab-chevron").textContent = chaptersOpen ? "‹" : "›";
  chaptersPin.setAttribute("aria-pressed", String(pinned));
  chaptersPin.setAttribute("aria-label", pinned ? "Sgancia il pannello" : "Aggancia il pannello");
  chaptersPin.title = pinned ? "Sgancia il pannello" : "Aggancia il pannello";
  chaptersPinIcon.className = pinned ? "bi bi-pin-angle-fill" : "bi bi-pin";
}

function saveChapterState() {
  try {
    localStorage.setItem(
      chaptersStorageKey,
      JSON.stringify({ open: chaptersOpen, pinned: chaptersPinned }),
    );
  } catch (error) {
    // Navigazione privata o storage pieno: il pannello funziona lo stesso.
  }
}

function loadChapterState() {
  try {
    const saved = JSON.parse(localStorage.getItem(chaptersStorageKey) || "{}");
    chaptersOpen = Boolean(saved.open);
    chaptersPinned = Boolean(saved.pinned);
  } catch (error) {
    chaptersOpen = false;
    chaptersPinned = false;
  }
}

function setChaptersOpen(open) {
  chaptersOpen = open;
  applyChapterState();
  saveChapterState();
  highlightChapter(currentIndex);
}

function slideSnapshot(slide) {
  return { code: slide?.code || "", language: slide?.language || "python" };
}

// Una slide senza codice (solo spazi/newline compresi) mostra solo commento e
// allegati: il riquadro del codice e il tasto Copia codice restano nascosti.
function hasCode(snapshot) {
  return Boolean(snapshot && (snapshot.code || "").trim());
}

function updateCodeVisibility(snapshot) {
  const visible = hasCode(snapshot);
  codeEl.hidden = !visible;
  copyButton.hidden = !visible;
  if (!visible) copyStatus.textContent = "";
}

function assetDisplay(asset) {
  if (asset.display) return asset.display;
  if ((asset.mime || "").startsWith("image/")) return "image";
  if ((asset.mime || "").startsWith("audio/")) return "audio";
  return "file";
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[char]));
}

function renderComment(raw) {
  if (!markedLib || !purifyLib) {
    commentEl.textContent = raw;
    return;
  }
  const html = markedLib.parse(raw, { breaks: true, gfm: true });
  // Stessa sanitizzazione dell'editor: niente attributi e niente link.
  commentEl.innerHTML = purifyLib.sanitize(html, {
    ALLOWED_TAGS: [
      "p", "br", "strong", "em", "del", "code", "pre",
      "ul", "ol", "li", "blockquote", "h1", "h2", "h3",
      "table", "thead", "tbody", "tr", "th", "td",
    ],
    ALLOWED_ATTR: [],
  });
}

async function initMarkdown() {
  try {
    const [markedModule, purifyModule] = await Promise.all([
      import("marked"),
      import("dompurify"),
    ]);
    markedLib = markedModule.marked;
    purifyLib = purifyModule.default;
    renderComment(currentSlide()?.comment || "");
  } catch (error) {
    console.error("Markdown non disponibile", error);
    commentEl.textContent = currentSlide()?.comment || "";
  }
}

async function keyedTokens(snapshot) {
  let language = snapshot.language;
  if (bundledLanguages && !(language in bundledLanguages)) language = "text";
  try {
    if (!highlighter.getLoadedLanguages().includes(language)) {
      await highlighter.loadLanguage(language);
    }
  } catch (error) {
    language = "text";
    if (!highlighter.getLoadedLanguages().includes(language)) {
      await highlighter.loadLanguage(language);
    }
  }
  return coreApi.codeToKeyedTokens(highlighter, snapshot.code, {
    lang: language,
    theme: deckTheme,
  });
}

async function previewChange(from, to, animate) {
  if (!highlighter || !renderer || !to) return;
  if (!hasCode(to)) {
    codeEl.style.removeProperty("height");
    return;
  }
  const fromTokens = await keyedTokens(from || { code: "", language: "python" });
  const toTokens = await keyedTokens(to);
  reserveCodeHeight(to, animate);
  try {
    if (animate) {
      const synced = coreApi.syncTokenKeys(fromTokens, toTokens);
      renderer.replace(synced.from);
      await renderer.render(synced.to);
    } else {
      renderer.replace(toTokens);
    }
  } finally {
    codeEl.style.removeProperty("height");
  }
}

function requestPreview(from, to, animate) {
  const source = from ? { ...from } : null;
  const target = to ? { ...to } : null;
  previewQueue = previewQueue
    .then(() => previewChange(source, target, animate))
    .catch((error) => console.error("Anteprima non disponibile", error));
  return previewQueue;
}

async function initPreview() {
  try {
    const [shikiModule, coreModule, rendererModule] = await Promise.all([
      import("shiki"),
      import("@shikijs/magic-move/core"),
      import("@shikijs/magic-move/renderer"),
    ]);
    bundledLanguages = shikiModule.bundledLanguages;
    coreApi = coreModule;
    highlighter = await shikiModule.createHighlighter({
      themes: ["github-dark", "github-light"],
      langs: ["text"],
    });
    renderer = new rendererModule.MagicMoveRenderer(codeEl, {
      duration: 600,
      delayEnter: 0.3,
      delayLeave: 0.05,
      delayMove: 0.15,
      stagger: 0,
    });
    await requestPreview(null, slideSnapshot(currentSlide()), false);
  } catch (error) {
    console.error("Anteprima non disponibile", error);
    codeEl.textContent = currentSlide()?.code || "Anteprima non disponibile.";
  }
}

function renderAttachments(slide) {
  const assets = [...(slide?.assets || [])].sort((a, b) => a.position - b.position);
  assetsEl.querySelectorAll("audio").forEach((audio) => audio.pause());
  assetsEl.innerHTML = assets
    .map((asset) => {
      const name = escapeHtml(asset.original_name || "allegato");
      const url = escapeHtml(asset.url || "");
      if (assetDisplay(asset) === "image") {
        return `
          <div class="preview-image-wrap">
            <img src="${url}" alt="Immagine della slide: ${name}">
            <button type="button" class="image-zoom" data-asset-url="${url}">Ingrandisci immagine</button>
          </div>`;
      }
      if (assetDisplay(asset) === "audio") {
        return `
          <div class="preview-audio-wrap">
            <audio class="slide-audio" controls preload="none" src="${url}"></audio>
          </div>`;
      }
      return `
        <div class="asset-file">
          <a href="${url}" download="${name}"><i class="bi bi-file-earmark-text" aria-hidden="true"></i> ${name}</a>
        </div>`;
    })
    .join("");
  if (imageModal.open && !assetsEl.querySelector(".image-zoom")) {
    imageModal.close();
  }
}

function showSlide(index, animate = true) {
  if (index < 0 || index >= slides.length) return;
  const previous = currentIndex >= 0 ? slideSnapshot(currentSlide()) : null;
  const slide = slides[index];
  currentIndex = index;

  titleEl.textContent = slide.title || "Senza titolo";
  counterEl.textContent = `${index + 1} / ${slides.length}`;
  slideSlider.value = String(index + 1);
  // Riempimento fino al cursore, come la vecchia progress bar.
  const filled = slides.length > 1 ? (index / (slides.length - 1)) * 100 : 100;
  slideSlider.style.setProperty("--range-fill", `${filled}%`);
  slideSlider.setAttribute(
    "aria-valuetext",
    `Slide ${index + 1} di ${slides.length}: ${slide.title || "Senza titolo"}`,
  );
  prevButton.disabled = index === 0;
  nextButton.disabled = index === slides.length - 1;
  copyStatus.textContent = "";
  highlightChapter(index);

  const snapshot = slideSnapshot(slide);
  updateCodeVisibility(snapshot);
  renderComment(slide.comment || "");
  renderAttachments(slide);
  requestPreview(previous, snapshot, animate);
}

function go(delta) {
  const target = currentIndex + delta;
  if (target < 0 || target >= slides.length) return;
  showSlide(target);
}

async function copyCode() {
  const code = currentSlide()?.code || "";
  try {
    if (!navigator.clipboard) throw new Error("Clipboard non disponibile");
    await navigator.clipboard.writeText(code);
  } catch (error) {
    const helper = document.createElement("textarea");
    helper.value = code;
    helper.setAttribute("readonly", "");
    helper.style.position = "fixed";
    helper.style.opacity = "0";
    document.body.append(helper);
    helper.select();
    document.execCommand("copy");
    helper.remove();
  }
  copyStatus.textContent = "Codice copiato";
}

prevButton.addEventListener("click", () => go(-1));
nextButton.addEventListener("click", () => go(1));
copyButton.addEventListener("click", copyCode);

if (readingScaleField) {
  readingScaleField.addEventListener("change", () => {
    setPlayerPrefs({ ...playerPrefs, scale: readingScaleField.value });
  });
}
if (playerWidthField) {
  playerWidthField.addEventListener("change", () => {
    setPlayerPrefs({ ...playerPrefs, width: playerWidthField.value });
  });
}

// I salti dallo slider sono istantanei: il Magic Move resta riservato ai
// passi singoli fatti con bottoni, frecce o swipe.
slideSlider.addEventListener("input", (event) => {
  const target = Number(event.target.value) - 1;
  if (target === currentIndex) return;
  showSlide(target, false);
});

chaptersTab.addEventListener("click", () => setChaptersOpen(!chaptersOpen));
chaptersClose.addEventListener("click", () => setChaptersOpen(false));
chaptersBackdrop.addEventListener("click", () => setChaptersOpen(false));
chaptersPin.addEventListener("click", () => {
  chaptersPinned = !chaptersPinned;
  applyChapterState();
  saveChapterState();
});
chaptersFilter.addEventListener("input", renderChapters);
chaptersList.addEventListener("click", (event) => {
  const link = event.target.closest(".chapter-link");
  if (!link) return;
  showSlide(Number(link.dataset.index), false);
  if (!pinEffective()) setChaptersOpen(false);
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && chaptersOpen) {
    setChaptersOpen(false);
    return;
  }
  // Nel campo di ricerca le frecce servono a muovere il cursore.
  if (event.target === chaptersFilter) return;
  // Sullo slider le frecce muovono il range nativo, un passo alla volta:
  // gestirle anche qui causerebbe un doppio salto.
  if (event.target === slideSlider) return;
  if (event.key === "ArrowRight") {
    event.preventDefault();
    go(1);
  } else if (event.key === "ArrowLeft") {
    event.preventDefault();
    go(-1);
  }
});

let touchStartX = null;
codeEl.addEventListener("touchstart", (event) => {
  touchStartX = event.changedTouches[0].screenX;
}, { passive: true });
codeEl.addEventListener("touchend", (event) => {
  if (touchStartX === null) return;
  const delta = event.changedTouches[0].screenX - touchStartX;
  touchStartX = null;
  if (Math.abs(delta) < 60) return;
  go(delta < 0 ? 1 : -1);
}, { passive: true });

assetsEl.addEventListener("click", (event) => {
  const zoom = event.target.closest(".image-zoom");
  if (!zoom) return;
  imageModalImg.src = zoom.dataset.assetUrl;
  imageModal.showModal();
});
imageModalClose.addEventListener("click", () => imageModal.close());
imageModal.addEventListener("click", (event) => {
  if (event.target === imageModal) imageModal.close();
});

loadChapterState();
renderChapters();
syncPlayerPrefsControls();
if (slides.length === 0) {
  chaptersOpen = false;
  chaptersTab.disabled = true;
}
applyChapterState();

if (slides.length === 0) {
  codeEl.textContent = "Questo deck non contiene slide.";
  counterEl.textContent = "0 / 0";
  prevButton.disabled = true;
  nextButton.disabled = true;
  copyButton.disabled = true;
  slideSlider.disabled = true;
} else {
  showSlide(0, false);
  await initMarkdown();
  await initPreview();
}
