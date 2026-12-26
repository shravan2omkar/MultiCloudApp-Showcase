import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { apiFetch, apiUrl, setCsrfToken, setUnauthorizedHandler } from "./api";
import type { AuthMeResponse, ProvidersStatus, User } from "./types";

const ANONYMOUS_PROVIDERS: ProvidersStatus = { google: false, github: false, dev: false };

interface DevLoginResponse {
  authenticated: boolean;
  user: User;
  csrf_token: string;
}

interface AuthContextValue {
  loading: boolean;
  authenticated: boolean;
  user: User | null;
  csrfToken: string | null;
  providers: ProvidersStatus;
  demoModeEnabled: boolean;
  refresh: () => Promise<void>;
  devLogin: (email: string, name: string) => Promise<void>;
  logout: () => Promise<void>;
  setUser: (user: User) => void;
  oauthLoginUrl: (provider: "google" | "github", next?: string) => string;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [loading, setLoading] = useState(true);
  const [authenticated, setAuthenticated] = useState(false);
  const [user, setUserState] = useState<User | null>(null);
  const [csrfToken, setCsrfState] = useState<string | null>(null);
  const [providers, setProviders] = useState<ProvidersStatus>(ANONYMOUS_PROVIDERS);
  const [demoModeEnabled, setDemoModeEnabled] = useState(true);

  const clearSession = useCallback(() => {
    setAuthenticated(false);
    setUserState(null);
    setCsrfState(null);
    setCsrfToken(null);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const data = await apiFetch<AuthMeResponse>("/api/auth/me");
      setAuthenticated(Boolean(data.authenticated && data.user));
      setUserState(data.user);
      setCsrfState(data.csrf_token);
      setCsrfToken(data.csrf_token);
      setProviders(data.providers ?? ANONYMOUS_PROVIDERS);
      setDemoModeEnabled(data.demo_mode_enabled !== false);
    } catch {
      clearSession();
    } finally {
      setLoading(false);
    }
  }, [clearSession]);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      clearSession();
    });
    return () => setUnauthorizedHandler(null);
  }, [clearSession]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const devLogin = useCallback(async (email: string, name: string) => {
    const data = await apiFetch<DevLoginResponse>("/api/auth/dev-login", {
      method: "POST",
      json: { email, name },
    });
    setAuthenticated(true);
    setUserState(data.user);
    setCsrfState(data.csrf_token);
    setCsrfToken(data.csrf_token);
  }, []);

  const logout = useCallback(async () => {
    try {
      await apiFetch<{ ok: boolean }>("/api/auth/logout", { method: "POST" });
    } finally {
      clearSession();
    }
  }, [clearSession]);

  const setUser = useCallback((next: User) => {
    setUserState(next);
  }, []);

  const oauthLoginUrl = useCallback((provider: "google" | "github", next = "/app") => {
    const safeNext = next.startsWith("/") && !next.startsWith("//") ? next : "/app";
    return apiUrl(`/api/auth/${provider}/login?next=${encodeURIComponent(safeNext)}`);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      loading,
      authenticated,
      user,
      csrfToken,
      providers,
      demoModeEnabled,
      refresh,
      devLogin,
      logout,
      setUser,
      oauthLoginUrl,
    }),
    [loading, authenticated, user, csrfToken, providers, demoModeEnabled, refresh, devLogin, logout, setUser, oauthLoginUrl],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
