import { basicSetup } from "codemirror";
import { Compartment, EditorSelection, EditorState, Prec } from "@codemirror/state";
import { EditorView, keymap } from "@codemirror/view";
import {
  HighlightStyle,
  StreamLanguage,
  syntaxHighlighting,
} from "@codemirror/language";
import { tags } from "@lezer/highlight";
import Sortable from "sortablejs";

const root = document.querySelector(".editor[data-deck-id]");
const deckId = Number(root.dataset.deckId);
const csrfToken = root.dataset.csrfToken;
let deckTheme = root.dataset.theme || "github-dark";

const listEl = document.getElementById("slide-list");
const addButton = document.getElementById("add-slide");
const emptyNote = document.getElementById("empty-slides");
const titleField = document.getElementById("slide-title-field");
const languageField = document.getElementById("slide-language-field");
const commentField = document.getElementById("slide-comment-field");
const commentPreview = document.getElementById("comment-preview");
const deckTitleField = document.getElementById("deck-title-field");
const deckDescriptionField = document.getElementById("deck-description-field");
const deckThemeField = document.getElementById("deck-theme-field");
const deckStatusEl = document.getElementById("deck-save-status");
const codeHost = document.getElementById("code-editor");
const previewCodeEl = document.getElementById("preview-code");

// Durante l'animazione Magic Move i token sono posizionati in assoluto: il
// contenitore non si adatta da solo. Un clone nascosto con lo stesso stile
// misura il testo di partenza e di destinazione. Quando si torna a una slide
// più corta manteniamo l'altezza massima finché il testo vecchio non è uscito:
// la riduzione avviene solo al termine dell'animazione.
const previewMeasure = document.createElement("div");
previewMeasure.className = "preview-code preview-code-measure";
previewMeasure.setAttribute("aria-hidden", "true");
previewCodeEl.parentElement.append(previewMeasure);

function reservePreviewHeight(from, to, animate) {
  previewMeasure.style.width = `${previewCodeEl.getBoundingClientRect().width}px`;
  const measure = (snapshot) => {
    previewMeasure.textContent = snapshot?.code || "";
    return previewMeasure.getBoundingClientRect().height;
  };
  const targetHeight = measure(to);
  const height = animate
    ? Math.max(previewCodeEl.getBoundingClientRect().height, measure(from), targetHeight)
    : targetHeight;
  previewCodeEl.style.height = `${height}px`;
}

const previewAssets = document.getElementById("preview-assets");
const imageModal = document.getElementById("image-modal");
const imageModalImg = document.getElementById("image-modal-img");
const imageModalClose = document.getElementById("image-modal-close");
const commentsPane = document.querySelector(".slide-comments");
const editorEl = document.querySelector(".editor");
const loopToggle = document.getElementById("preview-loop");
const assetField = document.getElementById("asset-upload-field");
const assetList = document.getElementById("asset-list");
const assetCount = document.getElementById("asset-count");
const emptyAssets = document.getElementById("empty-assets");
const maxAssets = Number(root.dataset.maxAssets) || 10;

let slides = JSON.parse(document.getElementById("slides-data").textContent || "[]");
let activeId = slides.length ? slides[0].id : null;
let loadingSlide = false;
let slideTimer = null;
let deckTimer = null;
let pendingSlide = {};
let pendingDeck = {};

// Snapshot usati dall'anteprima: transitionFrom è la slide precedente,
// transitionTo quella corrente (con il codice via via modificato).
let transitionFrom = null;
let transitionTo = null;
let previewTimer = null;
let loopTimer = null;
let previewQueue = Promise.resolve();
let highlighter = null;
let coreApi = null;
let renderer = null;
let bundledLanguages = null;
let markedLib = null;
let purifyLib = null;

