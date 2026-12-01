import Constants from "expo-constants";
import * as Updates from "expo-updates";

export type AppMeta = {
  version: string | null;
  updateId: string | null;
  channel: string | null;
  runtimeVersion: string | null;
};

/** What this installed app is: version from the build, update id from OTA. */
export function getAppMeta(): AppMeta {
  return {
    version: Constants.expoConfig?.version ?? null,
    updateId: Updates.updateId ?? null,
    channel: Updates.channel ?? null,
    runtimeVersion: Updates.runtimeVersion ?? null,
  };
}
