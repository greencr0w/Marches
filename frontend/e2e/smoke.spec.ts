import { type BrowserContext, type Page, devices, expect, test } from "@playwright/test";

// One story through the app: a DM sets up a campaign and a map, a player joins, makes a character,
// signs up for an adventure and sees only the part of the map the DM revealed.

const run = Date.now().toString(36);

async function signIn(page: Page, name: string) {
  await page.goto("/");
  await page.getByPlaceholder("Any name").fill(name);
  await page.getByPlaceholder("Any name").press("Enter");
  await expect(page.getByText(name).first()).toBeVisible();
}

/** Calls the API as whoever is signed in to this browser context. */
async function api<T>(ctx: BrowserContext, method: string, path: string, body?: unknown): Promise<T> {
  const csrf = (await ctx.cookies()).find((c) => c.name === "marches_csrf")?.value ?? "";
  const r = await ctx.request.fetch(`/api${path}`, { method, data: body, headers: { "x-csrf-token": csrf } });
  expect(r.ok(), `${method} ${path}: ${await r.text()}`).toBeTruthy();
  return r.status() === 204 ? (undefined as T) : r.json();
}

test("DM and player main flows", async ({ browser }) => {
  // ---- DM: campaign (the first account to sign in is the site admin) ------------------------
  const dmCtx = await browser.newContext();
  const dm = await dmCtx.newPage();
  await signIn(dm, `dm-${run}`);
  const camp = await api<{ id: string; join_code: string }>(dmCtx, "POST", "/campaigns", { name: `Marches ${run}` });
  await api(dmCtx, "PATCH", `/campaigns/${camp.id}`, { char_auto_approve: true });

  // ---- DM: paint a stroke on the map, then reveal it ----------------------------------------
  await dm.goto(`/c/${camp.id}/map`);
  await dm.locator("aside").getByTitle("Forest", { exact: true }).click();
  const box = (await dm.locator("svg[role=application]").boundingBox())!;
  const batch = dm.waitForResponse((r) => r.url().includes("/cells/batch"));
  await dm.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await dm.mouse.down();
  for (let i = 1; i <= 6; i++) await dm.mouse.move(box.x + box.width / 2 + i * 20, box.y + box.height / 2);
  await dm.mouse.up();
  expect((await batch).ok()).toBeTruthy();
  const mapId = (await api<{ id: string }[]>(dmCtx, "GET", `/campaigns/${camp.id}/maps`))[0].id;
  const painted = (await api<{ cells: { q: number; r: number }[] }>(dmCtx, "GET", `/maps/${mapId}`)).cells;
  expect(painted.length).toBeGreaterThanOrEqual(3);

  // ---- DM: places sit on top of terrain; the palette has no town or dungeon tiles ------------
  await expect(dm.locator("aside").getByTitle("Village", { exact: true })).toHaveCount(0);
  await dm.getByRole("button", { name: "Places", exact: true }).click();
  await dm.getByRole("radio", { name: "Cave", exact: true }).click();
  const placed = dm.waitForResponse((r) => r.url().endsWith(`/maps/${mapId}/markers`) && r.request().method() === "POST");
  await dm.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  const cave = (await (await placed).json()) as { id: string; symbol: string; kind: string; label: string };
  expect(cave).toMatchObject({ symbol: "cave", kind: "dungeon", label: "Cave" });
  await api(dmCtx, "DELETE", `/markers/${cave.id}`);
  await dm.getByRole("button", { name: "Paint", exact: true }).click();

  await dm.getByRole("button", { name: "Undo" }).click();
  await expect.poll(async () => (await api<{ cells: unknown[] }>(dmCtx, "GET", `/maps/${mapId}`)).cells.length).toBe(0);
  await api(dmCtx, "POST", `/maps/${mapId}/cells/batch`, {
    set: painted.slice(0, 2).map((c) => ({ ...c, visibility: "revealed", tile_id: null })),
    clear: [],
  });
  await api(dmCtx, "POST", `/maps/${mapId}/cells/batch`, {
    set: painted.slice(2).map((c) => ({ ...c, visibility: "unknown", tile_id: null })),
    clear: [],
  });

  // ---- DM: a picture map (a town plan) with a pin --------------------------------------------
  // 1x1 PNG: the pin flow doesn't care what the picture shows.
  const tinyPng = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64");
  await dm.getByTitle("New map").click();
  await dm.getByLabel("New map name").fill("Thornwick");
  await dm.getByText("Picture with pins").click();
  await dm.getByLabel("Map picture").setInputFiles({ name: "town.png", mimeType: "image/png", buffer: tinyPng });
  await dm.getByRole("button", { name: "Create map" }).click();
  await dm.getByRole("button", { name: "+ Add pin" }).click();
  const pic = (await dm.locator("svg[role=application]").boundingBox())!;
  await dm.mouse.click(pic.x + pic.width / 2, pic.y + pic.height / 2);
  await dm.getByLabel("Marker name").fill("Old well");
  await dm.getByRole("button", { name: "Add", exact: true }).click();
  await expect(dm.locator("aside").getByText("Old well").first()).toBeVisible();

  // ---- DM: an adventure with two seats --------------------------------------------------------
  const start = new Date(Date.now() + 3 * 86_400_000).toISOString().slice(0, 10) + "T19:30";
  const adv = await api<{ id: string }>(dmCtx, "POST", `/campaigns/${camp.id}/adventures`, {
    title: "Into the Barrow", starts_at_local: start, max_players: 2, min_players: 1, publish: "now",
  });

  // ---- Player: join, make a character, sign up --------------------------------------------
  const pCtx = await browser.newContext();
  const player = await pCtx.newPage();
  await signIn(player, `player-${run}`);
  await player.getByPlaceholder(/invite code/i).fill(camp.join_code);
  await player.getByRole("button", { name: /join/i }).click();
  await expect(player).toHaveURL(new RegExp(`/c/${camp.id}`));

  await player.goto(`/c/${camp.id}/characters/new`);
  await player.getByLabel(/name/i).first().fill("Wren");
  await player.getByRole("button", { name: /create|save/i }).click();
  await expect(player.getByText("Wren").first()).toBeVisible();

  await player.goto(`/c/${camp.id}/adventures/${adv.id}`);
  await player.getByRole("button", { name: "Sign up" }).click();
  await expect(player.getByText("Confirmed").first()).toBeVisible();

  // Players can't open the new-adventure form.
  await player.goto(`/c/${camp.id}/adventures/new`);
  await expect(player).toHaveURL(new RegExp(`/c/${camp.id}/adventures$`));

  // ---- Player: the map shows only the two revealed hexes -----------------------------------
  const view = await api<{ cells: unknown[] }>(pCtx, "GET", `/maps/${mapId}`);
  expect(view.cells).toHaveLength(2);
  await player.goto(`/c/${camp.id}/map`);
  await expect(player.locator("svg[role=application]")).toBeVisible();
  await expect(player).toHaveTitle(/World map/);
  // Player cartography: mark a suspected site on an explored hex and send it to the DMs.
  await player.getByRole("button", { name: "Mark a suspected site" }).click();
  await player.locator("svg[role=application]").press("Enter");
  await player.getByLabel("Sketch name").fill("Wolf den");
  await player.getByRole("button", { name: "Send to DMs" }).click();
  await expect(player.getByText("(site, waiting for a DM)")).toBeVisible();
  // Saving a picture gives a real PNG of what the player can see.
  await player.getByText("Save picture", { exact: true }).click();
  const download = player.waitForEvent("download");
  await player.getByRole("button", { name: "PNG image" }).click();
  const png = await (await download).createReadStream();
  const head: Buffer = await new Promise((resolve) => png.once("data", (b) => resolve(b as Buffer)));
  expect(head.subarray(0, 8).toString("hex")).toBe("89504e470d0a1a0a");

  // ---- Phone: the campaign menu folds away -------------------------------------------------
  const phone = await browser.newContext({ ...devices["iPhone 13"], storageState: await pCtx.storageState() });
  const mobile = await phone.newPage();
  await mobile.goto(`/c/${camp.id}`);
  const menu = mobile.getByRole("button", { name: "Menu" });
  const navLink = mobile.getByRole("link", { name: "Adventures", exact: true });
  await expect(menu).toBeVisible();
  await expect(navLink).toBeHidden();
  await menu.click();
  await navLink.click();
  await expect(mobile).toHaveURL(new RegExp(`/c/${camp.id}/adventures`));
});

