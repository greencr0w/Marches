import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAction } from "../lib/queries";
import type { WikiPage, WikiTemplate } from "../lib/types";
import { ErrorText } from "./ui";

export const useWikiTemplates = (cid: string, enabled = true) =>
  useQuery({ queryKey: ["wiki-templates", cid], queryFn: () => api.get<WikiTemplate[]>(`/campaigns/${cid}/wiki-templates`), enabled });

/** On a new page: pick a template to fill the form. */
export function TemplatePicker({ cid, onPick }: { cid: string; onPick: (t: WikiTemplate) => void }) {
  const list = useWikiTemplates(cid).data ?? [];
  const own = list.filter((t) => !t.builtin);
  const builtin = list.filter((t) => t.builtin);
  const [chosen, setChosen] = useState("");
  return (
    <label className="flex flex-wrap items-center gap-2 text-sm">
      Start from a template
      <select
        className="input w-64"
        value={chosen}
        onChange={(e) => {
          const t = list.find((x) => x.id === e.target.value);
          if (t) {
            setChosen(t.id);
            onPick(t);
          }
        }}
      >
        <option value="" disabled={!!chosen}>
          Blank page
        </option>
        {own.length > 0 && (
          <optgroup label="This campaign's">
            {own.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </optgroup>
        )}
        <optgroup label="Built in">
          {builtin.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </optgroup>
      </select>
    </label>
  );
}

/** On a page, for DMs: keep its shape (type, facts, text) as a template for new pages. */
export function SaveAsTemplate({ cid, p }: { cid: string; p: WikiPage }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(`${p.title} template`);
  const [keepValues, setKeepValues] = useState(false);
  const save = useAction(
    () =>
      api.post(`/campaigns/${cid}/wiki-templates`, {
        name,
        page_type: p.page_type,
        category: p.category,
        attributes: Object.fromEntries(Object.entries(p.attributes).map(([k, v]) => [k, keepValues ? v : ""])),
        summary: "",
        body: p.edit_body ?? "",
        dm_notes: p.edit_dm_notes ?? "",
      }),
    [["wiki-templates", cid]],
  );
  if (save.isSuccess) return <span className="self-center text-sm text-moss-700">Saved as a template</span>;
  if (!open)
    return (
      <button type="button" className="btn" onClick={() => setOpen(true)}>
        Save as a template
      </button>
    );
  return (
    <span className="flex flex-wrap items-center gap-2 text-sm">
      <input className="input w-56" aria-label="Template name" value={name} onChange={(e) => setName(e.target.value)} />
      <label className="flex items-center gap-1">
        <input type="checkbox" checked={keepValues} onChange={(e) => setKeepValues(e.target.checked)} /> keep the facts' values
      </label>
      <button type="button" className="btn btn-primary" disabled={!name.trim() || save.isPending} onClick={() => save.mutate(undefined)}>
        Save
      </button>
      <ErrorText error={save.error} />
    </span>
  );
}

/** On the wiki index, for DMs: the campaign's own templates. */
export function TemplateList({ cid }: { cid: string }) {
  const own = (useWikiTemplates(cid).data ?? []).filter((t) => !t.builtin);
  const del = useAction((id: string) => api.del(`/wiki-templates/${id}`), [["wiki-templates", cid]]);
  return (
    <details className="text-sm">
      <summary className="cursor-pointer text-ink-500">Page templates ({own.length} of your own, plus built-in ones)</summary>
      <p className="mt-1 text-xs text-ink-500">Pick a template when you start a new page. To make one, open a page and choose “Save as a template”.</p>
      <ul className="mt-1 space-y-1">
        {own.map((t) => (
          <li key={t.id} className="flex items-center gap-2">
            <Link className="underline" to={`/c/${cid}/wiki/new?template=${t.id}`}>
              {t.name}
            </Link>
            <span className="text-xs text-ink-500">{t.page_type}</span>
            <button className="text-xs text-blood-600" onClick={() => window.confirm(`Delete the template ${t.name}?`) && del.mutate(t.id)}>
              Delete
            </button>
          </li>
        ))}
      </ul>
      <ErrorText error={del.error} />
    </details>
  );
}
