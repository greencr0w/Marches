import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useParams } from "react-router-dom";
import { GameIconSvg } from "../art/MapArt";
import NotificationBell from "../components/NotificationBell";
import { RoleBadge } from "../components/ui";
import { useCampaignLive } from "../lib/live";
import { useCampaign, useMe } from "../lib/queries";
import ThemePicker from "../theme/ThemePicker";

export default function CampaignLayout() {
  const { cid } = useParams() as { cid: string };
  const campaign = useCampaign(cid);
  const me = useMe().data!;
  useCampaignLive(cid);
  const { pathname } = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => setMenuOpen(false), [pathname]);
  useEffect(() => {
    const section = pathname.split("/")[3];
    const name = SECTION_TITLES[section ?? ""] ?? "Dashboard";
    document.title = `${name}${campaign.data ? ` · ${campaign.data.name}` : ""} · Marches`;
  }, [pathname, campaign.data]);

  if (campaign.isError)
    return (
      <div className="p-8">
        Campaign not found, or you are no longer a member.{" "}
        <NavLink to="/" className="underline">
          Back to your campaigns
        </NavLink>
      </div>
    );
  if (!campaign.data) return <div className="p-8 text-ink-500">Loading…</div>;
  const c = campaign.data;

  const link = ({ isActive }: { isActive: boolean }) =>
    `rounded px-3 py-1.5 text-sm font-medium ${isActive ? "bg-ink-700 text-parchment-50" : "hover:bg-parchment-200"}`;

  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-ink-700/20 bg-parchment-50 px-4 py-2">
        <NavLink to="/" className="flex items-center gap-1.5 font-display text-xl">
          <GameIconSvg name="compass" className="h-5 w-5 text-moss-700" />
          Marches
        </NavLink>
        <span className="text-ink-500">/</span>
        <span className="font-semibold">{c.name}</span>
        <RoleBadge role={c.my_role} />
        <button
          className="btn ml-auto px-2 sm:hidden"
          aria-expanded={menuOpen}
          aria-controls="campaign-nav"
          onClick={() => setMenuOpen(!menuOpen)}
        >
          {menuOpen ? "Close" : "Menu"}
        </button>
        <span className="flex items-center gap-2 text-sm text-ink-500 sm:order-last sm:ml-auto">
          <NotificationBell />
          <span className="hidden sm:inline">{me.display_name}</span>
        </span>
        <nav id="campaign-nav" aria-label="Campaign" className={`${menuOpen ? "flex" : "hidden"} w-full flex-wrap gap-1 sm:ml-4 sm:flex sm:w-auto`}>
          <NavLink end to={`/c/${cid}`} className={link}>
            Dashboard
          </NavLink>
          <NavLink to={`/c/${cid}/catchup`} className={link}>
            Catch up
          </NavLink>
          <NavLink to={`/c/${cid}/adventures`} className={link}>
            Adventures
          </NavLink>
          <NavLink to={`/c/${cid}/hubs`} className={link}>
            Hubs
          </NavLink>
          <NavLink to={`/c/${cid}/factions`} className={link}>
            Factions
          </NavLink>
          <NavLink to={`/c/${cid}/characters`} className={link}>
            Characters
          </NavLink>
          <NavLink to={`/c/${cid}/market`} className={link}>
            Market
          </NavLink>
          <NavLink to={`/c/${cid}/map`} className={link}>
            World map
          </NavLink>
          <NavLink to={`/c/${cid}/journal`} className={link}>
            Chronicle
          </NavLink>
          <NavLink to={`/c/${cid}/wiki`} className={link}>
            Wiki
          </NavLink>
          {c.my_role !== "player" && (
            <NavLink to={`/c/${cid}/tables`} className={link}>
              Tables
            </NavLink>
          )}
          <NavLink to={`/c/${cid}/stats`} className={link}>
            Stats
          </NavLink>
          <NavLink to={`/c/${cid}/safety`} className={link}>
            Safety
          </NavLink>
          <NavLink to={`/c/${cid}/members`} className={link}>
            {c.my_role === "admin" ? "Administration" : "Members"}
          </NavLink>
        </nav>
        <ThemePicker className={`${menuOpen ? "" : "hidden sm:block"} sm:order-last`} />
      </header>
      <main className="min-h-0 flex-1 overflow-auto">
        <Outlet context={c} />
      </main>
    </div>
  );
}

const SECTION_TITLES: Record<string, string> = {
  "": "Dashboard",
  adventures: "Adventures",
  availability: "Availability",
  map: "World map",
  characters: "Characters",
  journal: "Chronicle",
  market: "Market",
  wiki: "Wiki",
  catchup: "Catch up",
  stats: "Statistics",
  members: "Members",
  safety: "Table safety",
  calendar: "World calendar",
  factions: "Factions",
  tables: "Random tables",
};
