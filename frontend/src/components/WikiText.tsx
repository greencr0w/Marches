import { Fragment, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { WikiRef } from "../lib/types";
import { type Block, type Inline, parseBlocks } from "../lib/wikitext";

interface Ctx {
  cid: string;
  refs: Map<string, WikiRef>;
  isDm: boolean;
}

function inline(nodes: Inline[], ctx: Ctx): ReactNode {
  return nodes.map((n, i) => {
    switch (n.t) {
      case "text":
        return <Fragment key={i}>{n.v}</Fragment>;
      case "b":
        return <strong key={i}>{inline(n.c, ctx)}</strong>;
      case "i":
        return <em key={i}>{inline(n.c, ctx)}</em>;
      case "url":
        return (
          <a key={i} href={n.href} target="_blank" rel="noopener noreferrer nofollow" className="underline">
            {inline(n.c, ctx)}
          </a>
        );
      case "ref": {
        const ref = ctx.refs.get(`${n.kind}:${n.id}`);
        // A link the reader may not follow (a secret page, a hidden character) shows its text only.
        if (!ref) return <span key={i}>{n.label ?? "…"}</span>;
        const to = n.kind === "page" ? `/c/${ctx.cid}/wiki/${n.id}` : `/c/${ctx.cid}/characters/${n.id}`;
        return (
          <Link key={i} to={to} className="font-medium text-moss-700 underline decoration-moss-600/40 hover:decoration-moss-600">
            {n.label ?? ref.name}
          </Link>
        );
      }
      case "wanted":
        if (!ctx.isDm) return <span key={i}>{n.label ?? n.title}</span>;
        return (
          <Link
            key={i}
            to={`/c/${ctx.cid}/wiki/new?title=${encodeURIComponent(n.title)}`}
            className="text-blood-600 underline decoration-dotted"
            title={`No page called “${n.title}” yet. Click to create it.`}
          >
            {n.label ?? n.title}
          </Link>
        );
    }
  });
}

function block(b: Block, i: number, ctx: Ctx): ReactNode {
  const lines = (ls: Inline[][]) =>
    ls.map((l, j) => (
      <Fragment key={j}>
        {j > 0 && <br />}
        {inline(l, ctx)}
      </Fragment>
    ));
  switch (b.t) {
    case "h": {
      const cls = ["", "text-2xl", "text-xl", "text-lg"][b.level];
      const H = (`h${b.level + 1}` as "h2" | "h3" | "h4");
      return (
        <H key={i} className={`${cls} mt-4 font-semibold`}>
          {inline(b.c, ctx)}
        </H>
      );
    }
    case "p":
      return <p key={i}>{lines(b.lines)}</p>;
    case "ul":
      return (
        <ul key={i} className="list-disc space-y-1 pl-6">
          {b.items.map((it, j) => (
            <li key={j}>{inline(it, ctx)}</li>
          ))}
        </ul>
      );
    case "ol":
      return (
        <ol key={i} className="list-decimal space-y-1 pl-6">
          {b.items.map((it, j) => (
            <li key={j}>{inline(it, ctx)}</li>
          ))}
        </ol>
      );
    case "quote":
      return (
        <blockquote key={i} className="border-l-4 border-ink-700/20 pl-3 italic">
          {lines(b.lines)}
        </blockquote>
      );
    case "hr":
      return <hr key={i} className="border-ink-700/20" />;
  }
}

export default function WikiText({ text, cid, refs, isDm }: { text: string; cid: string; refs: WikiRef[]; isDm: boolean }) {
  const ctx: Ctx = { cid, isDm, refs: new Map(refs.map((r) => [`${r.type}:${r.id}`, r])) };
  return <div className="space-y-3 font-serif leading-relaxed text-ink-900">{parseBlocks(text).map((b, i) => block(b, i, ctx))}</div>;
}
