import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Empty, ErrorText, RoleBadge } from "../components/ui";
import { api } from "../lib/api";
import { useAction, useCampaigns, useMe } from "../lib/queries";
import type { Campaign } from "../lib/types";
import ThemePicker from "../theme/ThemePicker";
import { HexEmblem, InventedScene } from "../art/HexScene";

export default function Campaigns() {
  const me = useMe().data!;
  const campaigns = useCampaigns();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [code, setCode] = useState("");
  const [name, setName] = useState("");

  const join = useAction((c: string) => api.post<Campaign>("/campaigns/join", { code: c }), [["campaigns"]]);
  const create = useAction((n: string) => api.post<Campaign>("/campaigns", { name: n }), [["campaigns"]]);

  const logout = async (everywhere = false) => {
    if (everywhere && !window.confirm("Sign out on every device, including this one?")) return;
    await api.post(`/auth/logout${everywhere ? "?everywhere=true" : ""}`);
    qc.setQueryData(["me"], null);
  };
  useEffect(() => {
    document.title = "Your campaigns · Marches";
  }, []);

  return (
    <div className="mx-auto max-w-3xl space-y-6 p-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex items-center gap-3 text-4xl">
          <HexEmblem icon="compass" className="bg-moss-600 text-parchment-50" />
          Marches
        </h1>
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <span>{me.display_name}</span>
          <ThemePicker />
          <button className="btn" onClick={() => logout()}>
            Sign out
          </button>
          <button className="text-xs underline" onClick={() => logout(true)} title="Also signs out other browsers and phones">
            Sign out everywhere
          </button>
        </div>
      </header>

      <section className="space-y-3">
        <h2 className="text-xl">Your campaigns</h2>
        {campaigns.data?.length === 0 && <Empty>You're not in a campaign yet. Ask your DM for an invite code.</Empty>}
        <ul className="grid gap-4 sm:grid-cols-2">
          {campaigns.data?.map((c) => (
            <li key={c.id}>
              <Link to={`/c/${c.id}`} className="card block h-full overflow-hidden p-0">
                <InventedScene seed={c.id} className="block h-28 w-full border-b border-ink-700/15" />
                <span className="flex items-start justify-between gap-2 p-4">
                  <span className="font-display text-xl leading-tight">{c.name}</span>
                  <RoleBadge role={c.my_role} />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </section>

      <section className="card space-y-2">
        <h2 className="text-xl">Join with an invite code</h2>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            join.mutate(code.trim(), { onSuccess: (c) => nav(`/c/${c.id}`) });
          }}
        >
          <input className="input" value={code} onChange={(e) => setCode(e.target.value)} placeholder="Invite code" />
          <button className="btn btn-primary" disabled={code.trim().length < 4}>
            Join
          </button>
        </form>
        <ErrorText error={join.error} />
      </section>

      {me.has_password && <ChangePassword />}

      {me.is_superuser && (
        <section className="card space-y-2">
          <h2 className="text-xl">New campaign</h2>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              create.mutate(name.trim(), { onSuccess: (c) => nav(`/c/${c.id}`) });
            }}
          >
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Campaign name" />
            <button className="btn btn-primary" disabled={!name.trim()}>
              Create
            </button>
          </form>
          <ErrorText error={create.error} />
        </section>
      )}

      <footer className="text-center text-xs text-ink-500">
        <Link to="/credits" className="underline hover:text-moss-700">
          Art and font credits
        </Link>
      </footer>
    </div>
  );
}

function ChangePassword() {
  const [open, setOpen] = useState(false);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const change = useAction(
    () => api.post("/auth/password", { current_password: current, new_password: next }),
    [],
  );
  if (!open)
    return (
      <button className="btn" onClick={() => setOpen(true)}>
        Change password
      </button>
    );
  return (
    <section className="card space-y-2">
      <h2 className="text-xl">Change password</h2>
      <input className="input" type="password" autoComplete="current-password" placeholder="Current password" value={current} onChange={(e) => setCurrent(e.target.value)} />
      <input className="input" type="password" autoComplete="new-password" placeholder="New password (12+ characters)" value={next} onChange={(e) => setNext(e.target.value)} />
      <div className="flex gap-2">
        <button
          className="btn btn-primary"
          disabled={!current || next.length < 12}
          onClick={() => change.mutate(undefined, { onSuccess: () => setOpen(false) })}
        >
          Save
        </button>
        <button className="btn" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
      <p className="text-xs text-ink-500">Other devices signed in to this account will be signed out.</p>
      <ErrorText error={change.error} />
    </section>
  );
}
