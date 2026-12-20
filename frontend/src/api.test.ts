import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, describeDetail, setUnauthorizedHandler } from "./api";

function reply(status: number, body: unknown) {
  return vi.fn().mockResolvedValue(new Response(body === undefined ? null : JSON.stringify(body), { status }));
}
afterEach(() => { vi.unstubAllGlobals(); setUnauthorizedHandler(() => {}); });

describe("describeDetail", () => {
  it("passes plain messages through", () => expect(describeDetail("Wrong e-mail or password")).toBe("Wrong e-mail or password"));
  it("turns form errors into one readable sentence", () => {
    expect(describeDetail([{ loc: ["body", "email"], msg: "not valid" }])).toBe("email: not valid");
  });
  it("has a safe fallback", () => expect(describeDetail(undefined)).toBe("Something went wrong"));
});

describe("api", () => {
  it("returns parsed JSON and sends cookies to the same site only", async () => {
    const fetchMock = reply(200, { ok: 1 });
    vi.stubGlobal("fetch", fetchMock);
    expect(await api.get("/dashboard")).toEqual({ ok: 1 });
    expect(fetchMock.mock.calls[0][1].credentials).toBe("same-origin");
  });

  it("raises the server's own message", async () => {
    vi.stubGlobal("fetch", reply(409, { detail: "This draft was already decided" }));
    await expect(api.post("/drafts/x/approve")).rejects.toMatchObject({ status: 409, message: "This draft was already decided" });
  });

  it("tells the app to show the login page when the session ends", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    vi.stubGlobal("fetch", reply(401, { detail: "Please sign in" }));
    await expect(api.get("/borrowers")).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledOnce();
  });

  it("does not treat a wrong password as an expired session", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    vi.stubGlobal("fetch", reply(401, { detail: "Wrong e-mail or password" }));
    await expect(api.post("/auth/login", {})).rejects.toThrow("Wrong e-mail or password");
    expect(handler).not.toHaveBeenCalled();
  });

  it("handles an empty 204 answer", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 204 })));
    expect(await api.post("/auth/logout")).toBeUndefined();
  });

  it("explains a network failure in plain words", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(api.get("/health")).rejects.toThrow("Cannot reach the server");
  });
});
