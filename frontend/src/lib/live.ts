import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

/** Subscribes to campaign events and refetches what changed. Events carry ids only. */
export function useCampaignLive(cid: string) {
  const qc = useQueryClient();
  useEffect(() => {
    let ws: WebSocket | null = null;
    let stopped = false;
    let delay = 1000;
    let timer: ReturnType<typeof setTimeout>;

    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws/campaigns/${cid}`);
      ws.onopen = () => (delay = 1000);
      ws.onmessage = (ev) => {
        const e = JSON.parse(ev.data) as { type: string; map_id?: string };
        if (e.type === "map.updated") {
          // Without a map id it's a tile library change, which can affect every map.
          qc.invalidateQueries({ queryKey: e.map_id ? ["map", e.map_id] : ["map"] });
          if (!e.map_id) qc.invalidateQueries({ queryKey: ["tiles", cid] });
          qc.invalidateQueries({ queryKey: ["maps", cid] });
        }
        if (e.type === "journal.updated") qc.invalidateQueries({ queryKey: ["journal", cid] });
        if (e.type === "characters.updated") qc.invalidateQueries({ queryKey: ["characters"] });
        if (e.type === "items.updated") qc.invalidateQueries({ queryKey: ["items", cid] });
        if (e.type === "adventures.updated") qc.invalidateQueries({ queryKey: ["adventures"] });
        // Sent on this person's own channel only.
        if (e.type === "notifications.updated") qc.invalidateQueries({ queryKey: ["notifications"] });
        if (e.type === "membership.changed") {
          qc.invalidateQueries({ queryKey: ["campaign", cid] });
          qc.invalidateQueries({ queryKey: ["campaigns"] });
        }
      };
      ws.onclose = (ev) => {
        if (ev.code === 4404) {
          // Removed from the campaign while watching: let the page find out and show it.
          qc.invalidateQueries({ queryKey: ["campaign", cid] });
          qc.invalidateQueries({ queryKey: ["campaigns"] });
        }
        if (stopped || ev.code >= 4400) return; // auth/permission refusals: don't hammer
        timer = setTimeout(connect, delay);
        delay = Math.min(delay * 2, 30_000);
      };
    };
    connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      ws?.close();
    };
  }, [cid, qc]);
}
