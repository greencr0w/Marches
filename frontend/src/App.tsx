import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes, useOutletContext } from "react-router-dom";
import { useMe } from "./lib/queries";
import CampaignLayout from "./pages/CampaignLayout";
import Campaigns from "./pages/Campaigns";
import Login from "./pages/Login";
import type { Campaign } from "./lib/types";

// Campaign pages load on first visit, so signing in doesn't download the map editor.
const AdventurePage = lazy(() => import("./pages/AdventurePage"));
const AdventuresPage = lazy(() => import("./pages/AdventuresPage"));
const AvailabilityPage = lazy(() => import("./pages/AvailabilityPage"));
const CharacterPage = lazy(() => import("./pages/CharacterPage"));
const CharactersPage = lazy(() => import("./pages/CharactersPage"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const JournalPage = lazy(() => import("./pages/JournalPage"));
const MapPage = lazy(() => import("./pages/MapPage"));
const MembersPage = lazy(() => import("./pages/MembersPage"));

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
    <Suspense fallback={<div className="p-8 text-ink-500">Loading…</div>}>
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
        <Route path="members" element={<MembersPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}
