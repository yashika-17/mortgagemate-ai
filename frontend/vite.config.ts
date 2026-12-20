import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In development the page runs on :5173 and the API on :8000. Forwarding the API paths makes the browser
// think both are one site, so the login cookie just works and no CORS setup is needed.
const API = "http://127.0.0.1:8000";
const forwarded = ["/auth", "/borrowers", "/drafts", "/outbox", "/dashboard", "/users", "/policy", "/mail", "/reminders", "/summary", "/health"];

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: Object.fromEntries(forwarded.map((path) => [path, API])) },
  test: { environment: "jsdom", globals: true },
});
