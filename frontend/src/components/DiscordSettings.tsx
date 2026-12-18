import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useAction } from "../lib/queries";
import { ErrorText } from "./ui";

interface RoleMap {
  player: string;
  dm: string;
  admin: string;
}

interface Settings {
  guild_id: string;
  adventure_forum_id: string;
  character_forum_id: string;
  rewards_channel_id: string;
  recap_channel_id: string;
  market_channel_id: string;
  proposals_channel_id: string;
  rolls_channel_id: string;
  ping_role_id: string;
  events: boolean;
  role_map: RoleMap;
}

interface SettingsOut extends Settings {
  bot_enabled: boolean;
  invite_url: string | null;
}

interface MySettings {
  notify_new_adventures: boolean;
  discord_dms: boolean;
  has_discord: boolean;
  discord_enabled: boolean;
}

const LINK_RESULT: Record<string, string> = {
  linked: "Your Discord account is linked. The bot's commands and buttons now know who you are.",
  taken: "That Discord account already belongs to another Marches account with campaigns or characters. Ask an admin to sort it out.",
  expired: "That took too long or you were signed out. Try again.",
};

const FIELDS: [keyof Settings, string, string][] = [
  ["guild_id", "Server ID", "Right-click the server icon → Copy Server ID"],
  ["adventure_forum_id", "Adventures forum", "A forum channel. One post per adventure, kept up to date."],
  ["character_forum_id", "Characters forum", "A forum channel. One post per new character, for approval talk."],
  ["rewards_channel_id", "Rewards channel", "Where rewards are announced after a session."],
  ["recap_channel_id", "Recaps channel", "Where official recaps are posted."],
  ["market_channel_id", "Market channel", "Where shop purchases, sales and trades are announced."],
  ["rolls_channel_id", "Rolls channel", "Where ability score and hit point rolls are posted. Empty: each character's forum post."],
  ["proposals_channel_id", "Proposals channel", "Where new adventure proposals from players, and DMs claiming them, are posted."],
  ["ping_role_id", "Role to ping", "Mentioned when a new adventure is posted. Leave empty for no ping."],
];

/** Admin: link the campaign to a Discord server. All values are Discord ids (turn on Developer Mode to copy them). */
export function DiscordSettings({ cid }: { cid: string }) {
  const q = useQuery({ queryKey: ["discord", cid], queryFn: () => api.get<SettingsOut>(`/campaigns/${cid}/discord`) });
  const [s, setS] = useState<Settings | null>(null);
  useEffect(() => {
    if (q.data && !s) setS(q.data);
  }, [q.data, s]);
  const save = useAction(() => api.put(`/campaigns/${cid}/discord`, s), [["discord", cid]]);
  if (!s || !q.data) return null;
  const id = (v: string) => v.replace(/\D/g, "").slice(0, 22);

  return (
    <section className="card space-y-3">
      <h2 className="text-lg font-semibold">Discord</h2>
      {!q.data.bot_enabled && (
        <p className="rounded bg-parchment-200 px-3 py-2 text-sm">
          The bot isn't set up on the server yet (BOT_API_TOKEN is empty). You can fill these in now; nothing is posted until it is.
        </p>
      )}
      <p className="text-sm text-ink-500">
        {q.data.invite_url ? (
          <>
            First{" "}
            <a className="text-moss-700 underline" href={q.data.invite_url} target="_blank" rel="noopener noreferrer">
              add the bot to your server ↗
            </a>
            . Then turn on Developer Mode in Discord (Settings → Advanced) so you can right-click to copy ids.
          </>
        ) : (
          "Turn on Developer Mode in Discord (Settings → Advanced) so you can right-click to copy ids."
        )}
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        {FIELDS.map(([key, label, help]) => (
          <label key={key} className="space-y-1 text-sm">
            <span className="text-xs font-semibold text-ink-500 uppercase">{label}</span>
            <input
              className="input font-mono"
              inputMode="numeric"
              value={s[key] as string}
              onChange={(e) => setS({ ...s, [key]: id(e.target.value) })}
            />
            <span className="block text-xs text-ink-500">{help}</span>
          </label>
        ))}
      </div>
      <fieldset className="space-y-1">
        <legend className="text-xs font-semibold text-ink-500 uppercase">Roles to keep in sync</legend>
        <p className="text-xs text-ink-500">
          Marches gives these Discord roles to members with the matching role here, and takes them away when that changes. DMs also get the
          player role, admins all three. The bot's own role must be above these in the server's role list.
        </p>
        <div className="flex flex-wrap gap-3 text-sm">
          {(["player", "dm", "admin"] as const).map((r) => (
            <label key={r} className="space-y-1">
              <span className="block text-xs">{r === "dm" ? "DM" : r[0].toUpperCase() + r.slice(1)} role id</span>
              <input
                className="input w-52 font-mono"
                inputMode="numeric"
                value={s.role_map[r]}
                onChange={(e) => setS({ ...s, role_map: { ...s.role_map, [r]: id(e.target.value) } })}
              />
            </label>
          ))}
        </div>
      </fieldset>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={s.events} onChange={(e) => setS({ ...s, events: e.target.checked })} />
        Create a Discord event for each adventure
      </label>
      <p className="text-xs text-ink-500">
        Players also get their notifications as Discord DMs (confirmations, waitlist moves, 30-minute reminders), and DMs get Approve and Reject
        buttons for signups. Slash commands: /marches signup, withdraw, characters, balance.
      </p>
      <button className="btn btn-primary" onClick={() => save.mutate(undefined)}>
        Save Discord settings
      </button>
      {save.isSuccess && <span className="ml-2 text-sm text-moss-700">Saved.</span>}
      <ErrorText error={save.error} />
    </section>
  );
}

/** Everyone: per-campaign alerts and Discord DMs. */
export function MyNotificationSettings({ cid }: { cid: string }) {
  const key = ["my-settings", cid];
  const q = useQuery({ queryKey: key, queryFn: () => api.get<MySettings>(`/campaigns/${cid}/my-settings`) });
  const save = useAction((body: Partial<MySettings>) => api.put(`/campaigns/${cid}/my-settings`, body), [key]);
  const [linkResult] = useState(() => new URLSearchParams(location.search).get("discord"));
  if (!q.data) return null;
  return (
    <section className="card space-y-2 text-sm">
      <h2 className="text-lg font-semibold">My notifications</h2>
      <label className="flex items-center gap-2">
        <input
          type="checkbox"
          checked={q.data.notify_new_adventures}
          onChange={(e) => save.mutate({ notify_new_adventures: e.target.checked })}
        />
        Tell me when an adventure opens that one of my characters can join
      </label>
      {linkResult && LINK_RESULT[linkResult] && <p className="text-moss-700">{LINK_RESULT[linkResult]}</p>}
      {!q.data.has_discord && q.data.discord_enabled && (
        <p>
          <a className="btn" href={`/api/auth/discord/link?next=${encodeURIComponent(location.pathname)}`}>
            Link Discord
          </a>{" "}
          <span className="text-ink-500">so the Discord bot's commands, buttons and DMs work for you.</span>
        </p>
      )}
      {q.data.has_discord && (
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={q.data.discord_dms} onChange={(e) => save.mutate({ discord_dms: e.target.checked })} />
          Also send my notifications as Discord DMs
        </label>
      )}
      <ErrorText error={save.error} />
    </section>
  );
}
