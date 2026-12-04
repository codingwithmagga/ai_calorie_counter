import { useRouter } from "expo-router";
import { AuthGate } from "../src/auth/AuthGate";
import { api, meta } from "../src/env";
import { StartScreen } from "../src/startup/StartScreen";
import { Body, Button, Screen, Title } from "../src/ui";

export default function Home() {
  const router = useRouter();
  if (!api.ok) {
    return (
      <Screen>
        <Title>App ist nicht eingerichtet</Title>
        <Body>{api.reason}</Body>
      </Screen>
    );
  }
  return (
    <StartScreen
      apiUrl={api.url}
      meta={meta}
      onScan={() => router.push("/scan")}
    >
      <AuthGate>
        {(name) => (
          <>
            <Title>NutriLog</Title>
            <Body>Angemeldet als {name}</Body>
            <Button
              label="Barcode scannen"
              onPress={() => router.push("/scan")}
            />
            <Button label="Konto" onPress={() => router.push("/account")} />
          </>
        )}
      </AuthGate>
    </StartScreen>
  );
}
