import type { ApiResult } from "../api/client";
import type { AppInfo, Health } from "../api/schemas";
import { evaluateStartup } from "./evaluate";

const healthOk: ApiResult<Health> = { ok: true, data: { status: "ok" } };
const info = (
  min: string,
  apk: string | null = "https://x.invalid/a.apk",
): ApiResult<AppInfo> => ({
  ok: true,
  data: { min_app_version: min, apk_url: apk },
});

describe("evaluateStartup", () => {
  it("is ok when the server is healthy and the app is current", () => {
    expect(evaluateStartup(healthOk, info("1.0.0"), "1.0.0")).toEqual({
      kind: "ok",
    });
  });

  it("is ok when the app is newer than the minimum", () => {
    expect(evaluateStartup(healthOk, info("1.9.0"), "1.10.0")).toEqual({
      kind: "ok",
    });
  });

  it("is outdated when the app is below the minimum, with the https link", () => {
    expect(evaluateStartup(healthOk, info("1.10.0"), "1.9.0")).toEqual({
      kind: "outdated",
      minVersion: "1.10.0",
      apkUrl: "https://x.invalid/a.apk",
    });
  });

  it("is outdated for a patch difference", () => {
    expect(evaluateStartup(healthOk, info("1.0.1"), "1.0.0").kind).toBe(
      "outdated",
    );
  });

  it("drops a link that is not https", () => {
    expect(
      evaluateStartup(
        healthOk,
        info("2.0.0", "http://x.invalid/a.apk"),
        "1.0.0",
      ),
    ).toEqual({ kind: "outdated", minVersion: "2.0.0", apkUrl: null });
  });

  it("is outdated without a link when the server has none", () => {
    expect(evaluateStartup(healthOk, info("2.0.0", null), "1.0.0")).toEqual({
      kind: "outdated",
      minVersion: "2.0.0",
      apkUrl: null,
    });
  });

  it("outdated wins even if /health failed, because the check itself succeeded", () => {
    const down: ApiResult<Health> = {
      ok: false,
      failure: { kind: "http", status: 503 },
    };
    expect(evaluateStartup(down, info("2.0.0"), "1.0.0").kind).toBe("outdated");
  });

  it("reports a /health failure", () => {
    const down: ApiResult<Health> = { ok: false, failure: { kind: "timeout" } };
    expect(evaluateStartup(down, info("1.0.0"), "1.0.0")).toEqual({
      kind: "health_failed",
      failure: { kind: "timeout" },
    });
  });

  it("never claims the app is current when the version check failed", () => {
    const failed: ApiResult<AppInfo> = {
      ok: false,
      failure: { kind: "malformed" },
    };
    expect(evaluateStartup(healthOk, failed, "1.0.0")).toEqual({
      kind: "version_check_failed",
      failure: { kind: "malformed" },
    });
  });

  it("does not claim the app is current when its own version is unreadable", () => {
    expect(evaluateStartup(healthOk, info("1.0.0"), "garbage")).toEqual({
      kind: "version_check_failed",
      failure: { kind: "own_version_unreadable" },
    });
    expect(evaluateStartup(healthOk, info("1.0.0"), null).kind).toBe(
      "version_check_failed",
    );
  });

  it("prefers the /health failure when both requests fail", () => {
    const h: ApiResult<Health> = { ok: false, failure: { kind: "network" } };
    const i: ApiResult<AppInfo> = { ok: false, failure: { kind: "network" } };
    expect(evaluateStartup(h, i, "1.0.0").kind).toBe("health_failed");
  });
});
