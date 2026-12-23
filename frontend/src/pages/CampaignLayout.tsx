import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useParams } from "react-router-dom";
import { GameIconSvg } from "../art/MapArt";
import NotificationBell from "../components/NotificationBell";
import { RoleBadge } from "../components/ui";
import { HexEmblem } from "../art/HexScene";
import { NAV } from "../lib/nav";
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
  const [rail, setRail] = useState(savedRail);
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

  const toggleRail = () => {
    const next = !rail;
    setRail(next);
    try {
      localStorage.setItem(RAIL_KEY, next ? "1" : "");
    } catch {
      // Private browsing: the choice just isn't remembered.
    }
  };
  // On the narrow rail (desktop only) labels stay for screen readers and show as tooltips.
  const label = rail ? "lg:sr-only" : "";

  return (
    <div className="flex h-full flex-col lg:flex-row">
      <header
        className={`relative z-30 flex shrink-0 flex-wrap items-center gap-x-2 border-b border-ink-700/20 bg-parchment-50 px-3 py-2 lg:h-full lg:flex-col lg:flex-nowrap lg:items-stretch lg:gap-3 lg:border-r lg:border-b-0 lg:py-4 ${rail ? "lg:w-16" : "lg:w-60"}`}
      >
        <div className={`flex min-w-0 flex-1 items-center gap-2.5 lg:flex-none ${rail ? "lg:justify-center" : ""}`}>
          <NavLink to="/" title="Your campaigns" aria-label="Marches: your campaigns" className="shrink-0">
            <HexEmblem icon="compass" size={40} className="bg-moss-600 text-parchment-50" />
          </NavLink>
          <div className={`min-w-0 ${rail ? "lg:hidden" : ""}`}>
            <p className="truncate font-display text-lg leading-tight lg:line-clamp-2 lg:whitespace-normal">{c.name}</p>
            <RoleBadge role={c.my_role} />
          </div>
        </div>

        <NotificationBell label={label} />
        <button className="btn lg:hidden" aria-expanded={menuOpen} aria-controls="campaign-nav" onClick={() => setMenuOpen(!menuOpen)}>
          <GameIconSvg name="hamburger-menu" className="h-4 w-4" />
          {menuOpen ? "Close" : "Menu"}
        </button>

        <nav
          id="campaign-nav"
          aria-label="Campaign"
          className={`${menuOpen ? "grid" : "hidden"} max-h-[75vh] w-full grid-cols-2 gap-x-3 gap-y-4 overflow-y-auto py-3 lg:-mx-1 lg:flex lg:max-h-none lg:min-h-0 lg:w-auto lg:flex-1 lg:flex-col lg:gap-3 lg:px-1 lg:py-0`}
        >
          {NAV.map((group) => (
            <div key={group.title ?? "home"} className="space-y-0.5">
              {group.title && (
                <p className={`px-2.5 pb-0.5 font-display text-sm text-ink-500 italic ${rail ? "lg:mx-2 lg:h-px lg:overflow-hidden lg:bg-ink-700/20 lg:p-0" : ""}`}>{group.title}</p>
              )}
              {group.items
                .filter((x) => !x.dmOnly || c.my_role !== "player")
                .map((x) => {
                  const text = x.to === "members" && c.my_role === "admin" ? "Administration" : x.label;
                  return (
                    <NavLink
                      key={x.to}
                      end={x.to === ""}
                      to={`/c/${cid}${x.to && `/${x.to}`}`}
                      title={rail ? text : undefined}
                      className={({ isActive }) => `nav-link ${isActive ? "is-on" : ""} ${rail ? "lg:justify-center" : ""}`}
                    >
                      <GameIconSvg name={x.icon} className="h-5 w-5 shrink-0" />
                      <span className={label}>{text}</span>
                    </NavLink>
                  );
                })}
            </div>
          ))}
        </nav>

        <div
          className={`${menuOpen ? "flex" : "hidden"} w-full items-center gap-2 border-t border-ink-700/15 pt-3 lg:flex ${rail ? "lg:flex-col" : ""}`}
        >
          <span className={`min-w-0 flex-1 truncate text-sm font-medium text-ink-700 ${rail ? "lg:hidden" : ""}`}>{me.display_name}</span>
          <ThemePicker compact popover="right-0 mt-2 lg:right-auto lg:bottom-full lg:left-0 lg:mt-0 lg:mb-2" />
          <button className="btn hidden px-2 lg:inline-flex" onClick={toggleRail} title={rail ? "Show the full menu" : "Shrink the menu"} aria-label={rail ? "Show the full menu" : "Shrink the menu"}>
            <span aria-hidden>{rail ? "»" : "«"}</span>
          </button>
        </div>
      </header>
      <main className="min-h-0 min-w-0 flex-1 overflow-auto">
        <Outlet context={c} />
      </main>
    </div>
  );
}

const RAIL_KEY = "marches.rail";

function savedRail(): boolean {
  try {
    return localStorage.getItem(RAIL_KEY) === "1";
  } catch {
    return false;
  }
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
