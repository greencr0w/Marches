import type { ReactNode } from "react";
import { Navigate, Route, Routes, useOutletContext } from "react-router-dom";
import { useMe } from "./lib/queries";
import AdventurePage from "./pages/AdventurePage";
import AdventuresPage from "./pages/AdventuresPage";
import AvailabilityPage from "./pages/AvailabilityPage";
import CampaignLayout from "./pages/CampaignLayout";
import CharacterPage from "./pages/CharacterPage";
import CharactersPage from "./pages/CharactersPage";
import Campaigns from "./pages/Campaigns";
import Dashboard from "./pages/Dashboard";
import JournalPage from "./pages/JournalPage";
import Login from "./pages/Login";
import MapPage from "./pages/MapPage";
import MembersPage from "./pages/MembersPage";
import { WikiEdit, WikiHistory, WikiIndex, WikiView } from "./pages/WikiPages";
import type { Campaign } from "./lib/types";

/** Pages only DMs can use: players are sent back instead of filling in a form they can't submit. */
function RequireDm({ children }: { children: ReactNode }) {
  const c = useOutletContext<Campaign>();
  if (c.my_role === "player") return <Navigate to={`/c/${c.id}/adventures`} replace />;
  return <>{children}</>;
}

export default function App() {
  const me = useMe();
  if (me.isLoading) return <div className="p-8 text-ink-500">Loading…</div>;
  if (!me.data) return <Login />;
  return (
    <Routes>
      <Route path="/" element={<Campaigns />} />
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
        <Route path="availability" element={<AvailabilityPage />} />
        <Route path="map" element={<MapPage />} />
        <Route path="characters" element={<CharactersPage />} />
        <Route path="characters/new" element={<CharacterPage />} />
        <Route path="characters/:charId" element={<CharacterPage />} />
        <Route path="journal" element={<JournalPage />} />
        <Route path="wiki" element={<WikiIndex />} />
        <Route
          path="wiki/new"
          element={
            <RequireDm>
              <WikiEdit />
            </RequireDm>
          }
        />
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
        <Route path="members" element={<MembersPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
