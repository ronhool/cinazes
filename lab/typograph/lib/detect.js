export function detectScript(text) {
  const latin = /[a-z]/i.test(text);
  const cyrillic = /[а-яё]/i.test(text);
  if (latin && cyrillic) return "mixed";
  if (latin) return "latin";
  return cyrillic ? "cyrillic" : "unknown";
}

export function scriptLabel(script, language = "ru") {
  if (language === "en") {
    return {mixed: "Latin and Cyrillic", latin: "Latin", cyrillic: "Cyrillic", unknown: "unknown"}[script];
  }
  return {
    mixed: "латиница и кириллица",
    latin: "латиница",
    cyrillic: "кириллица",
    unknown: "не определён",
  }[script];
}
