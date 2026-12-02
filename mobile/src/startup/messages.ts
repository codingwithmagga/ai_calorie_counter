import type { StartupFailure } from "./evaluate";

/** Plain-language reason for a failed check; no technical detail leaks out. */
export function describeFailure(failure: StartupFailure): string {
  switch (failure.kind) {
    case "network":
      return "Keine Verbindung zum Server. Prüfe deine Internetverbindung.";
    case "timeout":
      return "Der Server antwortet zu langsam.";
    case "http":
      return `Der Server meldet einen Fehler (HTTP ${failure.status}).`;
    case "malformed":
      return "Der Server hat eine Antwort geschickt, die die App nicht versteht.";
    case "own_version_unreadable":
      return "Die Version dieser App konnte nicht gelesen werden.";
  }
}
