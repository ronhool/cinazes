import { detectScript } from "./detect.js";

const lookalikes = new Map(
  [..."ABCEHKMOPTXYaceopxy"].map((char, index) => [char, "АВСЕНКМОРТХУасеорху"[index]]),
);

export function cleanText(source, { lineMerge = false, aggressive = false } = {}) {
  let text = source.replace(/\r\n?/g, "\n");
  const stats = { replacements: 0, invisibleRemoved: 0, charactersFixed: 0, artifactsRemoved: 0 };

  function replace(pattern, value, counter = "replacements") {
    text = text.replace(pattern, (match, ...args) => {
      const result = typeof value === "function" ? value(match, ...args) : value;
      if (result !== match) stats[counter] += 1;
      return result;
    });
  }

  replace(/[\u00ad\u200b\u2060\ufeff]/g, "", "invisibleRemoved");
  replace(/(?<!\.)\.{3}(?!\.)/g, "…");
  replace(/[“„"]([^"“”„\n]+)["”]/g, (_, content) => `«${content}»`);
  replace(/(?<=[\p{L}\p{N}»”])[ \t]+[-–][ \t]+(?=[\p{L}\p{N}])/gu, " — ");
  replace(/[ \t]{2,}/g, " ");
  replace(/[a-zа-яё]+/gi, word => {
    if (!/[а-яё]/i.test(word) || [...word].some(char => /[a-z]/i.test(char) && !lookalikes.has(char))) return word;
    return [...word].map(char => {
      if (!lookalikes.has(char)) return char;
      stats.charactersFixed += 1;
      return lookalikes.get(char);
    }).join("");
  });
  if (aggressive) {
    replace(/[ \t]*\ufffd(?=[ \t]*[,!?])/g, "", "artifactsRemoved");
    replace(/\ufffd/g, "", "artifactsRemoved");
    replace(/(?<=\p{L})[ \t]+(?=[,.!?])/gu, "", "artifactsRemoved");
  }
  if (lineMerge) {
    replace(/(?<=\p{L})-[ \t]*\n[ \t]*(?=\p{Ll})/gu, "");
    replace(/(?<=\S)[ \t]*\n[ \t]*(?=\S)/g, " ");
  }
  return { text, stats, script: detectScript(text) };
}
