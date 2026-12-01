import { resolveApiUrl, safeHttpsUrl } from "./config";

describe("resolveApiUrl", () => {
  it("accepts https in release builds and trims trailing slashes", () => {
    expect(resolveApiUrl(" https://api.example.invalid// ", false)).toEqual({
      ok: true,
      url: "https://api.example.invalid",
    });
  });

  it("rejects http in release builds", () => {
    const result = resolveApiUrl("http://192.168.1.5:8000", false);
    expect(result.ok).toBe(false);
  });

  it("allows http in development", () => {
    expect(resolveApiUrl("http://192.168.1.5:8000", true)).toEqual({
      ok: true,
      url: "http://192.168.1.5:8000",
    });
  });

  it.each([
    undefined,
    "",
    "   ",
    "ftp://x.invalid",
    "api.example.invalid",
    "https://",
    "javascript:alert(1)",
  ])("rejects %j in both modes", (value) => {
    expect(resolveApiUrl(value, false).ok).toBe(false);
    expect(resolveApiUrl(value, true).ok).toBe(false);
  });
});

describe("safeHttpsUrl", () => {
  it("passes https links", () => {
    expect(safeHttpsUrl("https://example.invalid/a.apk")).toBe(
      "https://example.invalid/a.apk",
    );
  });

  it.each([
    null,
    "",
    "http://example.invalid/a.apk",
    "intent://x#Intent;end",
    "javascript:alert(1)",
    "file:///sdcard/a.apk",
    "https://",
    "https:// bad",
  ])("blocks %j", (url) => {
    expect(safeHttpsUrl(url)).toBeNull();
  });
});
