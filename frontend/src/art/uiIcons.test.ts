import { expect, it } from "vitest";
import { classIcon, itemIcon } from "./uiIcons";

it("reads the first class out of free text", () => {
  expect(classIcon("Ranger 3 / Rogue 2")).toBe("bow-arrow");
  expect(classIcon("Arcane trickster rogue")).toBe("hood");
  expect(classIcon("Blood Hunter")).toBe("bow-arrow");
  expect(classIcon("Chef")).toBeNull();
  expect(classIcon("")).toBeNull();
});

it("gives every item category a symbol", () => {
  expect(itemIcon("armour")).toBe("breastplate");
  expect(itemIcon("Wondrous item")).toBe("gem-pendant");
  expect(itemIcon("anything else")).toBe("knapsack");
});
