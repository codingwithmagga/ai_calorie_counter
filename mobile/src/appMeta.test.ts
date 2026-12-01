import { getAppMeta } from "./appMeta";

let mockNativeVersion: string | null = "1.0.0";

jest.mock("expo-application", () => ({
  get nativeApplicationVersion() {
    return mockNativeVersion;
  },
}));
// After an OTA update the manifest (and so expoConfig.version) comes from the
// update, not from the installed APK.
jest.mock("expo-constants", () => ({
  __esModule: true,
  default: { expoConfig: { version: "9.9.9" } },
}));
jest.mock("expo-updates", () => ({
  updateId: "u-1",
  channel: "preview",
  runtimeVersion: "fp",
}));

describe("getAppMeta", () => {
  it("takes the version from the installed APK, not from the update manifest", () => {
    mockNativeVersion = "1.0.0";
    expect(getAppMeta().version).toBe("1.0.0");
  });

  it("has no version when the native version is unknown (for example in development)", () => {
    mockNativeVersion = null;
    expect(getAppMeta().version).toBeNull();
  });

  it("reports the update id, channel and runtime version", () => {
    expect(getAppMeta()).toMatchObject({
      updateId: "u-1",
      channel: "preview",
      runtimeVersion: "fp",
    });
  });
});
