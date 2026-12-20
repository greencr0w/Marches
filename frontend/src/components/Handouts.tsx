import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, mediaUrl } from "../lib/api";
import { useAction, useCharacters } from "../lib/queries";
import { fmtDateTime } from "../lib/time";
import type { Campaign, Handout } from "../lib/types";
import { ErrorText } from "./ui";
import WikiText from "./WikiText";

const useHandouts = (cid: string, f: { adventure_id?: string; character_id?: string }) =>
  useQuery({
    queryKey: ["handouts", cid, f],
    queryFn: () => api.get<Handout[]>(`/campaigns/${cid}/handouts?${new URLSearchParams(f as Record<string, string>)}`),
  });

const INV = [["handouts"]];

const WHO: Record<Handout["audience"], string> = { party: "The party", characters: "Chosen characters", everyone: "Everyone" };

function HandoutView({ c, h, showAdventure }: { c: Campaign; h: Handout; showAdventure?: boolean }) {
  const [big, setBig] = useState(false);
  return (
    <article className="space-y-2 rounded border border-ink-700/20 bg-parchment-100 p-3">
      <h3 className="font-display text-lg">{h.title}</h3>
      {h.image_id && (
        <button className="block" onClick={() => setBig(!big)} aria-label={big ? "Smaller picture" : "Bigger picture"}>
          <img src={mediaUrl(h.image_id)} alt="" className={`rounded border border-ink-700/20 ${big ? "max-h-[80vh]" : "max-h-64"}`} />
        </button>
      )}
      {h.body && <WikiText text={h.body} cid={c.id} refs={[]} isDm={false} />}
      <p className="text-xs text-ink-500">
        {h.released_at ? `Given out ${fmtDateTime(h.released_at)}` : "Not given out yet"}
        {h.character_names.length > 0 && ` to ${h.character_names.join(", ")}`}
        {h.audience === "everyone" && " to everyone"}
        {showAdventure && h.adventure_id && (
          <>
            {" · "}
            <Link className="underline" to={`/c/${c.id}/adventures/${h.adventure_id}`}>
              {h.adventure_title}
            </Link>
          </>
        )}
      </p>
    </article>
  );
}

/** Handouts on an adventure page (DMs write and give them out) or a character page. */
export function HandoutsPanel({ c, adventureId, characterId, isDm }: { c: Campaign; adventureId?: string; characterId?: string; isDm: boolean }) {
  const f = adventureId ? { adventure_id: adventureId } : characterId ? { character_id: characterId } : {};
  const list = useHandouts(c.id, f).data ?? [];
  const [editing, setEditing] = useState<Handout | "new" | null>(null);
  if (!isDm && list.length === 0) return null;
  return (
    <section className="card space-y-3">
      <div className="flex items-center gap-2">
        <h2 className="font-display text-lg">Handouts</h2>
        {isDm && adventureId && (
          <button className="btn ml-auto" onClick={() => setEditing("new")}>
            New handout
          </button>
        )}
      </div>
      {isDm && list.length === 0 && !editing && <p className="text-sm text-ink-500">Letters, maps and pictures for the party. Players only see them once you give them out.</p>}
      {editing && <HandoutForm c={c} adventureId={adventureId} h={editing === "new" ? undefined : editing} onDone={() => setEditing(null)} />}
      {list.map((h) =>
        editing !== "new" && editing?.id === h.id ? null : (
          <div key={h.id} className="space-y-1">
            <HandoutView c={c} h={h} showAdventure={!adventureId} />
            {isDm && <DmButtons h={h} onEdit={() => setEditing(h)} />}
          </div>
        ),
      )}
    </section>
  );
}

function DmButtons({ h, onEdit }: { h: Handout; onEdit: () => void }) {
  const release = useAction(() => api.post(`/handouts/${h.id}/release`), INV);
  const del = useAction(() => api.del(`/handouts/${h.id}`), INV);
  return (
    <div className="flex flex-wrap gap-2 text-sm">
      {!h.released_at && (
        <button className="btn btn-primary px-2 py-0.5" disabled={release.isPending} onClick={() => release.mutate(undefined)}>
          Give it out now ({WHO[h.audience].toLowerCase()})
        </button>
      )}
      <button className="btn px-2 py-0.5" onClick={onEdit}>
        Edit
      </button>
      <button className="btn px-2 py-0.5 text-blood-600" onClick={() => window.confirm(`Delete ${h.title}?`) && del.mutate(undefined)}>
        Delete
      </button>
      <ErrorText error={release.error ?? del.error} />
    </div>
  );
}

