import { useMemo, useState } from "react";
import { useWorldCalendar } from "../pages/WorldCalendarPage";
import { api } from "../lib/api";
import { type Axial, axialToOffset, key } from "../lib/hex";
import { cheapestRoute, hexCost, journey, PACE_MILES, type Pace } from "../lib/travel";
import { dayLabel } from "../lib/worldcal";
import { useAction } from "../lib/queries";
import type { Cell, MapSummary, RandomRoll, Tile } from "../lib/types";
import { RollResult } from "./RandomTables";
import { ErrorText } from "./ui";

export type Trip = { from: Axial | null; to: Axial | null };

/** Clicking hexes while planning: the first sets the start, later ones the destination. */
export const tripClick = (t: Trip, a: Axial): Trip => (t.from ? { ...t, to: a } : { from: a, to: null });

const PACE_LABEL: Record<Pace, string> = { slow: "Slow (sneaking, mapping)", normal: "Normal", fast: "Fast (no stealth)" };

export function useTripRoute(trip: Trip | null, cells: Cell[], tiles: Map<string, Tile>) {
  const cost = useMemo(() => new Map(cells.filter((x) => x.tile_id).map((x) => [key(x.q, x.r), hexCost(tiles.get(x.tile_id!))])), [cells, tiles]);
  const route = useMemo(() => (trip?.from && trip.to ? cheapestRoute(trip.from, trip.to, cost) : null), [trip?.from, trip?.to, cost]);
  return { cost, route };
}

export function TravelPanel(props: {
  cid: string;
  map: MapSummary;
  dm: boolean;
  trip: Trip | null;
  setTrip: (t: Trip | null) => void;
  cells: Cell[];
  tiles: Map<string, Tile>;
}) {
  const { cid, map, dm, trip, setTrip, cells, tiles } = props;
  const [pace, setPace] = useState<Pace>("normal");
  const { cost, route } = useTripRoute(trip, cells, tiles);
  const cal = useWorldCalendar(cid).data;
  const j = route && route.hexes.length > 1 ? journey(route, cost, map.hex_scale_miles, pace) : null;
  const name = (a: Axial) => {
    const [col, row] = axialToOffset(a, map.orientation);
    const label = cells.find((x) => x.q === a.q && x.r === a.r)?.label;
    return `${String(col).padStart(2, "0")}${String(row).padStart(2, "0")}${label ? ` (${label})` : ""}`;
  };
  const terrain = useMemo(() => {
    const n = new Map<string, number>();
    for (const h of route?.hexes.slice(1) ?? []) {
      const t = tiles.get(cells.find((x) => x.q === h.q && x.r === h.r)?.tile_id ?? "");
      const k = t?.category ?? "Unknown";
      n.set(k, (n.get(k) ?? 0) + 1);
    }
    return [...n].sort((a, b) => b[1] - a[1]);
  }, [route, cells, tiles]);
  const rollDays = useAction(
    async () => {
      const out: RandomRoll[][] = [];
      for (const h of j!.nights) out.push(await api.post<RandomRoll[]>(`/campaigns/${cid}/random-tables/roll-hex`, { map_id: map.id, q: h.q, r: h.r, kinds: ["encounter", "weather"] }));
      return out;
    },
    [["random-tables", "rolls", cid]],
  );

  if (map.kind !== "hex") return null;
  if (!trip)
    return (
      <button className="btn w-full justify-center" onClick={() => setTrip({ from: null, to: null })}>
        Plan a journey
      </button>
    );
  const today = cal?.configured && cal.today_day !== null ? cal.today_day : null;
  return (
    <section className="space-y-2 rounded border border-moss-600/40 p-2 text-sm">
      <div className="flex items-center gap-2">
        <h3 className="font-semibold">Plan a journey</h3>
        <button className="ml-auto text-xs underline" onClick={() => setTrip(null)}>
          Close
        </button>
      </div>
      <p className="text-xs text-ink-500">
        {!trip.from ? "Click the hex you set out from." : !trip.to ? "Now click where you're going." : "Click another hex to change where you're going."}{" "}
        {!dm && "Routes only go through hexes your party has explored."}
      </p>
      {trip.from && (
        <p>
          From <strong>{name(trip.from)}</strong>
          {trip.to && (
            <>
              {" "}
              to <strong>{name(trip.to)}</strong>
            </>
          )}
        </p>
      )}
      <label className="flex items-center gap-2">
        Pace
        <select className="input py-0.5" value={pace} onChange={(e) => setPace(e.target.value as Pace)}>
          {(Object.keys(PACE_MILES) as Pace[]).map((p) => (
            <option key={p} value={p}>
              {PACE_LABEL[p]}, {PACE_MILES[p]} miles a day
            </option>
          ))}
        </select>
      </label>
      {trip.from && trip.to && !route && <p className="text-blood-600">No way through known land. Open water and unexplored hexes block the way.</p>}
      {j && (
        <div className="space-y-1">
          <p className="text-base">
            <strong>{j.miles} miles</strong>, about{" "}
            <strong>
              {j.days} day{j.days === 1 ? "" : "s"}
            </strong>{" "}
            on the road
          </p>
          <p className="text-xs text-ink-500">
            {route!.hexes.length - 1} hexes: {terrain.map(([k, n]) => `${n} ${k.toLowerCase()}`).join(", ")}. Forest and hills take half as long again,
            mountains, swamp and jungle twice as long; roads are quicker.
          </p>
          {today !== null && cal && (
            <p>
              Leaving {dayLabel(cal, today)}, arriving {dayLabel(cal, today + j.days)}.
            </p>
          )}
          {dm && (
            <div className="space-y-1 border-t border-ink-700/10 pt-1">
              <button className="btn px-2 py-0.5 text-xs" disabled={rollDays.isPending} onClick={() => rollDays.mutate(undefined)}>
                Roll encounters and weather for each day
              </button>
              {rollDays.data?.map((rs, i) => (
                <div key={i}>
                  <div className="text-xs font-semibold">
                    Day {i + 1}, ending at {name(j.nights[i])}
                  </div>
                  {rs.length === 0 ? <p className="text-xs text-ink-500">No tables fit this hex.</p> : rs.map((x) => <RollResult key={x.id} cid={cid} x={x} />)}
                </div>
              ))}
              <ErrorText error={rollDays.error} />
            </div>
          )}
        </div>
      )}
    </section>
  );
}
