import { Stack } from "expo-router";

export default function RootLayout() {
  return (
    <Stack>
      <Stack.Screen name="index" options={{ title: "NutriLog" }} />
      <Stack.Screen name="scan" options={{ title: "Barcode scannen" }} />
    </Stack>
  );
}