function HandoutForm({ c, adventureId, h, onDone }: { c: Campaign; adventureId?: string; h?: Handout; onDone: () => void }) {
  const chars = (useCharacters(c.id, { status: "active" }).data ?? []).filter((x) => !x.is_placeholder);
  const [title, setTitle] = useState(h?.title ?? "");
  const [body, setBody] = useState(h?.body ?? "");
  const [image, setImage] = useState<string | null>(h?.image_id ?? null);
  const [audience, setAudience] = useState<Handout["audience"]>(h?.audience ?? (adventureId ? "party" : "characters"));
  const [who, setWho] = useState<string[]>(h?.character_ids ?? []);
  const advId = h ? h.adventure_id : (adventureId ?? null);
  const upload = useAction((file: File) => api.upload<{ id: string }>(`/campaigns/${c.id}/media/handouts`, file), []);
  const save = useAction(
    (release: boolean) => {
      const b = { title, body, image_id: image, adventure_id: advId, audience, character_ids: audience === "characters" ? who : [], release };
      return h ? api.put(`/handouts/${h.id}`, b) : api.post(`/campaigns/${c.id}/handouts`, b);
    },
    INV,
  );
  return (
    <div className="space-y-2 rounded border border-moss-600/40 p-3 text-sm">
      <input className="input w-full" placeholder="Title, e.g. A letter sealed in black wax" value={title} onChange={(e) => setTitle(e.target.value)} />
      <textarea className="input w-full font-serif" rows={5} placeholder="What it says (optional)" value={body} onChange={(e) => setBody(e.target.value)} />
      <div className="flex flex-wrap items-center gap-2">
        {image && <img src={mediaUrl(image)} alt="" className="h-16 rounded border border-ink-700/20" />}
        <label className="btn cursor-pointer">
          {upload.isPending ? "Uploading…" : image ? "Change picture" : "Add a picture"}
          <input
            type="file"
            accept="image/png,image/jpeg,image/webp"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) upload.mutate(file, { onSuccess: (m) => setImage((m as { id: string }).id) });
            }}
          />
        </label>
        {image && (
          <button className="text-xs underline" onClick={() => setImage(null)}>
            Remove picture
          </button>
        )}
      </div>
      <fieldset className="space-y-1">
        <legend className="text-ink-500">Who gets it</legend>
        {(["party", "characters", "everyone"] as const)
          .filter((a) => a !== "party" || advId)
          .map((a) => (
            <label key={a} className="mr-4 inline-flex items-center gap-1">
              <input type="radio" name="audience" checked={audience === a} onChange={() => setAudience(a)} />
              {a === "party" ? "This adventure's party (whoever is confirmed when you give it out)" : WHO[a]}
            </label>
          ))}
        {audience === "characters" && (
          <div className="flex flex-wrap gap-x-4 gap-y-1 pl-5">
            {chars.map((x) => (
              <label key={x.id} className="inline-flex items-center gap-1">
                <input type="checkbox" checked={who.includes(x.id)} onChange={(e) => setWho(e.target.checked ? [...who, x.id] : who.filter((i) => i !== x.id))} />
                {x.name}
              </label>
            ))}
          </div>
        )}
      </fieldset>
      <div className="flex flex-wrap gap-2">
        {!h?.released_at && (
          <button className="btn btn-primary" disabled={!title.trim() || save.isPending} onClick={() => save.mutate(true, { onSuccess: onDone })}>
            Save and give it out
          </button>
        )}
        <button className="btn" disabled={!title.trim() || save.isPending} onClick={() => save.mutate(false, { onSuccess: onDone })}>
          {h?.released_at ? "Save" : "Save for later"}
        </button>
        <button className="btn" onClick={onDone}>
          Cancel
        </button>
      </div>
      <ErrorText error={save.error ?? upload.error} />
    </div>
  );
}
