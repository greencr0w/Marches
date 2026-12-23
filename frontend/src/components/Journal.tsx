import { useState } from "react";
import { api } from "../lib/api";
import { Link } from "react-router-dom";
import { fmtDay } from "../lib/time";
import { useAction, useAdventures } from "../lib/queries";
import type { EntryKind, JournalEntry } from "../lib/types";
import WikiText from "./WikiText";
import { ErrorText, KindBadge, StatusBadge } from "./ui";

interface ComposerProps {
  cid: string;
  isDm: boolean;
  entry?: JournalEntry;
  hexIds?: string[];
  adventureId?: string;
  onDone: () => void;
}

export function Composer({ cid, isDm, entry, hexIds = [], adventureId, onDone }: ComposerProps) {
  const [adv, setAdv] = useState(entry ? (entry.adventure_id ?? "") : (adventureId ?? ""));
  const past = useAdventures(cid, { when: "past" });
  const [kind, setKind] = useState<EntryKind>(entry?.kind ?? "recollection");
  const [title, setTitle] = useState(entry?.title ?? "");
  const [body, setBody] = useState(entry?.body ?? "");
  const [date, setDate] = useState(entry?.session_date ?? "");
  const save = useAction(
    (submit: boolean) =>
      entry
        ? api.patch(`/journal/${entry.id}`, { title, body, session_date: date || null, adventure_id: adv || null })
        : api.post(`/campaigns/${cid}/journal`, {
            kind,
            title,
            body,
            session_date: date || null,
            submit,
            hex_ids: hexIds,
            adventure_id: adv || null,
          }),
    [["journal", cid]],
  );
  const go = (submit: boolean) => save.mutate(submit, { onSuccess: onDone });
  const isNote = (entry?.kind ?? kind) === "recollection";

  return (
    <div className="card space-y-2">
      {!entry && isDm && (
        <div className="flex flex-wrap gap-3 text-sm">
          {(
            [
              ["recollection", "My player notes"],
              ["official", "Official recap (canon)"],
              ["dm_private", "DM-only notes"],
            ] as const
          ).map(([k, label]) => (
            <label key={k} className="flex items-center gap-1">
              <input type="radio" checked={kind === k} onChange={() => setKind(k)} /> {label}
            </label>
          ))}
        </div>
      )}
      <div className="flex flex-col gap-2 sm:flex-row">
        <input className="input" placeholder="Title" value={title} onChange={(e) => setTitle(e.target.value)} />
        <input className="input sm:w-44" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
      </div>
      <textarea
        className="input min-h-40 font-serif"
        placeholder={isNote ? "What happened? What did your character learn or suspect?" : "Write the entry…"}
        value={body}
        onChange={(e) => setBody(e.target.value)}
      />
      <label className="flex flex-wrap items-center gap-2 text-sm">
        About the session
        <select className="input w-auto" value={adv} onChange={(e) => setAdv(e.target.value)}>
          <option value="">None</option>
          {entry?.adventure_id && !past.data?.some((a) => a.id === entry.adventure_id) && (
            <option value={entry.adventure_id}>{entry.adventure_title}</option>
          )}
          {past.data
            ?.filter((a) => a.status === "completed")
            .map((a) => (
              <option key={a.id} value={a.id}>
                {a.title}
              </option>
            ))}
        </select>
      </label>
      {hexIds.length > 0 && <p className="text-xs text-ink-500">Linked to the selected hex.</p>}
      {isNote && <p className="text-xs text-ink-500">Player notes are shared with everyone once a DM approves them.</p>}
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={!title.trim() || save.isPending} onClick={() => go(true)}>
          {entry ? "Save" : isNote ? "Submit for review" : "Publish"}
        </button>
        {!entry && (
          <button className="btn" disabled={!title.trim() || save.isPending} onClick={() => go(false)}>
            Save draft
          </button>
        )}
        <button className="btn" onClick={onDone}>
          Cancel
        </button>
      </div>
      <ErrorText error={save.error} />
    </div>
  );
}

export function EntryCard({ e, cid, isDm, isAdmin, myId }: { e: JournalEntry; cid: string; isDm: boolean; isAdmin: boolean; myId: string }) {
  const [editing, setEditing] = useState(false);
  const [note, setNote] = useState("");
  const inv = [["journal", cid]];
  const review = useAction((decision: "approve" | "reject") => api.post(`/journal/${e.id}/review`, { decision, note }), inv);
  const submit = useAction(() => api.post(`/journal/${e.id}/submit`), inv);
  const remove = useAction(() => api.del(`/journal/${e.id}`), inv);

  if (editing) return <Composer cid={cid} isDm={isDm} entry={e} onDone={() => setEditing(false)} />;

  // Mirrors the API: authors delete their unpublished notes, DMs delete DM-written entries, admins anything.
  const canDelete =
    (e.author_id === myId && e.status !== "approved") || (isDm && e.kind !== "recollection") || isAdmin;
  return (
    <article id={e.id} className="card space-y-2 scroll-mt-4">
      <header className="flex flex-wrap items-baseline gap-2">
        <h3 className="text-2xl leading-tight">{e.title}</h3>
        <KindBadge kind={e.kind} status={e.status} />
        <StatusBadge status={e.status} />
        <span className="ml-auto text-xs text-ink-500">
          {e.author_name ?? "Unknown"}
          {e.session_date && ` · session ${fmtDay(e.session_date)}`}
        </span>
      </header>
      {e.adventure_id && (
        <p className="text-sm text-ink-500">
          About{" "}
          <Link className="underline" to={`/c/${cid}/adventures/${e.adventure_id}/summary`}>
            {e.adventure_title}
          </Link>
        </p>
      )}
      {e.body ? <WikiText text={e.body} cid={cid} refs={[]} isDm={false} /> : <p className="text-ink-500 italic">No text.</p>}
      {e.review_note && (
        <p className="rounded bg-parchment-200 px-2 py-1 text-sm">
          <span className="font-semibold">DM note:</span> {e.review_note}
        </p>
      )}
      {e.can_review && (
        <div className="space-y-2 border-t border-ink-700/10 pt-2">
          <input className="input" placeholder="Optional note to the player" value={note} onChange={(ev) => setNote(ev.target.value)} />
          <div className="flex gap-2">
            <button className="btn btn-primary" onClick={() => review.mutate("approve")}>
              Approve as shared record
            </button>
            <button className="btn btn-danger" onClick={() => review.mutate("reject")}>
              Return to player
            </button>
          </div>
          <ErrorText error={review.error} />
        </div>
      )}
      {(e.can_edit || canDelete) && (
        <footer className="flex gap-2 text-sm">
          {e.can_edit && (
            <button className="btn" onClick={() => setEditing(true)}>
              Edit
            </button>
          )}
          {e.status === "draft" && e.can_edit && (
            <button className="btn" onClick={() => submit.mutate(undefined)}>
              Submit
            </button>
          )}
          {canDelete && (
            <button
              className="btn btn-danger ml-auto"
              onClick={() => confirmDelete() && remove.mutate(undefined)}
            >
              Delete
            </button>
          )}
          <ErrorText error={remove.error} />
        </footer>
      )}
    </article>
  );
}

// Kept separate so it is easy to swap for an in-app dialog later.
function confirmDelete() {
  return window.confirm("Delete this entry? This can't be undone.");
}
