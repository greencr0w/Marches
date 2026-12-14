import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { useMe } from "./queries";

/** Subscribes to campaign events and refetches what changed. Events carry ids only. */
export function useCampaignLive(cid: string) {
  const qc = useQueryClient();
  const myId = useMe().data?.id;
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
        const e = JSON.parse(ev.data) as { type: string; map_id?: string; user_id?: string };
        if (e.type === "map.updated") qc.invalidateQueries({ queryKey: ["map", e.map_id] });
        if (e.type === "journal.updated") qc.invalidateQueries({ queryKey: ["journal", cid] });
        if (e.type === "characters.updated") qc.invalidateQueries({ queryKey: ["characters"] });
        if (e.type === "adventures.updated") qc.invalidateQueries({ queryKey: ["adventures"] });
        if (e.type === "notifications.updated" && e.user_id === myId) qc.invalidateQueries({ queryKey: ["notifications"] });
      };
      ws.onclose = (ev) => {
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
  }, [cid, qc, myId]);
}
