import { Link, useOutletContext } from "react-router-dom";
import { Empty } from "../components/ui";
import { useJournal, useMe, useMembers } from "../lib/queries";
import type { Campaign } from "../lib/types";

export default function Dashboard() {
  const c = useOutletContext<Campaign>();
  const me = useMe().data!;
  const isDm = c.my_role !== "player";
  const canon = useJournal(c.id, { kind: "official" });
  const pending = useJournal(c.id, { kind: "recollection", status: "submitted" }, isDm);
  const mine = useJournal(c.id, { kind: "recollection" });
  const members = useMembers(c.id);
  const myNotes = mine.data?.filter((e) => e.author_id === me.id) ?? [];

  return (
    <div className="mx-auto grid max-w-5xl gap-4 p-4 md:grid-cols-2">
      <section className="card md:col-span-2">
        <h1 className="text-2xl font-bold">Welcome back, {me.display_name}</h1>
        {c.description && <p className="mt-1 whitespace-pre-line text-ink-700">{c.description}</p>}
        <div className="mt-3 flex flex-wrap gap-2">
          <Link className="btn btn-primary" to={`/c/${c.id}/map`}>
            Open the world map
          </Link>
          <Link className="btn" to={`/c/${c.id}/journal?compose=1`}>
            Write session notes
          </Link>
        </div>
      </section>

      {isDm && (
        <section className="card">
          <h2 className="text-lg font-semibold">DM desk</h2>
          <p className="text-sm text-ink-700">
            {pending.data?.length ?? 0} player note{pending.data?.length === 1 ? "" : "s"} awaiting review.
          </p>
          <Link className="btn mt-2" to={`/c/${c.id}/journal?view=review`}>
            Review notes
          </Link>
        </section>
      )}

      {c.my_role === "admin" && (
        <section className="card">
          <h2 className="text-lg font-semibold">Administration</h2>
          <p className="text-sm text-ink-700">
            {members.data?.length ?? 0} members. Invite code: <code className="font-mono">{c.join_code}</code>
          </p>
          <Link className="btn mt-2" to={`/c/${c.id}/members`}>
            Manage members
          </Link>
        </section>
      )}

      <section className="card">
        <h2 className="text-lg font-semibold">Latest from the chronicle</h2>
        {canon.data?.length === 0 && <Empty>No official recaps yet.</Empty>}
        <ul className="mt-2 space-y-1">
          {canon.data?.slice(0, 5).map((e) => (
            <li key={e.id} className="text-sm">
              <Link to={`/c/${c.id}/journal#${e.id}`} className="font-medium hover:text-moss-700">
                {e.title}
              </Link>
              {e.session_date && <span className="text-ink-500"> · {e.session_date}</span>}
            </li>
          ))}
        </ul>
      </section>

      <section className="card">
        <h2 className="text-lg font-semibold">Your notes</h2>
        {myNotes.length === 0 && <Empty>You haven't written any notes yet.</Empty>}
        <ul className="mt-2 space-y-1 text-sm">
          {myNotes.slice(0, 5).map((e) => (
            <li key={e.id}>
              {e.title} <span className="text-ink-500">· {e.status === "submitted" ? "awaiting review" : e.status}</span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
