import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  createApiClient,
  deleteAccount as apiDeleteAccount,
  fetchMe,
  login as apiLogin,
  logout as apiLogout,
  type ApiFailure,
} from "../api/client";
import type { User } from "../api/schemas";
import { secureTokenStore, type TokenStore } from "./tokenStore";

export type AuthState =
  | { status: "restoring" }
  | { status: "unreachable"; failure: ApiFailure }
  | { status: "signedOut"; notice?: "expired" | "deleted" }
  | { status: "signedIn"; user: User; token: string };

/** null means success. */
export type Outcome = ApiFailure | null;

export type Auth = {
  state: AuthState;
  signIn(loginName: string, password: string): Promise<Outcome>;
  /** Always signs out locally, even when the server cannot be reached. */
  signOut(): Promise<void>;
  deleteAccount(password: string): Promise<Outcome>;
  /** Call when an authenticated request answered 401. */
  sessionExpired(): void;
  retry(): void;
};

const AuthContext = createContext<Auth | null>(null);

export function useAuth(): Auth {
  const auth = useContext(AuthContext);
  if (auth === null) throw new Error("useAuth needs an AuthProvider");
  return auth;
}

export function AuthProvider({
  apiUrl,
  store = secureTokenStore,
  children,
}: {
  apiUrl: string;
  store?: TokenStore;
  children: ReactNode;
}) {
  const [state, setState] = useState<AuthState>({ status: "restoring" });
  const [attempt, setAttempt] = useState(0);
  const client = useMemo(() => createApiClient(apiUrl), [apiUrl]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const token = await store.get();
      if (token === null) {
        if (!cancelled) setState({ status: "signedOut" });
        return;
      }
      const result = await fetchMe(client, token);
      if (cancelled) return;
      if (result.ok) {
        setState({ status: "signedIn", user: result.data, token });
      } else if (
        result.failure.kind === "http" &&
        result.failure.status === 401
      ) {
        await store.clear();
        if (!cancelled) setState({ status: "signedOut", notice: "expired" });
      } else {
        // Keep the token: the server may just be unreachable right now.
        setState({ status: "unreachable", failure: result.failure });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [client, store, attempt]);

  const signIn = useCallback(
    async (loginName: string, password: string): Promise<Outcome> => {
      const result = await apiLogin(client, loginName, password);
      if (!result.ok) return result.failure;
      try {
        await store.set(result.data.token);
      } catch {
        return { kind: "malformed" }; // cannot keep the session safely
      }
      setState({
        status: "signedIn",
        user: result.data.user,
        token: result.data.token,
      });
      return null;
    },
    [client, store],
  );

  const signOut = useCallback(async () => {
    const current = state;
    if (current.status === "signedIn") {
      await apiLogout(client, current.token); // best effort
    }
    await store.clear();
    setState({ status: "signedOut" });
  }, [client, store, state]);

  const deleteAccount = useCallback(
    async (password: string): Promise<Outcome> => {
      const current = state;
      if (current.status !== "signedIn") return { kind: "network" };
      const result = await apiDeleteAccount(client, current.token, password);
      if (!result.ok) {
        if (result.failure.kind === "http" && result.failure.status === 401) {
          if (result.failure.code === "unauthenticated") {
            await store.clear();
            setState({ status: "signedOut", notice: "expired" });
          }
        }
        return result.failure;
      }
      await store.clear();
      setState({ status: "signedOut", notice: "deleted" });
      return null;
    },
    [client, store, state],
  );

  const sessionExpired = useCallback(() => {
    void store.clear();
    setState({ status: "signedOut", notice: "expired" });
  }, [store]);

  const retry = useCallback(() => {
    setState({ status: "restoring" });
    setAttempt((n) => n + 1);
  }, []);

  const value = useMemo(
    () => ({ state, signIn, signOut, deleteAccount, sessionExpired, retry }),
    [state, signIn, signOut, deleteAccount, sessionExpired, retry],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
