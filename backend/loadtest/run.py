"""Load test at the proposal's scale: 20 accounts, 40 characters, a 500-hex map.

Seeds a fresh campaign through the public API (needs DEV_LOGIN=true and an empty database, because
the first account becomes the site admin), then runs every account at once for a while, mixing the
pages people actually open with the writes they make, and prints latency percentiles per action.

    python -m loadtest.run --base http://localhost:8000 --seconds 60

Exits non-zero if any request failed with a 5xx or the overall p95 is above --p95-budget-ms.
"""

import argparse
import asyncio
import random
import statistics
import sys
import time
from collections import defaultdict
from datetime import UTC, datetime, timedelta

import httpx

ACCOUNTS = 20  # 1 admin, 2 DMs, 17 players
CHARACTERS = 40
HEXES = 500
ADVENTURES = 12


class User:
    def __init__(self, base: str, name: str):
        self.name = name
        self.c = httpx.AsyncClient(base_url=base, timeout=30)

    async def login(self) -> None:
        await self.c.get("/api/auth/config")
        self.c.headers["X-CSRF-Token"] = self.c.cookies["marches_csrf"]
        r = await self.c.post("/api/auth/dev-login", json={"username": self.name})
        r.raise_for_status()
        self.id = r.json()["id"]


def when(days: int) -> str:
    return (datetime.now(UTC) + timedelta(days=days)).strftime("%Y-%m-%dT19:00")


async def seed(base: str) -> dict:
    admin = User(base, "lt-admin")
    await admin.login()
    camp = (await admin.c.post("/api/campaigns", json={"name": "Load test"})).raise_for_status().json()
    cid = camp["id"]
    await admin.c.patch(f"/api/campaigns/{cid}", json={"char_auto_approve": True, "char_limit_per_player": 5})
    users = [User(base, f"lt-user{i}") for i in range(ACCOUNTS - 1)]
    await asyncio.gather(*(u.login() for u in users))
    for u in users:
        (await u.c.post("/api/campaigns/join", json={"code": camp["join_code"]})).raise_for_status()
    dms, players = users[:2], users[2:]
    for d in dms:
        (await admin.c.patch(f"/api/campaigns/{cid}/members/{d.id}", json={"role": "dm"})).raise_for_status()

    chars: list[tuple[User, str]] = []
    for i in range(CHARACTERS):
        p = players[i % len(players)]
        r = await p.c.post(f"/api/campaigns/{cid}/characters", json={"name": f"Hero {i}"})
        r.raise_for_status()
        chars.append((p, r.json()["id"]))

    map_id = (await admin.c.get(f"/api/campaigns/{cid}/maps")).json()[0]["id"]
    tiles = [t["id"] for t in (await admin.c.get(f"/api/campaigns/{cid}/tiles")).json()]
    cells = []
    for n in range(HEXES):
        col, row = n % 25, n // 25  # a 25 x 20 block of the default 31 x 31 map
        q, r = col - (row - (row & 1)) // 2, row
        vis = "revealed" if n % 3 == 0 else ("dm_only" if n % 17 == 0 else "unknown")
        cells.append({"q": q, "r": r, "tile_id": random.choice(tiles), "visibility": vis, "label": f"H{n}"})
    (await dms[0].c.post(f"/api/maps/{map_id}/cells/batch", json={"set": cells})).raise_for_status()

    advs = []
    for k in range(ADVENTURES):
        r = await dms[k % 2].c.post(f"/api/campaigns/{cid}/adventures", json={
            "title": f"Adventure {k}", "starts_at_local": when(2 + k), "min_players": 2, "max_players": 5,
            "publish": "now", "summary": "Into the marches."})
        r.raise_for_status()
        advs.append(r.json()["id"])
    for k in range(6):
        (await dms[0].c.post(f"/api/campaigns/{cid}/journal", json={
            "kind": "official", "title": f"Session {k}", "body": "Words " * 200})).raise_for_status()
    for _, ch in chars:
        (await dms[0].c.post(f"/api/characters/{ch}/ledger", json={
            "currency": "gp", "amount": 100, "reason": "start"})).raise_for_status()
    return {"admin": admin, "dms": dms, "players": players, "cid": cid, "map": map_id, "chars": chars,
            "advs": advs, "tiles": tiles, "cells": cells}