// Mappa Shiki -> legacy mode di CodeMirror. I percorsi devono essere `mode/<nome>`
// e gli export devono essere quelli reali del pacchetto. I linguaggi non presenti
// qui restano testo semplice in editor; Shiki li colora comunque in anteprima.
const CODEMIRROR_MODES = {
  python: ["mode/python", "python"],
  py: ["mode/python", "python"],
  javascript: ["mode/javascript", "javascript"],
  js: ["mode/javascript", "javascript"],
  jsx: ["mode/javascript", "javascript"],
  typescript: ["mode/javascript", "typescript"],
  ts: ["mode/javascript", "typescript"],
  tsx: ["mode/javascript", "typescript"],
  json: ["mode/javascript", "json"],
  jsonc: ["mode/javascript", "json"],
  html: ["mode/xml", "html"],
  xml: ["mode/xml", "xml"],
  css: ["mode/css", "css"],
  scss: ["mode/css", "sCSS"],
  less: ["mode/css", "less"],
  bash: ["mode/shell", "shell"],
  sh: ["mode/shell", "shell"],
  shell: ["mode/shell", "shell"],
  sql: ["mode/sql", "standardSQL"],
  java: ["mode/clike", "java"],
  c: ["mode/clike", "c"],
  cpp: ["mode/clike", "cpp"],
  "c++": ["mode/clike", "cpp"],
  csharp: ["mode/clike", "csharp"],
  "c#": ["mode/clike", "csharp"],
  kotlin: ["mode/clike", "kotlin"],
  scala: ["mode/clike", "scala"],
  go: ["mode/go", "go"],
  rust: ["mode/rust", "rust"],
  yaml: ["mode/yaml", "yaml"],
  yml: ["mode/yaml", "yaml"],
  diff: ["mode/diff", "diff"],
  dockerfile: ["mode/dockerfile", "dockerFile"],
};

const FALLBACK_LANGUAGES = [
  "bash", "c", "cpp", "csharp", "css", "diff", "dockerfile", "go",
  "html", "java", "javascript", "json", "kotlin", "markdown", "php",
  "python", "ruby", "rust", "sql", "typescript", "xml", "yaml",
];

const languageCompartment = new Compartment();
const themeCompartment = new Compartment();
const parserCache = new Map();

function setStatus(kind, message) {
  deckStatusEl.textContent = message;
  deckStatusEl.classList.toggle("is-saving", kind === "saving");
  deckStatusEl.classList.toggle("is-error", kind === "error");
}

async function api(url, options = {}) {
  const isForm = options.body instanceof FormData;
  const response = await fetch(url, {
    ...options,
    headers: {
      "X-CSRFToken": csrfToken,
      ...(options.body && !isForm ? { "Content-Type": "application/json" } : {}),
      ...(options.headers || {}),
    },
  });
  if (!response.ok) {
    const detail = await response.text().catch(() => "");
    throw new Error(detail || `Errore HTTP ${response.status}`);
  }
  return response.json();
}

async function loadLanguageExtension(language) {
  const spec = CODEMIRROR_MODES[language];
  if (!spec) return [];
  if (!parserCache.has(language)) {
    parserCache.set(
      language,
      import(`@codemirror/legacy-modes/${spec[0]}`)
        .then((module) => {
          const parser =
            module[spec[1]] ||
            Object.values(module).find(
              (value) => value && typeof value.startState === "function",
            );
          return parser ? StreamLanguage.define(parser) : [];
        })
        .catch(() => []),
    );
  }
  return parserCache.get(language);
}

let languageRequest = 0;
async function applyLanguage(language) {
  const requestId = ++languageRequest;
  const extension = await loadLanguageExtension(language);
  if (requestId !== languageRequest) return;
  view.dispatch({ effects: languageCompartment.reconfigure(extension) });
}

const githubDarkTheme = EditorView.theme(
  {
    "&": { backgroundColor: "#0d1117", color: "#c9d1d9", height: "100%" },
    ".cm-content": { caretColor: "#c9d1d9" },
    ".cm-gutters": { backgroundColor: "#0d1117", color: "#6e7681", border: "none" },
    ".cm-activeLine": { backgroundColor: "#161b2280" },
    ".cm-activeLineGutter": { backgroundColor: "#161b2280" },
    ".cm-selectionBackground, &.cm-focused .cm-selectionBackground": {
      backgroundColor: "#264f78",
    },
    "&.cm-focused": { outline: "none" },
  },
  { dark: true },
);

