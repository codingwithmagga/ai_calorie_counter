import type { StartupFailure } from "./evaluate";

/** Plain-language reason for a failed check; no technical detail leaks out. */
export function describeFailure(failure: StartupFailure): string {
  switch (failure.kind) {
    case "network":
      return "No connection to the server. Check your internet connection.";
    case "timeout":
      return "The server took too long to answer.";
    case "http":
      return `The server answered with an error (HTTP ${failure.status}).`;
    case "malformed":
      return "The server sent an answer this app does not understand.";
    case "own_version_unreadable":
      return "This app's own version could not be read.";
  }
}
