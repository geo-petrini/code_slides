// Player pubblico (M4): sola lettura, navigazione manuale, nessun replay automatico.

const player = document.querySelector(".player[data-theme]");
const slides = JSON.parse(document.getElementById("slides-data").textContent);
const deckTheme = player.dataset.theme || "github-dark";

const titleEl = document.getElementById("player-slide-title");
const counterEl = document.getElementById("player-counter");
const slideSlider = document.getElementById("player-slide-slider");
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

let currentIndex = -1;
let bundledLanguages = null;
let coreApi = null;
let highlighter = null;
let renderer = null;
let previewQueue = Promise.resolve();
let markedLib = null;
let purifyLib = null;

document.body.dataset.theme = deckTheme;

function currentSlide() {
  return slides[currentIndex] || null;
}

function slideSnapshot(slide) {
  return { code: slide?.code || "", language: slide?.language || "python" };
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
          <a href="${url}" download="${name}">📄 ${name}</a>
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

  renderComment(slide.comment || "");
  renderAttachments(slide);
  requestPreview(previous, slideSnapshot(slide), animate);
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

// I salti dallo slider sono istantanei: il Magic Move resta riservato ai
// passi singoli fatti con bottoni, frecce o swipe.
slideSlider.addEventListener("input", (event) => {
  const target = Number(event.target.value) - 1;
  if (target === currentIndex) return;
  showSlide(target, false);
});

document.addEventListener("keydown", (event) => {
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
