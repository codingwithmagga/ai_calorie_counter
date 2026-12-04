import { getAppMeta } from "./appMeta";
import { resolveApiUrl } from "./config";

// Expo inlines EXPO_PUBLIC_* values at bundle time, so this must be a literal
// property access. Release builds accept https only.
export const api = resolveApiUrl(process.env.EXPO_PUBLIC_API_URL, __DEV__);
export const meta = getAppMeta();
