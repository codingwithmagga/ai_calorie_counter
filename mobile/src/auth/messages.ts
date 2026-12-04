import type { ApiFailure } from "../api/client";

/** Plain-language reason for a failed sign-in or account request. */
export function describeAuthFailure(failure: ApiFailure): string {
  switch (failure.kind) {
    case "network":
      return "Keine Verbindung zum Server. Prüfe deine Internetverbindung.";
    case "timeout":
      return "Der Server antwortet zu langsam. Versuche es gleich noch einmal.";
    case "malformed":
      return "Der Server hat eine Antwort geschickt, die die App nicht versteht.";
    case "http":
      if (failure.code === "invalid_credentials")
        return "Name oder Passwort stimmen nicht.";
      if (failure.code === "rate_limited" || failure.status === 429)
        return "Zu viele Versuche. Warte ein paar Minuten und versuche es dann erneut.";
      return `Der Server meldet einen Fehler (HTTP ${failure.status}).`;
  }
}
