// Preferenze di lettura del player: applicate prima del primo paint, così
// codice e commento non cambiano dimensione sotto gli occhi del visitatore.
(() => {
  const storageKey = "code-slides-player-prefs";
  const scaleValues = ["80", "90", "100", "110", "125", "150", "175", "200"];
  const widthValues = ["standard", "wide", "full"];
  const defaults = { version: 1, scale: "100", width: "standard" };

  function normalize(value) {
    const source = value && typeof value === "object" ? value : {};
    const scale = scaleValues.includes(String(source.scale))
      ? String(source.scale)
      : defaults.scale;
    const width = widthValues.includes(String(source.width))
      ? String(source.width)
      : defaults.width;
    return { version: 1, scale, width };
  }

  function read() {
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey) || "null");
      return normalize(saved);
    } catch (error) {
      return normalize(null);
    }
  }

  function apply(prefs) {
    const normalized = normalize(prefs);
    document.documentElement.dataset.playerScale = normalized.scale;
    document.documentElement.dataset.playerWidth = normalized.width;
    return normalized;
  }

  function save(prefs) {
    const normalized = normalize(prefs);
    try {
      localStorage.setItem(storageKey, JSON.stringify(normalized));
    } catch (error) {
      // Navigazione privata o storage pieno: le preferenze valgono per la pagina.
    }
    return normalized;
  }

  window.codeSlidesPlayerPrefs = {
    storageKey,
    scaleValues,
    widthValues,
    defaults,
    normalize,
    read,
    apply,
    save,
  };

  apply(read());
})();
