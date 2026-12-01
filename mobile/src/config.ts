export type ApiUrlResult =
  { ok: true; url: string } | { ok: false; reason: string };

const HTTPS = /^https:\/\/[^\s/?#]+/i;
const HTTP = /^http:\/\/[^\s/?#]+/i;

/**
 * Validate the API base URL (EXPO_PUBLIC_API_URL).
 * Release builds accept https only; plain http is allowed for local
 * development (`dev` true) so the app can talk to a laptop on the LAN.
 */
export function resolveApiUrl(
  raw: string | undefined,
  dev: boolean,
): ApiUrlResult {
  const value = raw?.trim();
  if (!value) {
    return { ok: false, reason: "EXPO_PUBLIC_API_URL ist nicht gesetzt." };
  }
  if (HTTPS.test(value) || (dev && HTTP.test(value))) {
    return { ok: true, url: value.replace(/\/+$/, "") };
  }
  return {
    ok: false,
    reason: dev
      ? "EXPO_PUBLIC_API_URL muss mit http:// oder https:// beginnen."
      : "EXPO_PUBLIC_API_URL muss in diesem Build mit https:// beginnen.",
  };
}

/** Return the URL only if it is an https link; anything else is never opened. */
export function safeHttpsUrl(url: string | null): string | null {
  return url !== null && HTTPS.test(url) ? url : null;
}
