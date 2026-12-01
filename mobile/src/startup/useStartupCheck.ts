import { useCallback, useEffect, useRef, useState } from "react";
import { createApiClient, fetchAppInfo, fetchHealth } from "../api/client";
import { evaluateStartup, type StartupState } from "./evaluate";

export type StartupView = { kind: "loading" } | StartupState;

/** Runs the /health and /app-info checks; `retry` repeats them. */
export function useStartupCheck(
  apiUrl: string,
  appVersion: string | null,
): { view: StartupView; retry: () => void } {
  const [view, setView] = useState<StartupView>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);
  const latest = useRef(0);

  useEffect(() => {
    const id = ++latest.current;
    const client = createApiClient(apiUrl);
    void Promise.all([fetchHealth(client), fetchAppInfo(client)]).then(
      ([health, appInfo]) => {
        // Ignore the answer of an older attempt.
        if (id === latest.current) {
          setView(evaluateStartup(health, appInfo, appVersion));
        }
      },
    );
    return () => {
      latest.current += 1;
    };
  }, [apiUrl, appVersion, attempt]);

  const retry = useCallback(() => {
    setView({ kind: "loading" });
    setAttempt((n) => n + 1);
  }, []);
  return { view, retry };
}
