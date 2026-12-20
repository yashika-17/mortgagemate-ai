import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, setUnauthorizedHandler } from "./api";
import type { Dashboard, Me, User } from "./types";

interface Session {
  user: User | null;
  authEnabled: boolean;
  counts: Dashboard | null;       // the numbers shown in the sidebar and on the dashboard
  refreshCounts: () => void;
  login: (email: string, password: string) => Promise<void>;
  signup: (name: string, email: string, password: string) => Promise<void>;
  isMember: boolean;
  logout: () => Promise<void>;
}
const SessionContext = createContext<Session>(null as unknown as Session);
export const useSession = () => useContext(SessionContext);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [authEnabled, setAuthEnabled] = useState(true);
  const [ready, setReady] = useState(false);
  const [counts, setCounts] = useState<Dashboard | null>(null);

  const refreshCounts = useCallback(() => {
    api.get<Dashboard>("/dashboard").then(setCounts).catch(() => {});
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => { setUser(null); setCounts(null); });
    api.get<Me>("/auth/me")
      .then((me) => { setUser(me.user); setAuthEnabled(me.auth_enabled); })
      .catch(() => setUser(null))
      .finally(() => setReady(true));
  }, []);

  // Keep the sidebar numbers fresh while someone is logged in.
  useEffect(() => {
    if (!user) return;
    refreshCounts();
    const timer = setInterval(refreshCounts, 30000);
    return () => clearInterval(timer);
  }, [user, refreshCounts]);

  const login = async (email: string, password: string) => {
    setUser(await api.post<User>("/auth/login", { email, password }));
    setAuthEnabled(true);
  };
  const signup = async (name: string, email: string, password: string) => {
    setUser(await api.post<User>("/auth/signup", { name, email, password }));
    setAuthEnabled(true);
  };
  const logout = async () => {
    await api.post("/auth/logout").catch(() => {});
    setUser(null); setCounts(null);
  };

  if (!ready) return null;
  return <SessionContext.Provider value={{ user, authEnabled, counts, refreshCounts, login, signup, logout, isMember: user?.role === "member" }}>{children}</SessionContext.Provider>;
}
