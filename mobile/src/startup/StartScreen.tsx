import { ActivityIndicator, Linking, StyleSheet, Text } from "react-native";
import type { AppMeta } from "../appMeta";
import { safeHttpsUrl } from "../config";
import { Body, Button, Screen, Title } from "../ui";
import { describeFailure } from "./messages";
import { useStartupCheck } from "./useStartupCheck";

type Props = {
  apiUrl: string;
  meta: AppMeta;
  onScan: () => void;
  /** Injected in tests; only ever called with an https URL. */
  openUrl?: (url: string) => void;
};

export function StartScreen({ apiUrl, meta, onScan, openUrl }: Props) {
  const { view, retry } = useStartupCheck(apiUrl, meta.version);

  return (
    <Screen>
      {view.kind === "loading" && (
        <>
          <ActivityIndicator accessibilityLabel="Loading" size="large" />
          <Body>Checking the server...</Body>
        </>
      )}

      {view.kind === "ok" && (
        <>
          <Title>NutriLog</Title>
          <Body>Server reachable. The app is up to date.</Body>
          <Button label="Scan a barcode" onPress={onScan} />
        </>
      )}

      {view.kind === "outdated" && (
        <>
          <Title>Please install the new version</Title>
          <Body>
            This app ({meta.version}) is older than the minimum version{" "}
            {view.minVersion}.
          </Body>
          {view.apkUrl !== null ? (
            <Button
              label="Download the new version"
              onPress={() => open(view.apkUrl, openUrl)}
            />
          ) : (
            <Body>
              There is no download link right now. Ask the person who runs the
              server.
            </Body>
          )}
        </>
      )}

      {view.kind === "health_failed" && (
        <>
          <Title>Cannot reach the server</Title>
          <Body>{describeFailure(view.failure)}</Body>
          <Button label="Try again" onPress={retry} />
        </>
      )}

      {view.kind === "version_check_failed" && (
        <>
          <Title>Could not check for a new version</Title>
          <Body>
            {describeFailure(view.failure)} The app cannot tell whether it is up
            to date.
          </Body>
          <Button label="Try again" onPress={retry} />
        </>
      )}

      <Text style={styles.meta}>
        Version {meta.version ?? "unknown"} - update{" "}
        {meta.updateId ?? "none (built-in)"}
      </Text>
    </Screen>
  );
}

function open(url: string | null, openUrl?: (url: string) => void): void {
  const safe = safeHttpsUrl(url);
  if (safe === null) return; // never open anything but https
  if (openUrl) openUrl(safe);
  else void Linking.openURL(safe);
}

const styles = StyleSheet.create({
  meta: { position: "absolute", bottom: 16, fontSize: 12, color: "#666" },
});
