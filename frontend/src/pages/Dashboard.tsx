import { Link, useOutletContext } from "react-router-dom";
import { WorldDateLine } from "./WorldCalendarPage";
import { MyNotificationSettings } from "../components/DiscordSettings";
import { CharStatusBadge, Empty, Portrait } from "../components/ui";
import { useAdventures, useCharacters, useJournal, useMe, useMembers } from "../lib/queries";
import { AdventureCard } from "./AdventuresPage";
import { CatchupTeaser } from "./CatchupPages";
import type { Campaign } from "../lib/types";

export default function Dashboard() {
  const c = useOutletContext<Campaign>();
  const me = useMe().data!;
  const isDm = c.my_role !== "player";
  const canon = useJournal(c.id, { kind: "official" });
  const pending = useJournal(c.id, { kind: "recollection", status: "submitted" }, isDm);
  const mine = useJournal(c.id, { kind: "recollection" });
  const members = useMembers(c.id);
  const myChars = useCharacters(c.id, { mine: true });
  const upcoming = useAdventures(c.id, { when: "upcoming" });
  const pendingChars = useCharacters(c.id, { status: "pending" }, isDm);
  const myNotes = mine.data?.filter((e) => e.author_id === me.id) ?? [];

  return (
    <div className="mx-auto grid max-w-5xl gap-4 p-4 md:grid-cols-2">
      <section className="card md:col-span-2">
        <h1 className="text-2xl font-bold">Welcome back, {me.display_name}</h1>
        <WorldDateLine c={c} />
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

      <CatchupTeaser cid={c.id} />

      <section className="card md:col-span-2">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold">Coming up</h2>
          <Link className="btn" to={`/c/${c.id}/adventures`}>
            All adventures
          </Link>
        </div>
        {upcoming.data?.length === 0 && <Empty>No adventures scheduled yet.</Empty>}
        <div className="mt-2 space-y-2">
          {upcoming.data?.slice(0, 3).map((a) => (
            <AdventureCard key={a.id} a={a} cid={c.id} />
          ))}
        </div>
      </section>

      {isDm && (
        <section className="card">
          <h2 className="text-lg font-semibold">DM desk</h2>
          <p className="text-sm text-ink-700">
            {pending.data?.length ?? 0} player note{pending.data?.length === 1 ? "" : "s"} and{" "}
            {pendingChars.data?.length ?? 0} character{pendingChars.data?.length === 1 ? "" : "s"} awaiting review.
          </p>
          <div className="mt-2 flex gap-2">
            <Link className="btn" to={`/c/${c.id}/journal?view=review`}>
              Review notes
            </Link>
            <Link className="btn" to={`/c/${c.id}/characters`}>
              Review characters
            </Link>
          </div>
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

      <section className="card md:col-span-2">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold">Your characters</h2>
          <Link className="btn" to={`/c/${c.id}/characters/new`}>
            New character
          </Link>
        </div>
        {myChars.data?.length === 0 && <Empty>No characters yet.</Empty>}
        <div className="mt-2 flex flex-wrap gap-3">
          {myChars.data?.map((ch) => (
            <Link key={ch.id} to={`/c/${c.id}/characters/${ch.id}`} className="flex items-center gap-2 rounded border border-ink-700/20 px-3 py-2 hover:border-moss-600">
              <Portrait id={ch.portrait_id} name={ch.name} size={36} />
              <span>
                <span className="block font-medium">{ch.name}</span>
                <span className="flex items-center gap-1 text-xs text-ink-500">
                  Lv {ch.level} <CharStatusBadge status={ch.status} />
                </span>
              </span>
            </Link>
          ))}
        </div>
      </section>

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
      <MyNotificationSettings cid={c.id} />
    </div>
  );
}
