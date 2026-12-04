import { Stack } from "expo-router";
import { AuthProvider } from "../src/auth/AuthProvider";
import { api } from "../src/env";

export default function RootLayout() {
  const stack = (
    <Stack>
      <Stack.Screen name="index" options={{ title: "NutriLog" }} />
      <Stack.Screen name="scan" options={{ title: "Barcode scannen" }} />
      <Stack.Screen name="account" options={{ title: "Konto" }} />
    </Stack>
  );
  return api.ok ? <AuthProvider apiUrl={api.url}>{stack}</AuthProvider> : stack;
}
