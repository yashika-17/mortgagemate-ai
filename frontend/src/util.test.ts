import { describe, expect, it } from "vitest";
import { ago, bytes, docLabel, initials, money, percent } from "./util";

describe("formatting helpers", () => {
  it("shows money in whole dollars", () => expect(money(7100)).toBe("$7,100"));
  it("shows a ratio as a percentage, and n/a when unknown", () => {
    expect(percent(0.338)).toBe("33.8%");
    expect(percent(null)).toBe("n/a");
  });
  it("describes how long ago something happened", () => {
    const now = Date.parse("2026-01-10T12:00:00Z");
    expect(ago("2026-01-10T11:59:40Z", now)).toBe("just now");
    expect(ago("2026-01-10T11:30:00Z", now)).toBe("30 min ago");
    expect(ago("2026-01-10T09:00:00Z", now)).toBe("3 h ago");
    expect(ago("2026-01-07T12:00:00Z", now)).toBe("3 d ago");
  });
  it("shows file sizes", () => {
    expect(bytes(500)).toBe("500 B");
    expect(bytes(2048)).toBe("2 KB");
    expect(bytes(3 * 1024 * 1024)).toBe("3.0 MB");
  });
  it("names documents for people, and tolerates unknown types", () => {
    expect(docLabel("w2")).toBe("W-2");
    expect(docLabel("tax_return")).toBe("tax return");
  });
  it("makes initials", () => {
    expect(initials("Maya Okafor")).toBe("MO");
    expect(initials("")).toBe("?");
  });
});
