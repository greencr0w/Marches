import { HexEmblem } from "../art/HexScene";
import { useOutletContext } from "react-router-dom";
import { AdventureFieldEditor } from "../components/AdventureFields";
import { ApiKeys } from "../components/ApiKeys";
import { AttributeEditor, CampaignSettings } from "../components/CampaignSettings";
import { ImportPanel } from "../components/ImportPanel";
import { DiscordSettings } from "../components/DiscordSettings";
import { DeleteCampaign } from "../components/DeleteCampaign";
import { CurrencyEditor } from "../components/Ledger";
import { ErrorText, RoleBadge, PageHeader } from "../components/ui";
import { api } from "../lib/api";
import { useAction, useAudit, useMembers } from "../lib/queries";
import type { Campaign, Role } from "../lib/types";

export default function MembersPage() {
  const c = useOutletContext<Campaign>();
  const isAdmin = c.my_role === "admin";
  const members = useMembers(c.id);
  const audit = useAudit(c.id, isAdmin);
  const names = new Map(members.data?.map((m) => [m.user_id, m.display_name]));

  const setRole = useAction(
    ({ uid, role }: { uid: string; role: Role }) => api.patch(`/campaigns/${c.id}/members/${uid}`, { role }),
    [["members", c.id], ["audit", c.id]],
  );
  const rotate = useAction(() => api.post(`/campaigns/${c.id}/join-code`), [["campaign", c.id]]);

  return (
    <div className="page">
      <PageHeader icon="conversation" title={isAdmin ? "Administration" : "Members"}>
        {isAdmin ? "Who is in the campaign, and how it runs." : "Who is at the table."}
      </PageHeader>
      {isAdmin && (
        <section className="card flex flex-wrap items-center gap-3">
          <span className="text-sm">
            Invite code: <code className="rounded bg-parchment-200 px-2 py-1 font-mono">{c.join_code}</code>
          </span>
          <button className="btn" onClick={() => rotate.mutate(undefined)}>
            Replace code
          </button>
          <span className="text-xs text-ink-500">Replacing it stops the old code working.</span>
        </section>
      )}

      <section className="card">
        <h2 className="mb-2 text-xl">Members</h2>
        <ul className="divide-y divide-ink-700/10">
          {members.data?.map((m) => (
            <li key={m.user_id} className="flex items-center gap-3 py-2">
              {m.avatar_url ? (
                <img src={m.avatar_url} alt="" className="h-8 w-8 rounded-full" />
              ) : (
                <HexEmblem icon="person" size={32} className="bg-parchment-300 text-ink-700" />
              )}
              <span className="flex-1 font-medium">{m.display_name}</span>
              {isAdmin ? (
                <select
                  className="input w-28"
                  value={m.role}
                  onChange={(e) => setRole.mutate({ uid: m.user_id, role: e.target.value as Role })}
                >
                  <option value="player">Player</option>
                  <option value="dm">DM</option>
                  <option value="admin">Admin</option>
                </select>
              ) : (
                <RoleBadge role={m.role} />
              )}
            </li>
          ))}
        </ul>
        <ErrorText error={setRole.error} />
      </section>

      {isAdmin && <CampaignSettings key={c.id + c.timezone} c={c} />}
      {isAdmin && <AttributeEditor cid={c.id} />}
      {isAdmin && <AdventureFieldEditor cid={c.id} />}
      {isAdmin && <ImportPanel cid={c.id} />}
      {isAdmin && <CurrencyEditor cid={c.id} />}
      {isAdmin && <DiscordSettings cid={c.id} />}
      <ApiKeys c={c} />

      {isAdmin && (
        <section className="card">
          <h2 className="mb-2 text-xl">Audit log</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-ink-500 uppercase">
                <tr>
                  <th className="py-1">When</th>
                  <th>Who</th>
                  <th>What</th>
                </tr>
              </thead>
              <tbody>
                {audit.data?.map((a) => (
                  <tr key={a.id} className="border-t border-ink-700/10">
                    <td className="py-1 pr-3 whitespace-nowrap text-ink-500">{new Date(a.created_at).toLocaleString()}</td>
                    <td className="pr-3">{(a.actor_id && names.get(a.actor_id)) ?? "—"}</td>
                    <td className="font-mono text-xs">{a.action}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {isAdmin && <DeleteCampaign c={c} />}
    </div>
  );
}
