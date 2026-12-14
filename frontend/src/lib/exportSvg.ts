// Turn the live map <svg> into a standalone picture. The on-screen map is styled by theme
// variables and loads its art from URLs; a downloaded file has neither, so we copy the
// resolved colours onto each element and embed images and fonts as data URLs.

const STYLE_PROPS = [
  "fill",
  "stroke",
  "opacity",
  "fill-opacity",
  "stroke-opacity",
  "font-family",
  "font-size",
  "font-style",
  "font-weight",
] as const;

/** Largest picture we try to draw: browsers refuse canvases much past this. */
export const MAX_SIDE = 8192;
export const MAX_PIXELS = 48_000_000;

/** Pixel size for a picture of a w x h box drawn at `scale`, shrunk to fit the canvas limits. */
export function fitSize(w: number, h: number, scale: number): { width: number; height: number } {
  let s = scale;
  s = Math.min(s, MAX_SIDE / w, MAX_SIDE / h, Math.sqrt(MAX_PIXELS / (w * h)));
  return { width: Math.max(1, Math.round(w * s)), height: Math.max(1, Math.round(h * s)) };
}

/** A filename-safe version of a map name. */
export function fileStem(name: string): string {
  const s = name
    .normalize("NFKD")
    .replace(/[^\w\s-]/g, "")
    .trim()
    .replace(/\s+/g, "-")
    .toLowerCase();
  return s || "map";
}

async function toDataUrl(url: string): Promise<string | null> {
  if (url.startsWith("data:")) return url;
  try {
    const res = await fetch(url, { credentials: "same-origin" });
    if (!res.ok) return null;
    const blob = await res.blob();
    return await new Promise((resolve) => {
      const r = new FileReader();
      r.onload = () => resolve(r.result as string);
      r.onerror = () => resolve(null);
      r.readAsDataURL(blob);
    });
  } catch {
    return null;
  }
}

/** @font-face rules for the families the picture uses, with their files embedded. */
async function fontFaces(families: Set<string>): Promise<string> {
  const out: string[] = [];
  for (const sheet of Array.from(document.styleSheets)) {
    let rules: CSSRuleList;
    try {
      rules = sheet.cssRules;
    } catch {
      continue; // a cross-origin sheet we may not read
    }
    for (const rule of Array.from(rules)) {
      if (!(rule instanceof CSSFontFaceRule)) continue;
      const fam = rule.style.getPropertyValue("font-family").replace(/["']/g, "").trim();
      if (!families.has(fam)) continue;
      // Latin subset is enough for map labels and keeps the file small.
      const range = rule.style.getPropertyValue("unicode-range");
      if (range && !/U\+0(000)?-0?0?FF/i.test(range)) continue;
      const src = rule.style.getPropertyValue("src");
      const m = src.match(/url\(["']?([^"')]+\.woff2)["']?\)/) ?? src.match(/url\(["']?([^"')]+)["']?\)/);
      if (!m) continue;
      const data = await toDataUrl(new URL(m[1], sheet.href ?? location.href).href);
      if (!data) continue;
      out.push(
        `@font-face{font-family:"${fam}";font-style:${rule.style.getPropertyValue("font-style") || "normal"};` +
          `font-weight:${rule.style.getPropertyValue("font-weight") || "400"};src:url(${data})}`,
      );
    }
  }
  return out.join("");
}

/**
 * A self-contained copy of `svg` cropped to `box` (in SVG units), as SVG markup.
 * Elements inside <symbol> keep inheriting colour from the <use> that draws them.
 */
export async function standaloneSvg(
  svg: SVGSVGElement,
  box: { x: number; y: number; w: number; h: number },
  size: { width: number; height: number },
  title: string,
): Promise<string> {
  const clone = svg.cloneNode(true) as SVGSVGElement;
  const src = [svg, ...Array.from(svg.querySelectorAll("*"))] as Element[];
  const dst = [clone, ...Array.from(clone.querySelectorAll("*"))] as Element[];
  const families = new Set<string>();
  src.forEach((el, i) => {
    const copy = dst[i];
    copy.removeAttribute("class");
    if (el.closest("symbol")) return;
    if (!(el.getAttribute("style") || el.getAttribute("class") || el.tagName === "text")) return;
    const cs = getComputedStyle(el);
    const style: string[] = [];
    for (const p of STYLE_PROPS) {
      const v = cs.getPropertyValue(p);
      if (v) style.push(`${p}:${v}`);
    }
    if (el.tagName === "text") cs.fontFamily.split(",").forEach((f) => families.add(f.replace(/["']/g, "").trim()));
    copy.setAttribute("style", style.join(";"));
  });

  // Images (paper grain, uploaded tile art) as data URLs, fetched once each.
  const cache = new Map<string, Promise<string | null>>();
  await Promise.all(
    Array.from(clone.querySelectorAll("image")).map(async (img) => {
      const href = img.getAttribute("href") ?? img.getAttribute("xlink:href");
      if (!href) return;
      const abs = new URL(href, location.href).href;
      if (!cache.has(abs)) cache.set(abs, toDataUrl(abs));
      const data = await cache.get(abs)!;
      if (data) img.setAttribute("href", data);
      else img.remove();
    }),
  );

  for (const a of ["tabindex", "role", "aria-label", "aria-describedby"]) clone.removeAttribute(a);
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  clone.setAttribute("viewBox", `${box.x} ${box.y} ${box.w} ${box.h}`);
  clone.setAttribute("width", String(size.width));
  clone.setAttribute("height", String(size.height));
  clone.removeAttribute("style");

  const ns = "http://www.w3.org/2000/svg";
  const titleEl = document.createElementNS(ns, "title");
  titleEl.textContent = title;
  const bg = document.createElementNS(ns, "rect");
  for (const [k, v] of Object.entries({ x: box.x, y: box.y, width: box.w, height: box.h }))
    bg.setAttribute(k, String(v));
  bg.setAttribute("fill", getComputedStyle(svg).backgroundColor || "#f4ecd8");
  const defs = clone.querySelector("defs");
  (defs ?? clone.firstChild)?.after(bg);
  clone.prepend(titleEl);
  const css = await fontFaces(families);
  if (css) {
    const style = document.createElementNS(ns, "style");
    style.textContent = css;
    clone.prepend(style);
  }
  return new XMLSerializer().serializeToString(clone);
}

/** Draw SVG markup to a PNG. */
export async function svgToPng(markup: string, size: { width: number; height: number }): Promise<Blob> {
  const url = URL.createObjectURL(new Blob([markup], { type: "image/svg+xml" }));
  try {
    const img = new Image();
    img.decoding = "async";
    img.src = url;
    await img.decode();
    const canvas = document.createElement("canvas");
    canvas.width = size.width;
    canvas.height = size.height;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("This browser can't draw the picture");
    ctx.drawImage(img, 0, 0, size.width, size.height);
    return await new Promise((resolve, reject) =>
      canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("The picture is too large to save"))), "image/png"),
    );
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function download(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
