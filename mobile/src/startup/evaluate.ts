import { safeHttpsUrl } from "../config";
import type { ApiFailure, ApiResult } from "../api/client";
import type { AppInfo, Health } from "../api/schemas";
import { compareVersions, parseVersion } from "../version";

export type StartupFailure = ApiFailure | { kind: "own_version_unreadable" };

export type StartupState =
  | { kind: "ok" }
  | { kind: "outdated"; minVersion: string; apkUrl: string | null }
  | { kind: "health_failed"; failure: ApiFailure }
  | { kind: "version_check_failed"; failure: StartupFailure };

/**
 * Combine the two startup requests into one screen state.
 * The app only says "ok" when both succeeded and the app version is known to
 * be at least the minimum; a failed check is never reported as up to date.
 */
export function evaluateStartup(
  health: ApiResult<Health>,
  appInfo: ApiResult<AppInfo>,
  appVersion: string | null,
): StartupState {
  const own = appVersion === null ? null : parseVersion(appVersion);

  if (appInfo.ok && own !== null) {
    const min = parseVersion(appInfo.data.min_app_version);
    if (min !== null && compareVersions(own, min) < 0) {
      return {
        kind: "outdated",
        minVersion: appInfo.data.min_app_version,
        apkUrl: safeHttpsUrl(appInfo.data.apk_url),
      };
    }
  }
  if (!health.ok) {
    return { kind: "health_failed", failure: health.failure };
  }
  if (!appInfo.ok) {
    return { kind: "version_check_failed", failure: appInfo.failure };
  }
  if (own === null) {
    return {
      kind: "version_check_failed",
      failure: { kind: "own_version_unreadable" },
    };
  }
  return { kind: "ok" };
}
