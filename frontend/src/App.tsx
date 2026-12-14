import type { ReactNode } from "react";
import { Navigate, Route, Routes, useLocation, useOutletContext } from "react-router-dom";
import { useMe } from "./lib/queries";
import AdventurePage from "./pages/AdventurePage";
import AdventuresPage from "./pages/AdventuresPage";
import AvailabilityPage from "./pages/AvailabilityPage";
import CampaignLayout from "./pages/CampaignLayout";
import CharacterPage from "./pages/CharacterPage";
import CharactersPage from "./pages/CharactersPage";
import Campaigns from "./pages/Campaigns";
import CreditsPage from "./pages/CreditsPage";
import Dashboard from "./pages/Dashboard";
import JournalPage from "./pages/JournalPage";
import Login from "./pages/Login";
import MapPage from "./pages/MapPage";
import MembersPage from "./pages/MembersPage";
import type { Campaign } from "./lib/types";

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
        <Route path="availability" element={<AvailabilityPage />} />
        <Route path="map" element={<MapPage />} />
        <Route path="characters" element={<CharactersPage />} />
        <Route path="characters/new" element={<CharacterPage />} />
        <Route path="characters/:charId" element={<CharacterPage />} />
        <Route path="journal" element={<JournalPage />} />
        <Route path="members" element={<MembersPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
