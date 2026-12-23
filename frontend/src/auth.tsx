import { createContext, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, clearToken, getToken, setToken, setUnauthorizedHandler } from "./api";

export type AuthUser = {
  id: number;
  username: string;
  display_name: string;
  role: string;
  is_active: boolean;
  must_change_password?: boolean;
  teacher_subject_id?: number | null;
  teacher_subject_name?: string | null;
  permissions?: Record<string, string[]>;
  hidden_menus?: string[];
};

type AuthContextValue = {
  user: AuthUser | null;
  ready: boolean;
  connectionError: string;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [ready, setReady] = useState(false);
  const [connectionError,setConnectionError]=useState('');
  const generation = useRef(0);
  const refreshUser = async () => {
    const token = getToken(), request = generation.current;
    if (!token) return;
    const row = await api.get<AuthUser>("/api/auth/me");
    if (request === generation.current && token === getToken()) {setUser(row);setConnectionError('');}
  };

  // A token the server no longer accepts has to clear the signed-in user too,
  // or the app keeps rendering a shell whose every request fails.
  useEffect(() => {
    setUnauthorizedHandler(() => { generation.current++; setUser(null); setReady(true); });
    return () => setUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    if (!getToken()) {
      setReady(true);
      return;
    }
    const token = getToken(), request = ++generation.current;
    let active = true;
    setToken(token);
    api
      .get("/api/auth/me")
      .then((row) => { if (active && request === generation.current && token === getToken()) setUser(row as AuthUser); })
      .catch(() => {
        // A temporary connection failure must not destroy a valid saved session.
        if (active && request === generation.current) {setUser(null);if(getToken())setConnectionError('Could not reconnect to your account. Check the connection and retry.');}
      })
      .finally(() => { if (active) setReady(true); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!user) return;
    const update = () => { void refreshUser().catch(() => {}); };
    const timer = window.setInterval(update, 60000);
    window.addEventListener('focus', update);
    return () => { window.clearInterval(timer); window.removeEventListener('focus', update); };
  }, [user?.id]);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      ready,
      connectionError,
      login: async (username: string, password: string) => {
        const request = ++generation.current;
        const res = await api.post<{ token: string; user: AuthUser }>("/api/auth/login", { username, password });
        if (request !== generation.current) return;
        setToken(String(res.token || ""));
        setUser(res.user as AuthUser);
        setConnectionError('');
      },
      logout: async () => {
        generation.current++;
        const pending = api.post("/api/auth/logout");
        clearToken();
        setUser(null);
        setConnectionError('');
        try {
          await pending;
        } catch {
          /* ignore */
        }
      },
      refresh: async () => {
        await refreshUser();
      },
    }),
    [user, ready, connectionError],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