const githubDarkHighlight = HighlightStyle.define([
  { tag: [tags.keyword, tags.modifier, tags.controlKeyword], color: "#ff7b72" },
  { tag: [tags.string, tags.special(tags.string)], color: "#a5d6ff" },
  { tag: [tags.comment, tags.lineComment, tags.blockComment], color: "#8b949e", fontStyle: "italic" },
  { tag: [tags.number, tags.bool, tags.null], color: "#79c0ff" },
  { tag: [tags.function(tags.variableName), tags.function(tags.propertyName),
          tags.definition(tags.variableName), tags.meta], color: "#d2a8ff" },
  { tag: [tags.standard(tags.variableName)], color: "#79c0ff" },
  { tag: [tags.typeName, tags.className, tags.namespace], color: "#ffa657" },
  { tag: [tags.propertyName, tags.attributeName], color: "#79c0ff" },
  { tag: [tags.operator, tags.punctuation], color: "#c9d1d9" },
  { tag: tags.invalid, color: "#ff7b72" },
]);

const githubLightTheme = EditorView.theme(
  {
    "&": { backgroundColor: "#ffffff", color: "#24292f", height: "100%" },
    ".cm-content": { caretColor: "#24292f" },
    ".cm-gutters": { backgroundColor: "#ffffff", color: "#6e7781", border: "none" },
    ".cm-activeLine": { backgroundColor: "#f6f8fa" },
    ".cm-activeLineGutter": { backgroundColor: "#f6f8fa" },
    ".cm-selectionBackground, &.cm-focused .cm-selectionBackground": {
      backgroundColor: "#b6d7ff",
    },
    "&.cm-focused": { outline: "none" },
  },
  { dark: false },
);

const githubLightHighlight = HighlightStyle.define([
  { tag: [tags.keyword, tags.modifier, tags.controlKeyword], color: "#cf222e" },
  { tag: [tags.string, tags.special(tags.string)], color: "#0a3069" },
  { tag: [tags.comment, tags.lineComment, tags.blockComment], color: "#6e7781", fontStyle: "italic" },
  { tag: [tags.number, tags.bool, tags.null], color: "#0550ae" },
  { tag: [tags.function(tags.variableName), tags.function(tags.propertyName),
          tags.definition(tags.variableName), tags.meta], color: "#8250df" },
  { tag: [tags.standard(tags.variableName)], color: "#0550ae" },
  { tag: [tags.typeName, tags.className, tags.namespace], color: "#953800" },
  { tag: [tags.propertyName, tags.attributeName], color: "#0550ae" },
  { tag: [tags.operator, tags.punctuation], color: "#24292f" },
  { tag: tags.invalid, color: "#cf222e" },
]);

function editorTheme(theme) {
  return theme === "github-light"
    ? [githubLightTheme, syntaxHighlighting(githubLightHighlight)]
    : [githubDarkTheme, syntaxHighlighting(githubDarkHighlight)];
}

function applyTheme(theme) {
  deckTheme = theme;
  document.body.dataset.theme = theme;
  root.dataset.theme = theme;
  view.dispatch({ effects: themeCompartment.reconfigure(editorTheme(theme)) });
}

document.body.dataset.theme = deckTheme;

// Tab inserisce sempre 4 spazi (anche con selezione); Shift-Tab ne rimuove fino a 4.
// Viene messo a priorità massima per battere le keymap di basicSetup.
const spacesKeymap = Prec.highest(
  keymap.of([
    {
      key: "Tab",
      run: (view) => {
        view.dispatch(
          view.state.changeByRange((range) => ({
            changes: { from: range.from, to: range.to, insert: "    " },
            range: EditorSelection.cursor(range.from + 4),
          })),
        );
        return true;
      },
    },
    {
      key: "Shift-Tab",
      run: (view) => {
        const changes = [];
        for (const range of view.state.selection.ranges) {
          const line = view.state.doc.lineAt(range.from);
          const spaces = /^ {1,4}/.exec(line.text)?.[0].length || 0;
          if (spaces) changes.push({ from: line.from, to: line.from + spaces, insert: "" });
        }
        if (changes.length) view.dispatch({ changes });
        return true;
      },
    },
  ]),
);

const view = new EditorView({
  parent: codeHost,
  state: EditorState.create({
    doc: activeId ? slides.find((slide) => slide.id === activeId).code : "",
    extensions: [
      spacesKeymap,
      basicSetup,
      themeCompartment.of(editorTheme(deckTheme)),
      languageCompartment.of([]),
      EditorView.updateListener.of((update) => {
        if (update.docChanged && !loadingSlide && activeId) {
          const code = update.state.doc.toString();
          const slide = activeSlide();
          if (slide) slide.code = code;
          transitionTo = { code, language: languageField.value };
          updatePreviewCodeVisibility(transitionTo);
          queueSlideSave({ code });
          resetPreviewTimers();
        }
      }),
    ],
  }),
});