test("Economy: hand-outs, use, shops and trades", async ({ browser }) => {
  // Same DM name as above: the site admin, who may create campaigns.
  const dmCtx = await browser.newContext();
  const dm = await dmCtx.newPage();
  await signIn(dm, `dm-${run}`);
  const camp = await api<{ id: string; join_code: string }>(dmCtx, "POST", "/campaigns", { name: `Market ${run}` });
  await api(dmCtx, "PATCH", `/campaigns/${camp.id}`, { char_auto_approve: true });

  const pCtx = await browser.newContext();
  const player = await pCtx.newPage();
  await signIn(player, `shopper-${run}`);
  await api(pCtx, "POST", "/campaigns/join", { code: camp.join_code });
  const ch = await api<{ id: string }>(pCtx, "POST", `/campaigns/${camp.id}/characters`, { name: "Moss" });

  // DM: add an item to the catalogue, then give two to the character.
  await dm.goto(`/c/${camp.id}/market`);
  await dm.getByRole("button", { name: "Item catalogue" }).click();
  await dm.getByRole("button", { name: "New item" }).click();
  await dm.getByPlaceholder("Name").fill("Potion of Healing");
  await dm.getByText("Used up when used").click();
  await dm.getByRole("button", { name: "Add to catalogue" }).click();
  await expect(dm.getByRole("button", { name: "Potion of Healing" })).toBeVisible();

  await dm.goto(`/c/${camp.id}/characters/${ch.id}`);
  await dm.getByText("DM: give items or coins").click();
  await dm.getByLabel("Add an item").selectOption({ label: "Potion of Healing" });
  await dm.getByRole("button", { name: "Add", exact: true }).click();
  await dm.getByLabel("How many Potion of Healing").fill("2");
  await dm.getByPlaceholder("Reason, shown in the history").fill("Found in the barrow");
  await dm.getByRole("button", { name: "Give to Moss" }).click();
  await expect(dm.getByText("× 2")).toBeVisible();

  // Player: sees it, drinks one.
  await player.goto(`/c/${camp.id}/characters/${ch.id}`);
  await player.getByRole("button", { name: "Potion of Healing" }).click();
  await player.getByRole("button", { name: "Use", exact: true }).click();
  await expect(player.getByText("× 2")).toBeHidden();
  const inv = await api<{ holdings: { quantity: number }[] }>(pCtx, "GET", `/characters/${ch.id}/inventory`);
  expect(inv.holdings[0].quantity).toBe(1);

  // DM opens a shop with rope; the player buys two with gold from the DM.
  const rope = await api<{ id: string }>(dmCtx, "POST", `/campaigns/${camp.id}/items`, { name: "Rope", value: 3 });
  const shop = await api<{ id: string }>(dmCtx, "POST", `/campaigns/${camp.id}/shops`, { name: "Harbour Chandler" });
  await api(dmCtx, "POST", `/shops/${shop.id}/stock`, { item_id: rope.id, stock: 5 });
  await api(dmCtx, "POST", `/characters/${ch.id}/inventory/grant`, { currencies: { gp: 10 }, reason: "Wages" });
  await player.goto(`/c/${camp.id}/market`);
  await expect(player.getByText("Purse: 10 gp")).toBeVisible();
  await player.getByLabel("How many Rope").fill("2");
  await player.getByRole("button", { name: "Buy" }).click();
  await expect(player.getByText("3 left")).toBeVisible();
  await expect(player.getByText("Purse: 4 gp")).toBeVisible();

  // A second player; Moss offers a rope for 2 gp and they accept.
  const p2Ctx = await browser.newContext();
  const p2 = await p2Ctx.newPage();
  await signIn(p2, `buyer-${run}`);
  await api(p2Ctx, "POST", "/campaigns/join", { code: camp.join_code });
  const fern = await api<{ id: string }>(p2Ctx, "POST", `/campaigns/${camp.id}/characters`, { name: "Fern" });
  await api(dmCtx, "POST", `/characters/${fern.id}/inventory/grant`, { currencies: { gp: 5 }, reason: "Wages" });

  await player.goto(`/c/${camp.id}/market?tab=trades`);
  await player.getByRole("button", { name: "New offer" }).click();
  await player.getByLabel("Trade with").selectOption({ label: `Fern (buyer-${run})` });
  await player.locator("fieldset", { hasText: "You give" }).locator("label", { hasText: "Rope" }).locator("input").fill("1");
  await player.locator("fieldset", { hasText: "You ask for" }).locator("label", { hasText: "Gold" }).locator("input").fill("2");
  await player.getByRole("button", { name: "Send offer" }).click();
  await expect(player.getByText("Waiting")).toBeVisible();

  await p2.goto(`/c/${camp.id}/market?tab=trades`);
  await p2.getByRole("button", { name: "Accept" }).click();
  await expect(p2.getByText("No open offers.")).toBeVisible();
  const fernInv = await api<{ holdings: { item: { name: string }; quantity: number }[] }>(p2Ctx, "GET", `/characters/${fern.id}/inventory`);
  expect(fernInv.holdings.map((h) => [h.item.name, h.quantity])).toEqual([["Rope", 1]]);
});
