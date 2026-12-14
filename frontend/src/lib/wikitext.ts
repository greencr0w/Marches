/**
 * A small, safe subset of Markdown for wiki pages: headings, lists, quotes, paragraphs, bold,
 * italic, https links and [[wiki links]]. It produces a tree of plain data (never HTML strings),
 * which components render as React elements, so page text can't inject markup.
 */

export type Inline =
  | { t: "text"; v: string }
  | { t: "b"; c: Inline[] }
  | { t: "i"; c: Inline[] }
  | { t: "url"; href: string; c: Inline[] }
  | { t: "ref"; kind: "page" | "character"; id: string; label: string | null }
  | { t: "wanted"; title: string; label: string | null };

export type Block =
  | { t: "h"; level: 1 | 2 | 3; c: Inline[] }
  | { t: "p"; lines: Inline[][] }
  | { t: "ul"; items: Inline[][] }
  | { t: "ol"; items: Inline[][] }
  | { t: "quote"; lines: Inline[][] }
  | { t: "hr" };

const TOKEN = /\[\[([^[\]|\n]{1,200}?)(?:\|([^[\]\n]{0,200}))?\]\]/g;
const ID = /^(page|character):([0-9a-fA-F-]{36})$/;

export function parseInline(s: string): Inline[] {
  const out: Inline[] = [];
  let last = 0;
  for (const m of s.matchAll(TOKEN)) {
    if (m.index! > last) out.push(...emphasis(s.slice(last, m.index)));
    const target = m[1].trim();
    const label = m[2]?.trim() ? m[2].trim() : null;
    const id = target.match(ID);
    if (id) out.push({ t: "ref", kind: id[1] as "page" | "character", id: id[2], label });
    else out.push({ t: "wanted", title: target, label });
    last = m.index! + m[0].length;
  }
  if (last < s.length) out.push(...emphasis(s.slice(last)));
  return out;
}

function emphasis(s: string): Inline[] {
  // Order matters: links first (their text can hold emphasis), then bold, then italic.
  const rules: [RegExp, (m: RegExpMatchArray) => Inline][] = [
    [/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/, (m) => ({ t: "url", href: m[2], c: emphasis(m[1]) })],
    [/\*\*([^*\n]+)\*\*/, (m) => ({ t: "b", c: emphasis(m[1]) })],
    [/(?<![*\w])[*_]([^*_\n]+)[*_](?![*\w])/, (m) => ({ t: "i", c: emphasis(m[1]) })],
  ];
  let best: { idx: number; len: number; node: Inline } | null = null;
  for (const [re, make] of rules) {
    const m = s.match(re);
    if (m && (best === null || m.index! < best.idx)) best = { idx: m.index!, len: m[0].length, node: make(m) };
  }
  if (!best) return s ? [{ t: "text", v: s }] : [];
  const before = s.slice(0, best.idx);
  return [...(before ? [{ t: "text" as const, v: before }] : []), best.node, ...emphasis(s.slice(best.idx + best.len))];
}

export function parseBlocks(src: string): Block[] {
  const blocks: Block[] = [];
  const lines = src.replace(/\r\n?/g, "\n").split("\n");
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
      continue;
    }
    const h = line.match(/^(#{1,3})\s+(.*)$/);
    if (h) {
      blocks.push({ t: "h", level: h[1].length as 1 | 2 | 3, c: parseInline(h[2]) });
      i++;
      continue;
    }
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) {
      blocks.push({ t: "hr" });
      i++;
      continue;
    }
    const take = (re: RegExp) => {
      const items: Inline[][] = [];
      while (i < lines.length && re.test(lines[i])) items.push(parseInline(lines[i++].replace(re, "")));
      return items;
    };
    if (/^\s*[-*]\s+/.test(line)) {
      blocks.push({ t: "ul", items: take(/^\s*[-*]\s+/) });
      continue;
    }
    if (/^\s*\d+[.)]\s+/.test(line)) {
      blocks.push({ t: "ol", items: take(/^\s*\d+[.)]\s+/) });
      continue;
    }
    if (/^>\s?/.test(line)) {
      blocks.push({ t: "quote", lines: take(/^>\s?/) });
      continue;
    }
    const para: Inline[][] = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^(#{1,3}\s|>|\s*[-*]\s+|\s*\d+[.)]\s+|\s*(-{3,}|\*{3,})\s*$)/.test(lines[i])
    )
      para.push(parseInline(lines[i++]));
    blocks.push({ t: "p", lines: para });
  }
  return blocks;
}
