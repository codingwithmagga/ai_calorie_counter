import * as Application from "expo-application";
import * as Updates from "expo-updates";

export type AppMeta = {
  version: string | null;
  updateId: string | null;
  channel: string | null;
  runtimeVersion: string | null;
};

/**
 * What this installed app is. The version is the one baked into the installed
 * APK. `expoConfig.version` is not used: after an over-the-air update it comes
 * from the update's manifest, so an old APK would claim to be new and the
 * minimum-version check would never trigger. It is null where no native
 * version exists (for example in development); the start screen then says it
 * cannot tell whether the app is current.
 */
export function getAppMeta(): AppMeta {
  return {
    version: Application.nativeApplicationVersion ?? null,
    updateId: Updates.updateId ?? null,
    channel: Updates.channel ?? null,
    runtimeVersion: Updates.runtimeVersion ?? null,
  };
}
