import { Link, useOutletContext } from "react-router-dom";
import { WorldDateLine } from "./WorldCalendarPage";
import { MyNotificationSettings } from "../components/DiscordSettings";
import { GameIconSvg } from "../art/MapArt";
import { WorldScene } from "../art/HexScene";
import type { GameIcon } from "../art/gameIcons.generated";
import { CharStatusBadge, Empty, Portrait, StatusBadge } from "../components/ui";
import { useAdventures, useCharacters, useJournal, useMe, useMembers } from "../lib/queries";
import { AdventureCard } from "../components/AdventureCard";
import { CatchupTeaser } from "./CatchupPages";
import { fmtDay } from "../lib/time";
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

  const waiting = (pending.data?.length ?? 0) + (pendingChars.data?.length ?? 0);

  return (
    <div className="page">
      <section className="card relative isolate overflow-hidden p-0">
        <WorldScene cid={c.id} className="hero-fade block h-36 w-full md:absolute md:inset-y-0 md:right-0 md:-z-10 md:h-full md:w-3/5" />
        <div className="space-y-3 p-5 md:max-w-[52%] md:py-10 md:pl-8">
          <div>
            <p className="text-ink-700">Welcome back, {me.display_name}</p>
            <h1 className="text-4xl leading-tight lg:text-5xl">{c.name}</h1>
          </div>
          {c.description && <p className="whitespace-pre-line text-ink-700">{c.description}</p>}
          <WorldDateLine c={c} />
          <div className="flex flex-wrap gap-2 pt-1">
            <Link className="btn btn-primary" to={`/c/${c.id}/map`}>
              <GameIconSvg name="treasure-map" className="h-4 w-4" />
              Open the world map
            </Link>
            <Link className="btn" to={`/c/${c.id}/journal?compose=1`}>
              <GameIconSvg name="quill-ink" className="h-4 w-4" />
              Write session notes
            </Link>
          </div>
        </div>
      </section>

      <div className="grid items-start gap-x-6 gap-y-7 lg:grid-cols-3">
        <CatchupTeaser cid={c.id} />

        <section className="space-y-3 lg:col-span-2">
          <Heading title="Coming up" to={`/c/${c.id}/adventures`} link="All adventures" />
          {upcoming.data?.length === 0 && (
            <div className="card">
              <Empty icon="crossed-swords">{isDm ? "Nothing on the board. Post an adventure and the players will see it here." : "No adventures scheduled yet."}</Empty>
            </div>
          )}
          {upcoming.data?.slice(0, 3).map((a) => (
            <AdventureCard key={a.id} a={a} cid={c.id} />
          ))}
        </section>

        <div className="space-y-7">
          {isDm && (
            <section className="space-y-3">
              <Heading title="DM desk" />
              <div className="card space-y-1 p-2">
                <DeskLink to={`/c/${c.id}/journal?view=review`} icon="quill-ink" text="Player notes to review" n={pending.data?.length ?? 0} />
                <DeskLink to={`/c/${c.id}/characters`} icon="three-friends" text="Characters to approve" n={pendingChars.data?.length ?? 0} />
                {waiting === 0 && <p className="px-2 pb-1 text-sm text-ink-500">Nothing is waiting on you.</p>}
              </div>
            </section>
          )}

          <section className="space-y-3">
            <Heading title="Your characters" to={`/c/${c.id}/characters/new`} link="New character" />
            {myChars.data?.length === 0 && (
              <p className="text-sm text-ink-700">{isDm ? "You aren't playing anyone here." : "Make a character to sign up for adventures."}</p>
            )}
            {myChars.data?.map((ch) => (
              <Link key={ch.id} to={`/c/${c.id}/characters/${ch.id}`} className="card flex items-center gap-3 p-3">
                <Portrait id={ch.portrait_id} name={ch.name} cls={ch.char_class} size={52} />
                <span className="min-w-0">
                  <span className="block truncate font-display text-lg leading-tight">{ch.name}</span>
                  <span className="flex flex-wrap items-center gap-1.5 text-sm text-ink-700">
                    Level {ch.level} {ch.char_class}
                    {ch.status !== "active" && <CharStatusBadge status={ch.status} />}
                  </span>
                </span>
              </Link>
            ))}
          </section>

          <section className="space-y-3">
            <Heading title="Latest from the chronicle" />
            {canon.data?.length === 0 && <p className="text-sm text-ink-700">No official recaps yet.</p>}
            <ul className="divide-y divide-ink-700/15">
              {canon.data?.slice(0, 5).map((e) => (
                <li key={e.id}>
                  <Link to={`/c/${c.id}/journal#${e.id}`} className="block py-2 hover:text-moss-700">
                    <span className="block font-display text-lg leading-tight">{e.title}</span>
                    {e.session_date && <span className="text-sm text-ink-500">{fmtDay(e.session_date)}</span>}
                  </Link>
                </li>
              ))}
            </ul>
          </section>

          {myNotes.length > 0 && (
            <section className="space-y-3">
              <Heading title="Your notes" to={`/c/${c.id}/journal?view=mine`} link="All notes" />
              <ul className="divide-y divide-ink-700/15 text-sm">
                {myNotes.slice(0, 5).map((e) => (
                  <li key={e.id} className="flex items-center gap-2 py-2">
                    <span className="min-w-0 flex-1 truncate">{e.title}</span>
                    <StatusBadge status={e.status} />
                  </li>
                ))}
              </ul>
            </section>
          )}

          {c.my_role === "admin" && (
            <section className="space-y-2">
              <Heading title="Administration" to={`/c/${c.id}/members`} link="Manage members" />
              <p className="text-sm text-ink-700">
                {members.data?.length ?? 0} members. Invite code: <code className="rounded bg-parchment-200 px-1.5 py-0.5 font-mono">{c.join_code}</code>
              </p>
            </section>
          )}

          <MyNotificationSettings cid={c.id} />
        </div>
      </div>
    </div>
  );
}

function Heading({ title, to, link }: { title: string; to?: string; link?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <h2 className="text-xl">{title}</h2>
      {to && (
        <Link className="shrink-0 text-sm font-medium text-moss-700 underline" to={to}>
          {link}
        </Link>
      )}
    </div>
  );
}

function DeskLink({ to, icon, text, n }: { to: string; icon: GameIcon; text: string; n: number }) {
  return (
    <Link to={to} className="nav-link">
      <GameIconSvg name={icon} className="h-5 w-5 shrink-0" />
      <span className="flex-1">{text}</span>
      <span className={`badge tabular-nums ${n ? "badge-warn" : "badge-plain"}`}>{n}</span>
    </Link>
  );
}
