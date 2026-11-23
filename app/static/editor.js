import { basicSetup } from "codemirror";
import { Compartment, EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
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

const listEl = document.getElementById("slide-list");
const addButton = document.getElementById("add-slide");
const emptyNote = document.getElementById("empty-slides");
const titleField = document.getElementById("slide-title-field");
const languageField = document.getElementById("slide-language-field");
const languageNote = document.getElementById("language-note");
const commentField = document.getElementById("slide-comment-field");
const deckTitleField = document.getElementById("deck-title-field");
const deckDescriptionField = document.getElementById("deck-description-field");
const statusEl = document.getElementById("save-status");
const codeHost = document.getElementById("code-editor");

let slides = JSON.parse(document.getElementById("slides-data").textContent || "[]");
let activeId = slides.length ? slides[0].id : null;
let loadingSlide = false;
let slideTimer = null;
let deckTimer = null;
let pendingSlide = {};
let pendingDeck = {};

// Mappa Shiki -> legacy mode di CodeMirror. I linguaggi non presenti qui
// restano testo semplice in editor; Shiki li colorerà in anteprima/player (M3).
const CODEMIRROR_MODES = {
  python: ["python/python", "python"],
  py: ["python/python", "python"],
  javascript: ["javascript/javascript", "javascript"],
  js: ["javascript/javascript", "javascript"],
  jsx: ["javascript/javascript", "javascript"],
  typescript: ["javascript/javascript", "typescript"],
  ts: ["javascript/javascript", "typescript"],
  tsx: ["javascript/javascript", "typescript"],
  json: ["javascript/javascript", "json"],
  jsonc: ["javascript/javascript", "json"],
  html: ["xml/xml", "html"],
  xml: ["xml/xml", "xml"],
  css: ["css/css", "css"],
  scss: ["css/css", "sCSS"],
  less: ["css/css", "less"],
  bash: ["shell/shell", "shell"],
  sh: ["shell/shell", "shell"],
  shell: ["shell/shell", "shell"],
  sql: ["sql/sql", "standardSQL"],
  java: ["clike/clike", "java"],
  c: ["clike/clike", "c"],
  cpp: ["clike/clike", "cpp"],
  "c++": ["clike/clike", "cpp"],
  csharp: ["clike/clike", "csharp"],
  "c#": ["clike/clike", "csharp"],
  kotlin: ["clike/clike", "kotlin"],
  scala: ["clike/clike", "scala"],
  go: ["go/go", "go"],
  rust: ["rust/rust", "rust"],
  yaml: ["yaml/yaml", "yaml"],
  yml: ["yaml/yaml", "yaml"],
  markdown: ["markdown/markdown", "markdown"],
  md: ["markdown/markdown", "markdown"],
  diff: ["diff/diff", "diff"],
  dockerfile: ["dockerfile/dockerfile", "dockerfile"],
};

const FALLBACK_LANGUAGES = [
  "bash", "c", "cpp", "csharp", "css", "diff", "dockerfile", "go",
  "html", "java", "javascript", "json", "kotlin", "markdown", "php",
  "python", "ruby", "rust", "sql", "typescript", "xml", "yaml",
];

const languageCompartment = new Compartment();
const parserCache = new Map();

function setStatus(kind, message) {
  statusEl.textContent = message;
  statusEl.classList.toggle("is-saving", kind === "saving");
  statusEl.classList.toggle("is-error", kind === "error");
}

async function api(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: {
      "X-CSRFToken": csrfToken,
      ...(options.body ? { "Content-Type": "application/json" } : {}),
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
  { tag: [tags.function(tags.variableName), tags.function(tags.propertyName)], color: "#d2a8ff" },
  { tag: [tags.typeName, tags.className, tags.namespace], color: "#ffa657" },
  { tag: [tags.propertyName, tags.attributeName], color: "#79c0ff" },
  { tag: [tags.operator, tags.punctuation], color: "#c9d1d9" },
  { tag: tags.invalid, color: "#ff7b72" },
]);

const view = new EditorView({
  parent: codeHost,
  state: EditorState.create({
    doc: activeId ? slides.find((slide) => slide.id === activeId).code : "",
    extensions: [
      basicSetup,
      githubDarkTheme,
      syntaxHighlighting(githubDarkHighlight),
      languageCompartment.of([]),
      EditorView.updateListener.of((update) => {
        if (update.docChanged && !loadingSlide && activeId) {
          queueSlideSave({ code: update.state.doc.toString() });
        }
      }),
    ],
  }),
});

function activeSlide() {
  return slides.find((slide) => slide.id === activeId) || null;
}

function renderList() {
  listEl.innerHTML = slides
    .map(
      (slide) => `
        <li class="slide-item${slide.id === activeId ? " is-active" : ""}"
            data-slide-id="${slide.id}" data-position="${slide.position}">
          <span class="slide-handle" aria-hidden="true">⋮⋮</span>
          <button type="button" class="slide-select" data-slide-id="${slide.id}">
            <span class="slide-number">${slide.position}</span>
            <span class="slide-name">${escapeHtml(slide.title || "Senza titolo")}</span>
          </button>
          <button type="button" class="slide-duplicate" data-slide-id="${slide.id}"
                  title="Duplica slide" aria-label="Duplica slide">⧉</button>
          <button type="button" class="slide-delete" data-slide-id="${slide.id}"
                  title="Elimina slide" aria-label="Elimina slide">✕</button>
        </li>`,
    )
    .join("");
  emptyNote.hidden = slides.length > 0;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[char]));
}

function ensureLanguageOption(language) {
  if (![...languageField.options].some((option) => option.value === language)) {
    const option = document.createElement("option");
    option.value = language;
    option.textContent = language;
    languageField.append(option);
  }
}

function showSlide(slideId) {
  const slide = slides.find((item) => item.id === slideId);
  if (!slide) return;
  activeId = slide.id;
  loadingSlide = true;
  titleField.value = slide.title || "";
  commentField.value = slide.comment || "";
  ensureLanguageOption(slide.language || "python");
  languageField.value = slide.language || "python";
  view.dispatch({
    changes: { from: 0, to: view.state.doc.length, insert: slide.code || "" },
  });
  loadingSlide = false;
  renderList();
  applyLanguage(languageField.value);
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

titleField.addEventListener("input", () => queueSlideSave({ title: titleField.value }));
commentField.addEventListener("input", () => queueSlideSave({ comment: commentField.value }));
languageField.addEventListener("change", () => {
  queueSlideSave({ language: languageField.value });
  applyLanguage(languageField.value);
});
deckTitleField.addEventListener("input", () => queueDeckSave({ title: deckTitleField.value }));
deckDescriptionField.addEventListener("input", () =>
  queueDeckSave({ description: deckDescriptionField.value }),
);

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

renderList();
showSlide(activeId);

import("shiki")
  .then(({ bundledLanguages }) => {
    const languages = Object.keys(bundledLanguages).sort();
    languageField.replaceChildren();
    for (const language of languages) {
      const option = document.createElement("option");
      option.value = language;
      option.textContent = language;
      languageField.append(option);
    }
    if (activeId && activeSlide()) ensureLanguageOption(activeSlide().language);
    languageField.value = activeSlide()?.language || "python";
    languageNote.textContent = `${languages.length} linguaggi Shiki disponibili.`;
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
    languageNote.textContent = "Elenco Shiki non disponibile: linguaggi essenziali.";
  });
