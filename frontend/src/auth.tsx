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
import type {
  AuthMeResponse,
  AuthSessionResponse,
  EmailDeliveryStatus,
  EmailVerificationOutcome,
  ProvidersStatus,
  User,
} from "./types";

const ANONYMOUS_PROVIDERS: ProvidersStatus = { google: false, github: false, dev: false };
const UNKNOWN_DELIVERY: EmailDeliveryStatus = {
  configured: false,
  provider: null,
  reason: "unknown",
  note: "Email delivery status has not been loaded.",
};

interface DevLoginResponse {
  authenticated: boolean;
  user: User;
  csrf_token: string;
}

interface ShowcaseLoginResponse {
  authenticated: boolean;
  user: User;
  csrf_token: string;
  read_only: boolean;
  showcase_mode_enabled: boolean;
}

export interface ForgotPasswordResult {
  ok?: boolean;
  message?: string;
}

export interface ResetPasswordResult {
  ok: boolean;
  signed_in?: boolean;
  revoked_sessions?: number;
  message: string;
}

export interface VerifyEmailResult {
  verified: boolean;
  message: string;
}

interface AuthContextValue {
  loading: boolean;
  authenticated: boolean;
  user: User | null;
  csrfToken: string | null;
  providers: ProvidersStatus;
  demoModeEnabled: boolean;
  showcaseModeEnabled: boolean;
  readOnly: boolean;
  passwordAuthEnabled: boolean;
  registrationEnabled: boolean;
  emailDelivery: EmailDeliveryStatus;
  refresh: () => Promise<void>;
  registerAccount: (email: string, password: string, name: string) => Promise<AuthSessionResponse>;
  loginWithPassword: (email: string, password: string) => Promise<AuthSessionResponse>;
  resendVerification: () => Promise<EmailVerificationOutcome>;
  forgotPassword: (email: string) => Promise<ForgotPasswordResult>;
  resetPassword: (token: string, password: string) => Promise<ResetPasswordResult>;
  verifyEmail: (token: string) => Promise<VerifyEmailResult>;
  devLogin: (email: string, name: string) => Promise<void>;
  showcaseLogin: () => Promise<void>;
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
  const [showcaseModeEnabled, setShowcaseModeEnabled] = useState(false);
  const [readOnly, setReadOnly] = useState(false);
  const [passwordAuthEnabled, setPasswordAuthEnabled] = useState(true);
  const [registrationEnabled, setRegistrationEnabled] = useState(true);
  const [emailDelivery, setEmailDelivery] = useState<EmailDeliveryStatus>(UNKNOWN_DELIVERY);

  const clearSession = useCallback(() => {
    setAuthenticated(false);
    setUserState(null);
    setCsrfState(null);
    setCsrfToken(null);
    setReadOnly(false);
  }, []);

  const applySession = useCallback((data: AuthSessionResponse) => {
    setAuthenticated(true);
    setUserState(data.user);
    setCsrfState(data.csrf_token);
    setCsrfToken(data.csrf_token);
    setReadOnly(Boolean(data.read_only));
    if (data.showcase_mode_enabled !== undefined) {
      setShowcaseModeEnabled(Boolean(data.showcase_mode_enabled));
    }
    if (data.email_delivery) {
      setEmailDelivery(data.email_delivery);
    }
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
      setShowcaseModeEnabled(
        Boolean(data.showcase_mode_enabled ?? data.authentication?.showcase ?? false),
      );
      setReadOnly(Boolean(data.read_only));
      setPasswordAuthEnabled(
        Boolean(data.password_auth_enabled ?? data.authentication?.password ?? true),
      );
      setRegistrationEnabled(data.registration_enabled !== false);
      if (data.email_delivery) {
        setEmailDelivery(data.email_delivery);
      }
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

  const registerAccount = useCallback(
    async (email: string, password: string, name: string) => {
      const data = await apiFetch<AuthSessionResponse>("/api/auth/register", {
        method: "POST",
        json: { email, password, name },
      });
      applySession(data);
      return data;
    },
    [applySession],
  );

  const loginWithPassword = useCallback(
    async (email: string, password: string) => {
      const data = await apiFetch<AuthSessionResponse>("/api/auth/login", {
        method: "POST",
        json: { email, password },
      });
      applySession(data);
      return data;
    },
    [applySession],
  );

  const resendVerification = useCallback(async () => {
    return apiFetch<EmailVerificationOutcome>("/api/auth/resend-verification", {
      method: "POST",
      json: {},
    });
  }, []);

  const forgotPassword = useCallback(async (email: string) => {
    return apiFetch<ForgotPasswordResult>("/api/auth/forgot-password", {
      method: "POST",
      json: { email },
    });
  }, []);

  const resetPassword = useCallback(async (token: string, password: string) => {
    return apiFetch<ResetPasswordResult>("/api/auth/reset-password", {
      method: "POST",
      json: { token, password },
    });
  }, []);

  const verifyEmail = useCallback(async (token: string) => {
    return apiFetch<VerifyEmailResult>("/api/auth/verify-email", {
      method: "POST",
      json: { token },
    });
  }, []);

  const devLogin = useCallback(async (email: string, name: string) => {
    const data = await apiFetch<DevLoginResponse>("/api/auth/dev-login", {
      method: "POST",
      json: { email, name },
    });
    setAuthenticated(true);
    setUserState(data.user);
    setCsrfState(data.csrf_token);
    setCsrfToken(data.csrf_token);
    setReadOnly(false);
  }, []);

  const showcaseLogin = useCallback(async () => {
    const data = await apiFetch<ShowcaseLoginResponse>("/api/auth/showcase-login", {
      method: "POST",
      json: {},
    });
    setAuthenticated(true);
    setUserState(data.user);
    setCsrfState(data.csrf_token);
    setCsrfToken(data.csrf_token);
    setReadOnly(Boolean(data.read_only));
    setShowcaseModeEnabled(Boolean(data.showcase_mode_enabled));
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
      showcaseModeEnabled,
      readOnly,
      passwordAuthEnabled,
      registrationEnabled,
      emailDelivery,
      refresh,
      registerAccount,
      loginWithPassword,
      resendVerification,
      forgotPassword,
      resetPassword,
      verifyEmail,
      devLogin,
      showcaseLogin,
      logout,
      setUser,
      oauthLoginUrl,
    }),
    [
      loading,
      authenticated,
      user,
      csrfToken,
      providers,
      demoModeEnabled,
      showcaseModeEnabled,
      readOnly,
      passwordAuthEnabled,
      registrationEnabled,
      emailDelivery,
      refresh,
      registerAccount,
      loginWithPassword,
      resendVerification,
      forgotPassword,
      resetPassword,
      verifyEmail,
      devLogin,
      showcaseLogin,
      logout,
      setUser,
      oauthLoginUrl,
    ],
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
