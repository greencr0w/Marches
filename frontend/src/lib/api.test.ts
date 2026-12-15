import { describe, expect, it } from "vitest";
import { errorMessage } from "./api";

describe("errorMessage", () => {
  it("passes plain messages through", () => {
    expect(errorMessage({ detail: "Adventure is full" }, "x")).toBe("Adventure is full");
  });

  it("turns validation lists into a sentence", () => {
    const detail = [
      { loc: ["body", "max_players"], msg: "Input should be greater than 0" },
      { loc: ["body", "title"], msg: "Value error, Title is required" },
    ];
    expect(errorMessage({ detail }, "x", 422)).toBe(
      "max players: Input should be greater than 0; title: Title is required",
    );
  });

  it("adds the error id to server faults only", () => {
    expect(errorMessage({ detail: "Something went wrong", request_id: "abc12345" }, "x", 500)).toBe(
      "Something went wrong (error id abc12345)",
    );
    expect(errorMessage({ detail: "Clashed", request_id: "abc12345" }, "x", 409)).toBe("Clashed");
  });

  it("falls back on odd bodies", () => {
    expect(errorMessage(null, "Bad Gateway")).toBe("Bad Gateway");
    expect(errorMessage({}, "Bad Gateway")).toBe("Bad Gateway");
  });
});
