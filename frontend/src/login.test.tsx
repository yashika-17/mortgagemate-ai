import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import Login from "./pages/Login";
import { SessionProvider } from "./session";

afterEach(() => vi.unstubAllGlobals());

function server() {
  const calls: { path: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    calls.push({ path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    if (path === "/auth/me") return new Response(JSON.stringify({ detail: "please log in" }), { status: 401 });
    if (path === "/auth/signup") return new Response(JSON.stringify({ user_id: "u1", email: "a@example.test", name: "Ann", role: "member", active: true }), { status: 201 });
    return new Response("{}", { status: 200 });
  }));
  return calls;
}

describe("Login page", () => {
  it("offers sign-in first, and can switch to creating an account", async () => {
    server();
    render(<SessionProvider><Login /></SessionProvider>);
    expect(await screen.findByText("Welcome back")).toBeTruthy();
    expect(screen.queryByText("Your name")).toBeNull();
    fireEvent.click(screen.getByText("Create an account"));
    expect(screen.getByText("Create your account")).toBeTruthy();
    expect(screen.getByText("Your name")).toBeTruthy();
  });

  it("sign-up sends only name, e-mail and password: a person can never ask for a role", async () => {
    const calls = server();
    render(<SessionProvider><Login /></SessionProvider>);
    fireEvent.click(await screen.findByText("Create an account"));
    fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Ann" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "a@example.test" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "long enough password" } });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/auth/signup")).toBe(true));
    expect(calls.find((c) => c.path === "/auth/signup")!.body).toEqual({ name: "Ann", email: "a@example.test", password: "long enough password" });
  });
});
