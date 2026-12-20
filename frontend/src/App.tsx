import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation, useOutletContext } from "react-router-dom";
import { useMe } from "./lib/queries";
import CampaignLayout from "./pages/CampaignLayout";
import Campaigns from "./pages/Campaigns";
import CreditsPage from "./pages/CreditsPage";
import Login from "./pages/Login";
import type { Campaign } from "./lib/types";

// Campaign pages load on first visit, so signing in doesn't download the map editor.
const AdventurePage = lazy(() => import("./pages/AdventurePage"));
const AdventuresPage = lazy(() => import("./pages/AdventuresPage"));
const AvailabilityPage = lazy(() => import("./pages/AvailabilityPage"));
const CharacterPage = lazy(() => import("./pages/CharacterPage"));
const CharactersPage = lazy(() => import("./pages/CharactersPage"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const HubsPage = lazy(() => import("./pages/HubsPage"));
const JournalPage = lazy(() => import("./pages/JournalPage"));
const MapPage = lazy(() => import("./pages/MapPage"));
const MarketPage = lazy(() => import("./pages/MarketPage"));
const MembersPage = lazy(() => import("./pages/MembersPage"));
const StatsPage = lazy(() => import("./pages/StatsPage"));
const SafetyPage = lazy(() => import("./pages/SafetyPage"));
const TablesPage = lazy(() => import("./pages/TablesPage"));
const WorldCalendarPage = lazy(() => import("./pages/WorldCalendarPage"));
const FactionsPage = lazy(() => import("./pages/FactionsPage"));
const catchup = () => import("./pages/CatchupPages");
const CatchupPage = lazy(() => catchup().then((m) => ({ default: m.CatchupPage })));
const SessionSummaryPage = lazy(() => catchup().then((m) => ({ default: m.SessionSummaryPage })));
const wiki = () => import("./pages/WikiPages");
const WikiEdit = lazy(() => wiki().then((m) => ({ default: m.WikiEdit })));
const WikiHistory = lazy(() => wiki().then((m) => ({ default: m.WikiHistory })));
const WikiIndex = lazy(() => wiki().then((m) => ({ default: m.WikiIndex })));
const WikiGraph = lazy(() => wiki().then((m) => ({ default: m.WikiGraph })));
const WikiView = lazy(() => wiki().then((m) => ({ default: m.WikiView })));

/** Pages only DMs can use: players are sent back instead of filling in a form they can't submit. */
function RequireDm({ children }: { children: ReactNode }) {
  const c = useOutletContext<Campaign>();
  if (c.my_role === "player") return <Navigate to={`/c/${c.id}/adventures`} replace />;
  return <>{children}</>;
}

export default function App() {
  const me = useMe();
  const { pathname } = useLocation();
  if (me.isLoading) return <div className="p-8 text-ink-500">Loading…</div>;
  // Credits are public: the licences ask for attribution wherever the art is shown.
  if (!me.data) return pathname === "/credits" ? <CreditsPage /> : <Login />;
  return (
    <Suspense fallback={<div className="p-8 text-ink-500">Loading…</div>}>
      <Routes>
      <Route path="/" element={<Campaigns />} />
      <Route path="/credits" element={<CreditsPage />} />
      <Route path="/c/:cid" element={<CampaignLayout />}>
        <Route index element={<Dashboard />} />
        <Route path="adventures" element={<AdventuresPage />} />
        <Route
          path="adventures/new"
          element={
            <RequireDm>
              <AdventurePage />
            </RequireDm>
          }
        />
        <Route path="adventures/:advId" element={<AdventurePage />} />
        <Route path="adventures/:advId/summary" element={<SessionSummaryPage />} />
        <Route path="catchup" element={<CatchupPage />} />
        <Route path="hubs" element={<HubsPage />} />
        <Route path="hubs/:hubId" element={<HubsPage />} />
        <Route path="availability" element={<AvailabilityPage />} />
        <Route path="map" element={<MapPage />} />
        <Route path="characters" element={<CharactersPage />} />
        <Route path="characters/new" element={<CharacterPage />} />
        <Route path="characters/:charId" element={<CharacterPage />} />
        <Route path="journal" element={<JournalPage />} />
        <Route path="market" element={<MarketPage />} />
        <Route
          path="tables"
          element={
            <RequireDm>
              <TablesPage />
            </RequireDm>
          }
        />
        <Route path="downtime" element={<Navigate to="../market?tab=downtime" replace />} />
        <Route path="wiki" element={<WikiIndex />} />
        <Route
          path="wiki/new"
          element={
            <RequireDm>
              <WikiEdit />
            </RequireDm>
          }
        />
        <Route path="wiki/graph" element={<WikiGraph />} />
        <Route path="wiki/:pageId" element={<WikiView />} />
        <Route
          path="wiki/:pageId/edit"
          element={
            <RequireDm>
              <WikiEdit />
            </RequireDm>
          }
        />
        <Route
          path="wiki/:pageId/history"
          element={
            <RequireDm>
              <WikiHistory />
            </RequireDm>
          }
        />
        <Route path="stats" element={<StatsPage />} />
        <Route path="members" element={<MembersPage />} />
        <Route path="safety" element={<SafetyPage />} />
        <Route path="calendar" element={<WorldCalendarPage />} />
        <Route path="factions" element={<FactionsPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}