function activeSlide() {
  return slides.find((slide) => slide.id === activeId) || null;
}

function slideSnapshot(slide) {
  if (!slide) return { code: "", language: "python" };
  return { code: slide.code || "", language: slide.language || "python" };
}

// Una slide senza codice (solo spazi/newline compresi) mostra solo commento e
// allegati: il riquadro del codice non deve occupare spazio nell'anteprima.
function hasCode(snapshot) {
  return Boolean(snapshot && (snapshot.code || "").trim());
}

function updatePreviewCodeVisibility(snapshot) {
  previewCodeEl.hidden = !hasCode(snapshot);
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[char]));
}

function biIcon(name) {
  return `<i class="bi bi-${name}" aria-hidden="true"></i>`;
}

function renderList() {
  listEl.innerHTML = slides
    .map(
      (slide) => {
        const hasAssets = (slide.assets || []).length > 0;
        const hasComment = !!(slide.comment || "").trim();
        const badges = [
          hasAssets ? `<span class="badge badge-attach text-bg-secondary" role="img" title="Allegati" aria-label="Allegati">${biIcon("paperclip")}</span>` : "",
          hasComment ? `<span class="badge badge-comment text-bg-secondary" role="img" title="Commento" aria-label="Commento">${biIcon("chat-left-text")}</span>` : "",
        ].join("");
        return `
        <li class="slide-item${slide.id === activeId ? " is-active" : ""}"
            data-slide-id="${slide.id}" data-position="${slide.position}">
          <span class="slide-handle text-secondary" aria-hidden="true">${biIcon("grip-vertical")}</span>
          <button type="button" class="slide-select btn btn-sm btn-link text-start flex-grow-1 min-w-0 p-1"
                  data-slide-id="${slide.id}">
            <span class="slide-number">${slide.position}</span>
            <span class="slide-name">${escapeHtml(slide.title || "Senza titolo")}</span>
            <span class="slide-badges">${badges}</span>
          </button>
          <button type="button" class="slide-duplicate btn btn-sm btn-outline-secondary border-0 p-1"
                  data-slide-id="${slide.id}"
                  title="Duplica slide" aria-label="Duplica slide">${biIcon("copy")}</button>
          <button type="button" class="slide-delete btn btn-sm btn-outline-danger border-0 p-1"
                  data-slide-id="${slide.id}"
                  title="Elimina slide" aria-label="Elimina slide">${biIcon("x-lg")}</button>
        </li>`;
      },
    )
    .join("");
  emptyNote.hidden = slides.length > 0;
}

function ensureLanguageOption(language) {
  if (![...languageField.options].some((option) => option.value === language)) {
    const option = document.createElement("option");
    option.value = language;
    option.textContent = language;
    languageField.append(option);
  }
}

function assetDisplay(asset) {
  if (asset.display) return asset.display;
  if ((asset.mime || "").startsWith("image/")) return "image";
  if ((asset.mime || "").startsWith("audio/")) return "audio";
  return "file";
}

