import * as SecureStore from "expo-secure-store";

/** Where the session token lives. Never log or display the value. */
export type TokenStore = {
  get(): Promise<string | null>;
  set(token: string): Promise<void>;
  clear(): Promise<void>;
};

const KEY = "nutrilog_session_token";

/** Android Keystore-backed storage (expo-secure-store). */
export const secureTokenStore: TokenStore = {
  get: async () => {
    try {
      return await SecureStore.getItemAsync(KEY);
    } catch {
      return null; // unreadable storage counts as signed out
    }
  },
  set: (token) => SecureStore.setItemAsync(KEY, token),
  clear: () => SecureStore.deleteItemAsync(KEY),
};
