import { useRouter } from "expo-router";
import { getAppMeta } from "../src/appMeta";
import { resolveApiUrl } from "../src/config";
import { StartScreen } from "../src/startup/StartScreen";
import { Body, Screen, Title } from "../src/ui";

// Expo inlines EXPO_PUBLIC_* values at bundle time, so this must be a literal
// property access. Release builds accept https only.
const api = resolveApiUrl(process.env.EXPO_PUBLIC_API_URL, __DEV__);
const meta = getAppMeta();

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
    />
  );
}