async def run(base: str, seconds: int, p95_budget: float) -> int:
    t0 = time.perf_counter()
    w = await seed(base)
    print(f"seeded in {time.perf_counter() - t0:.1f}s: {ACCOUNTS} accounts, {len(w['chars'])} characters, "
          f"{HEXES} hexes, {ADVENTURES} adventures")
    cid = w["cid"]
    timings: dict[str, list[float]] = defaultdict(list)
    errors: dict[str, list[str]] = defaultdict(list)
    my_chars = defaultdict(list)
    for u, ch in w["chars"]:
        my_chars[u.name].append(ch)

    async def call(label: str, u: User, method: str, url: str, **kw) -> httpx.Response | None:
        start = time.perf_counter()
        try:
            r = await u.c.request(method, url, **kw)
        except httpx.HTTPError as exc:
            errors[label].append(repr(exc))
            return None
        timings[label].append((time.perf_counter() - start) * 1000)
        if r.status_code >= 500:
            errors[label].append(f"{r.status_code} {r.text[:200]}")
        return r

    async def player(u: User) -> None:
        while time.perf_counter() < deadline:
            roll = random.random()
            if roll < 0.25:
                await call("GET map", u, "GET", f"/api/maps/{w['map']}")
            elif roll < 0.45:
                await call("GET adventures", u, "GET", f"/api/campaigns/{cid}/adventures")
            elif roll < 0.55:
                await call("GET adventure", u, "GET", f"/api/adventures/{random.choice(w['advs'])}")
            elif roll < 0.65:
                await call("GET characters", u, "GET", f"/api/campaigns/{cid}/characters")
            elif roll < 0.72:
                await call("GET journal", u, "GET", f"/api/campaigns/{cid}/journal")
            elif roll < 0.78:
                await call("GET notifications", u, "GET", "/api/notifications")
            elif roll < 0.88 and my_chars[u.name]:
                adv = random.choice(w["advs"])
                r = await call("POST signup", u, "POST", f"/api/adventures/{adv}/signups",
                               json={"character_id": random.choice(my_chars[u.name])})
                if r is not None and r.status_code == 201 and random.random() < 0.5:
                    await call("DELETE signup", u, "DELETE", f"/api/signups/{r.json()['my_signup']['id']}")
            elif roll < 0.94:
                await call("PUT availability", u, "PUT", f"/api/campaigns/{cid}/availability",
                           json={"slots": random.sample(range(168), 20)})
            else:
                await call("GET members", u, "GET", f"/api/campaigns/{cid}/members")

    async def dm(u: User) -> None:
        while time.perf_counter() < deadline:
            roll = random.random()
            if roll < 0.4:
                await call("GET map (DM)", u, "GET", f"/api/maps/{w['map']}")
            elif roll < 0.6:
                stroke = random.sample(w["cells"], 12)
                await call("POST paint stroke", u, "POST", f"/api/maps/{w['map']}/cells/batch",
                           json={"set": [{**c, "tile_id": random.choice(w["tiles"])} for c in stroke]})
            elif roll < 0.75:
                await call("GET balances", u, "GET", f"/api/campaigns/{cid}/balances")
            elif roll < 0.9:
                await call("GET adventure", u, "GET", f"/api/adventures/{random.choice(w['advs'])}")
            else:
                await call("GET audit", u, "GET", f"/api/campaigns/{cid}/audit")

    deadline = time.perf_counter() + seconds
    start = time.perf_counter()
    await asyncio.gather(*(player(p) for p in w["players"]), *(dm(d) for d in w["dms"]), dm(w["admin"]))
    elapsed = time.perf_counter() - start

    total = sum(len(v) for v in timings.values())
    print(f"\n{total} requests in {elapsed:.0f}s ({total / elapsed:.0f}/s) from {ACCOUNTS} accounts at once\n")
    print(f"{'action':<20}{'count':>7}{'p50 ms':>9}{'p95 ms':>9}{'p99 ms':>9}{'max ms':>9}{'5xx':>6}")
    everything: list[float] = []
    for label in sorted(timings):
        t = sorted(timings[label])
        everything += t
        q = statistics.quantiles(t, n=100) if len(t) > 1 else t * 99
        print(f"{label:<20}{len(t):>7}{q[49]:>9.0f}{q[94]:>9.0f}{q[98]:>9.0f}{t[-1]:>9.0f}{len(errors[label]):>6}")
    p95 = statistics.quantiles(everything, n=100)[94]
    print(f"\noverall p95 {p95:.0f} ms (budget {p95_budget:.0f} ms)")
    for label, errs in errors.items():
        for e in errs[:3]:
            print(f"  {label}: {e}")
    failed = sum(len(e) for e in errors.values())
    return 1 if failed or p95 > p95_budget else 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--p95-budget-ms", type=float, default=500)
    a = ap.parse_args()
    sys.exit(asyncio.run(run(a.base, a.seconds, a.p95_budget_ms)))


if __name__ == "__main__":
    main()
