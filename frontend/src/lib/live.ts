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
    let reconnecting = false;

    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws/campaigns/${cid}`);
      ws.onopen = () => {
        delay = 1000;
        // Events sent while we were disconnected are gone: refetch this campaign's data once.
        if (reconnecting) qc.invalidateQueries();
        reconnecting = false;
      };
      ws.onmessage = (ev) => {
        let e: { type: string; map_id?: string };
        try {
          e = JSON.parse(ev.data);
        } catch {
          return;
        }
        // Catch-up views are built from everything else, so any change may affect them.
        if (e.type !== "notifications.updated") qc.invalidateQueries({ queryKey: ["catchup", cid] });
        if (e.type === "map.updated") {
          // Without a map id it's a tile library change, which can affect every map.
          qc.invalidateQueries({ queryKey: e.map_id ? ["map", e.map_id] : ["map"] });
          if (!e.map_id) qc.invalidateQueries({ queryKey: ["tiles", cid] });
          qc.invalidateQueries({ queryKey: ["maps", cid] });
        }
        if (e.type === "journal.updated") qc.invalidateQueries({ queryKey: ["journal", cid] });
        if (e.type === "wiki.updated") {
          qc.invalidateQueries({ queryKey: ["wiki", cid] });
          qc.invalidateQueries({ queryKey: ["hubs", "pages", cid] });
        }
        if (e.type === "characters.updated") qc.invalidateQueries({ queryKey: ["characters"] });
        if (e.type === "items.updated") qc.invalidateQueries({ queryKey: ["items", cid] });
        if (e.type === "trades.updated") qc.invalidateQueries({ queryKey: ["trades", cid] });
        if (e.type === "shops.updated") qc.invalidateQueries({ queryKey: ["shops", cid] });
        if (e.type === "adventures.updated") qc.invalidateQueries({ queryKey: ["adventures"] });
        if (e.type === "hubs.updated") qc.invalidateQueries({ queryKey: ["hubs"] });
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
        reconnecting = true;
        // Jitter, so twenty tabs don't all reconnect in the same instant after a restart.
        timer = setTimeout(connect, delay * (0.75 + Math.random() * 0.5));
        delay = Math.min(delay * 2, 30_000);
      };
    };
    // A laptop waking up or a phone coming back online: reconnect now instead of waiting out the backoff.
    const wake = () => {
      if (stopped || ws?.readyState === WebSocket.OPEN || ws?.readyState === WebSocket.CONNECTING) return;
      clearTimeout(timer);
      delay = 1000;
      connect();
    };
    window.addEventListener("online", wake);
    document.addEventListener("visibilitychange", wake);
    connect();
    return () => {
      window.removeEventListener("online", wake);
      document.removeEventListener("visibilitychange", wake);
      stopped = true;
      clearTimeout(timer);
      ws?.close();
    };
  }, [cid, qc]);
}