function renderAttachments() {
  const assets = [...(activeSlide()?.assets || [])].sort(
    (a, b) => a.position - b.position,
  );

  assetList.innerHTML = assets
    .map((asset) => {
      const display = assetDisplay(asset);
      const iconName = display === "image" ? "image" : display === "audio" ? "music-note-beamed" : "file-earmark-text";
      const thumb = display === "image"
        ? `<img class="asset-thumb" src="${escapeHtml(asset.url)}" alt="">`
        : "";
      return `
        <li class="asset-item" data-asset-id="${asset.id}">
          <span class="asset-handle" aria-hidden="true">${biIcon("grip-vertical")}</span>
          ${thumb}
          <span class="asset-name" title="${escapeHtml(asset.original_name)}">${biIcon(iconName)} ${escapeHtml(asset.original_name)}</span>
          <button type="button" class="asset-remove btn btn-sm btn-outline-danger border-0 p-1"
                  data-asset-id="${asset.id}"
                  title="Rimuovi allegato" aria-label="Rimuovi ${escapeHtml(asset.original_name)}">${biIcon("x-lg")}</button>
        </li>`;
    })
    .join("");

  assetCount.textContent = `${assets.length} / ${maxAssets}`;
  assetField.disabled = assets.length >= maxAssets;
  assetField.title = assetField.disabled
    ? `Massimo ${maxAssets} allegati per slide`
    : "";
  emptyAssets.hidden = assets.length > 0;

  previewAssets.querySelectorAll("audio").forEach((audio) => audio.pause());
  previewAssets.innerHTML = assets
    .map((asset) => {
      const name = escapeHtml(asset.original_name);
      const url = escapeHtml(asset.url);
      if (assetDisplay(asset) === "image") {
        return `
          <div class="preview-image-wrap">
            <img src="${url}" alt="Immagine della slide: ${name}">
            <button type="button" class="btn btn-sm btn-outline-secondary image-zoom" data-asset-url="${url}">Ingrandisci immagine</button>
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
          <a href="${url}" download="${name}">${biIcon("file-earmark-text")} ${name}</a>
        </div>`;
    })
    .join("");
  if (imageModal.open && !previewAssets.querySelector(".image-zoom")) {
    imageModal.close();
  }
  renderList();
}

function renderComment() {
  const raw = commentField.value || "";
  if (!markedLib || !purifyLib) {
    commentPreview.textContent = raw;
    return;
  }
  const html = markedLib.parse(raw, { breaks: true, gfm: true });
  // Nessun attributo e nessun link: il commento resta testo formattato sicuro.
  commentPreview.innerHTML = purifyLib.sanitize(html, {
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
    renderComment();
  } catch (error) {
    console.error("Markdown non disponibile", error);
    commentPreview.textContent = commentField.value || "";
  }
}

async function keyedTokens(snapshot) {
  const language = bundledLanguages && !(snapshot.language in bundledLanguages)
    ? "text"
    : snapshot.language;
  if (!highlighter.getLoadedLanguages().includes(language)) {
    await highlighter.loadLanguage(language);
  }
  return coreApi.codeToKeyedTokens(highlighter, snapshot.code, {
    lang: language,
    theme: deckTheme,
  });
}

async function previewChange(from, to, animate) {
  if (!highlighter || !renderer || !to) return;
  if (!hasCode(to)) {
    previewCodeEl.style.removeProperty("height");
    return;
  }
  const fromTokens = await keyedTokens(from || { code: "", language: "python" });
  const toTokens = await keyedTokens(to);
  reservePreviewHeight(from, to, animate);
  try {
    if (animate) {
      // Si sincronizzano le chiavi prima di disegnare: i token comuni devono
      // avere la stessa chiave in entrambi gli snapshot per potersi spostare.
      const synced = coreApi.syncTokenKeys(fromTokens, toTokens);
      renderer.replace(synced.from);
      await renderer.render(synced.to);
    } else {
      renderer.replace(toTokens);
    }
  } finally {
    previewCodeEl.style.removeProperty("height");
  }
}

// Le transizioni vengono eseguite una alla volta: chiamate sovrapposte
// (cambio slide, replay, cambio tema) non devono annullarsi a vicenda.
function requestPreview(from, to, animate) {
  const source = from ? { ...from } : null;
  const target = to ? { ...to } : null;
  previewQueue = previewQueue
    .then(() => previewChange(source, target, animate))
    .catch((error) => console.error("Anteprima non disponibile", error));
  return previewQueue;
}

function stopPreviewTimers() {
  clearTimeout(previewTimer);
  clearInterval(loopTimer);
  previewTimer = null;
  loopTimer = null;
}

function startReplay() {
  if (!transitionTo || !hasCode(transitionTo)) return;
  const run = () => requestPreview(transitionFrom, transitionTo, true);
  run();
  if (loopToggle.checked) loopTimer = setInterval(run, 1600);
}

function scheduleReplay() {
  if (!hasCode(transitionTo)) return;
  if (loopToggle.checked) previewTimer = setTimeout(startReplay, 1000);
}

function resetPreviewTimers() {
  stopPreviewTimers();
  updatePreviewCodeVisibility(transitionTo);
  if (!transitionTo || !hasCode(transitionTo)) {
    previewCodeEl.style.removeProperty("height");
    return;
  }
  // Il codice digitato deve comparire subito; il replay arriva dopo 1s solo con Loop.
  requestPreview(null, transitionTo, false);
  scheduleReplay();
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
    renderer = new rendererModule.MagicMoveRenderer(previewCodeEl, {
      duration: 600,
      delayEnter: 0.3,
      delayLeave: 0.05,
      delayMove: 0.15,
      stagger: 0,
    });
    await requestPreview(transitionFrom, transitionTo, false);
  } catch (error) {
    console.error("Anteprima non disponibile", error);
    previewCodeEl.textContent = "Anteprima non disponibile.";
  }
}

function showSlide(slideId) {
  const slide = slides.find((item) => item.id === slideId);
  const previous = slide ? slideSnapshot(activeSlide()) : null;
  activeId = slide ? slide.id : null;
  loadingSlide = true;
  titleField.value = slide?.title || "";
  commentField.value = slide?.comment || "";
  if (slide) ensureLanguageOption(slide.language || "python");
  languageField.value = slide?.language || "python";
  view.dispatch({
    changes: { from: 0, to: view.state.doc.length, insert: slide?.code || "" },
  });
  loadingSlide = false;
  renderList();
  renderComment();
  renderAttachments();
  applyLanguage(languageField.value);

  transitionFrom = previous;
  transitionTo = slideSnapshot(slide);
  updatePreviewCodeVisibility(transitionTo);
  stopPreviewTimers();
  requestPreview(previous, transitionTo, true);
  scheduleReplay();
}

async function selectSlide(slideId) {
  if (slideId === activeId) return;
  await flushSlide();
  showSlide(slideId);
}

function queueSlideSave(fields) {
  Object.assign(pendingSlide, fields);
  setStatus("saving", "Salvataggio…");
  clearTimeout(slideTimer);
  slideTimer = setTimeout(flushSlide, 600);
}

async function flushSlide() {
  clearTimeout(slideTimer);
  const fields = pendingSlide;
  pendingSlide = {};
  const slideId = activeId;
  if (!slideId || !Object.keys(fields).length) return;
  try {
    const updated = await api(`/studio/slides/${slideId}`, {
      method: "PATCH",
      body: JSON.stringify(fields),
    });
    const slide = slides.find((item) => item.id === slideId);
    if (slide) Object.assign(slide, updated);
    setStatus("saved", "Salvato");
  } catch (error) {
    pendingSlide = { ...fields, ...pendingSlide };
    setStatus("error", "Errore di salvataggio");
    console.error(error);
  }
}

function queueDeckSave(fields) {
  Object.assign(pendingDeck, fields);
  setStatus("saving", "Salvataggio…");
  clearTimeout(deckTimer);
  deckTimer = setTimeout(flushDeck, 600);
}

async function flushDeck() {
  clearTimeout(deckTimer);
  const fields = pendingDeck;
  pendingDeck = {};
  if (!Object.keys(fields).length) return;
  try {
    await api(`/studio/decks/${deckId}`, {
      method: "PATCH",
      body: JSON.stringify(fields),
    });
    setStatus("saved", "Salvato");
  } catch (error) {
    pendingDeck = { ...fields, ...pendingDeck };
    setStatus("error", "Errore di salvataggio");
    console.error(error);
  }
}

async function uploadAsset(file) {
  if (!file || !activeId) return false;
  const form = new FormData();
  form.append("file", file);
  try {
    const data = await api(`/studio/slides/${activeId}/assets`, {
      method: "POST",
      body: form,
    });
    slides = data.slides;
    renderAttachments();
    setStatus("saved", "Salvato");
    return true;
  } catch (error) {
    setStatus("error", "Caricamento non riuscito");
    console.error(error);
    return false;
  }
}

async function removeAsset(assetId) {
  if (!activeId) return;
  try {
    const data = await api(`/studio/slides/${activeId}/assets/${assetId}`, {
      method: "DELETE",
    });
    slides = data.slides;
    renderAttachments();
    setStatus("saved", "Salvato");
  } catch (error) {
    setStatus("error", "Rimozione non riuscita");
    console.error(error);
  }
}

async function reorderAssets(ids) {
  if (!activeId) return;
  try {
    const data = await api(`/studio/slides/${activeId}/assets/reorder`, {
      method: "PATCH",
      body: JSON.stringify({ ids }),
    });
    slides = data.slides;
    renderAttachments();
    setStatus("saved", "Salvato");
  } catch (error) {
    setStatus("error", "Riordino non riuscito");
    console.error(error);
    await refreshSlides(activeId);
  }
}

async function refreshSlides(newActiveId) {
  const data = await api(`/studio/decks/${deckId}/slides`);
  slides = data.slides;
  const target = newActiveId || slides[0]?.id || null;
  if (target === activeId) {
    renderList();
    showSlide(target);
  } else {
    activeId = null;
    showSlide(target);
  }
}

titleField.addEventListener("input", () => {
  const slide = activeSlide();
  if (slide) slide.title = titleField.value;
  queueSlideSave({ title: titleField.value });
  renderList();
  resetPreviewTimers();
});
commentField.addEventListener("input", () => {
  const slide = activeSlide();
  if (slide) slide.comment = commentField.value;
  queueSlideSave({ comment: commentField.value });
  renderComment();
  renderList();
  resetPreviewTimers();
});
languageField.addEventListener("change", () => {
  const slide = activeSlide();
  if (slide) slide.language = languageField.value;
  transitionTo = { code: view.state.doc.toString(), language: languageField.value };
  updatePreviewCodeVisibility(transitionTo);
  queueSlideSave({ language: languageField.value });
  applyLanguage(languageField.value);
  resetPreviewTimers();
});
deckTitleField.addEventListener("input", () =>
  queueDeckSave({ title: deckTitleField.value }),
);
deckDescriptionField.addEventListener("input", () =>
  queueDeckSave({ description: deckDescriptionField.value }),
);
deckThemeField.addEventListener("change", () => {
  const theme = deckThemeField.value;
  queueDeckSave({ theme });
  applyTheme(theme);
  stopPreviewTimers();
  requestPreview(transitionTo, transitionTo, false);
  scheduleReplay();
});
loopToggle.addEventListener("change", () => {
  stopPreviewTimers();
  scheduleReplay();
});
assetField.addEventListener("change", async () => {
  const files = [...assetField.files];
  assetField.value = "";
  for (const file of files) {
    if ((activeSlide()?.assets || []).length >= maxAssets) break;
    const uploaded = await uploadAsset(file);
    if (!uploaded) break;
  }
});
assetList.addEventListener("click", (event) => {
  const remove = event.target.closest(".asset-remove");
  if (remove) removeAsset(Number(remove.dataset.assetId));
});
previewAssets.addEventListener("click", (event) => {
  const zoom = event.target.closest(".image-zoom");
  if (!zoom) return;
  imageModalImg.src = zoom.dataset.assetUrl;
  imageModal.showModal();
});
imageModalClose.addEventListener("click", () => imageModal.close());
imageModal.addEventListener("click", (event) => {
  if (event.target === imageModal) imageModal.close();
});

Sortable.create(assetList, {
  handle: ".asset-handle",
  animation: 150,
  onEnd: () => {
    const ids = [...assetList.querySelectorAll(".asset-item")].map((item) =>
      Number(item.dataset.assetId),
    );
    reorderAssets(ids);
  },
});

addButton.addEventListener("click", async () => {
  try {
    await flushSlide();
    const created = await api(`/studio/decks/${deckId}/slides`, { method: "POST" });
    await refreshSlides(created.id);
    setStatus("saved", "Salvato");
  } catch (error) {
    setStatus("error", "Errore di salvataggio");
    console.error(error);
  }
});

listEl.addEventListener("click", async (event) => {
  const select = event.target.closest(".slide-select");
  const duplicate = event.target.closest(".slide-duplicate");
  const remove = event.target.closest(".slide-delete");
  if (select) {
    await selectSlide(Number(select.dataset.slideId));
    return;
  }
  if (duplicate) {
    try {
      await flushSlide();
      const data = await api(`/studio/slides/${duplicate.dataset.slideId}/duplicate`, {
        method: "POST",
      });
      await refreshSlides(data.new_id);
      setStatus("saved", "Salvato");
    } catch (error) {
      setStatus("error", "Errore di salvataggio");
      console.error(error);
    }
    return;
  }
  if (remove) {
    try {
      await flushSlide();
      const data = await api(`/studio/slides/${remove.dataset.slideId}/delete`, {
        method: "POST",
      });
      slides = data.slides;
      const nextId = slides[0]?.id || null;
      activeId = null;
      showSlide(nextId);
      setStatus("saved", "Salvato");
    } catch (error) {
      setStatus("error", "Errore di salvataggio");
      console.error(error);
    }
  }
});

Sortable.create(listEl, {
  handle: ".slide-handle",
  animation: 150,
  onEnd: async () => {
    const ids = [...listEl.querySelectorAll(".slide-item")].map((item) =>
      Number(item.dataset.slideId),
    );
    try {
      await flushSlide();
      const data = await api(`/studio/decks/${deckId}/slides/reorder`, {
        method: "PATCH",
        body: JSON.stringify({ ids }),
      });
      slides = data.slides;
      renderList();
      setStatus("saved", "Salvato");
    } catch (error) {
      setStatus("error", "Errore di salvataggio");
      console.error(error);
      await refreshSlides(activeId);
    }
  },
});

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

// Quattro separatori: slide e anteprima (larghezza), commento (altezza) e
// allegati (larghezza). Tutti si trascinano e rispondono anche alle frecce.
function setupSplitters() {
  const panels = {
    thumb: document.querySelector(".thumbnails"),
    preview: document.querySelector(".preview-pane"),
    assets: document.querySelector(".slide-attachments"),
    comment: commentsPane,
  };
  const config = {
    thumb: { property: "--thumb-width", axis: "width", min: 160, max: 420, sign: 1, key: "ArrowRight", back: "ArrowLeft" },
    preview: { property: "--preview-width", axis: "width", min: 240, max: 560, sign: -1, key: "ArrowLeft", back: "ArrowRight" },
    assets: { property: "--assets-width", axis: "width", min: 180, max: 420, sign: -1, key: "ArrowLeft", back: "ArrowRight" },
    comment: { property: "--comment-height", axis: "height", min: 96, max: null, sign: -1, key: "ArrowUp", back: "ArrowDown" },
  };
  const maximum = (kind) =>
    config[kind].max ?? Math.max(120, editorEl.clientHeight * 0.6);
  const currentSize = (kind) =>
    panels[kind].getBoundingClientRect()[config[kind].axis];
  const applySize = (kind, size) => {
    const { property, min } = config[kind];
    editorEl.style.setProperty(property, `${clamp(size, min, maximum(kind))}px`);
  };

  for (const splitter of document.querySelectorAll(".splitter")) {
    const kind = splitter.dataset.resize;
    const settings = config[kind];
    if (!settings) continue;

    splitter.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      splitter.focus();
      splitter.setPointerCapture(event.pointerId);
      const startPosition = settings.axis === "height" ? event.clientY : event.clientX;
      const startSize = currentSize(kind);
      splitter.classList.add("is-dragging");
      document.body.classList.add("is-resizing");

      const onMove = (moveEvent) => {
        const position = settings.axis === "height" ? moveEvent.clientY : moveEvent.clientX;
        applySize(kind, startSize + (position - startPosition) * settings.sign);
      };
      const onEnd = () => {
        splitter.classList.remove("is-dragging");
        document.body.classList.remove("is-resizing");
        splitter.removeEventListener("pointermove", onMove);
        splitter.removeEventListener("pointerup", onEnd);
        splitter.removeEventListener("pointercancel", onEnd);
      };
      splitter.addEventListener("pointermove", onMove);
      splitter.addEventListener("pointerup", onEnd);
      splitter.addEventListener("pointercancel", onEnd);
    });

    splitter.addEventListener("keydown", (event) => {
      const step = event.shiftKey ? 48 : 16;
      const delta = event.key === settings.key ? step
        : event.key === settings.back ? -step : 0;
      if (!delta) return;
      event.preventDefault();
      applySize(kind, currentSize(kind) + delta);
    });
  }
}

setupSplitters();
deckThemeField.value = deckTheme;
renderList();
showSlide(activeId);
initMarkdown();
initPreview();

import("shiki")
  .then(({ bundledLanguages: languages }) => {
    bundledLanguages = languages;
    const names = Object.keys(languages).sort();
    languageField.replaceChildren();
    for (const language of names) {
      const option = document.createElement("option");
      option.value = language;
      option.textContent = language;
      languageField.append(option);
    }
    if (activeId && activeSlide()) ensureLanguageOption(activeSlide().language);
    languageField.value = activeSlide()?.language || "python";
  })
  .catch(() => {
    languageField.replaceChildren();
    for (const language of FALLBACK_LANGUAGES) {
      const option = document.createElement("option");
      option.value = language;
      option.textContent = language;
      languageField.append(option);
    }
    if (activeId && activeSlide()) ensureLanguageOption(activeSlide().language);
    languageField.value = activeSlide()?.language || "python";
  });
