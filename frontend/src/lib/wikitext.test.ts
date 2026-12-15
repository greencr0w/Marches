import { describe, expect, it } from "vitest";
import { parseBlocks, parseInline } from "./wikitext";

const ID = "0b9c4c1e-5a62-4c7f-9a59-2f3c1d1c9e01";

describe("wikitext", () => {
  it("parses id links, labels and wanted pages", () => {
    expect(parseInline(`See [[page:${ID}|the inn]] and [[Nowhere]].`)).toEqual([
      { t: "text", v: "See " },
      { t: "ref", kind: "page", id: ID, label: "the inn" },
      { t: "text", v: " and " },
      { t: "wanted", title: "Nowhere", label: null },
      { t: "text", v: "." },
    ]);
  });

  it("keeps markup as text, never HTML", () => {
    expect(parseInline("<script>x</script>")).toEqual([{ t: "text", v: "<script>x</script>" }]);
  });

  it("only allows http(s) links", () => {
    expect(parseInline("[a](javascript:alert(1))")).toEqual([{ t: "text", v: "[a](javascript:alert(1))" }]);
    expect(parseInline("[a](https://x.test)")[0]).toMatchObject({ t: "url", href: "https://x.test" });
  });

  it("parses emphasis", () => {
    expect(parseInline("**bold** and *it*")).toEqual([
      { t: "b", c: [{ t: "text", v: "bold" }] },
      { t: "text", v: " and " },
      { t: "i", c: [{ t: "text", v: "it" }] },
    ]);
  });

  it("parses blocks", () => {
    const b = parseBlocks("# Title\n\nline one\nline two\n\n- a\n- b\n\n1. x\n\n> said\n\n---");
    expect(b.map((x) => x.t)).toEqual(["h", "p", "ul", "ol", "quote", "hr"]);
    expect(b[1]).toMatchObject({ t: "p", lines: [[{ v: "line one" }], [{ v: "line two" }]] });
  });
});
