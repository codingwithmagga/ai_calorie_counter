import type { ReactNode } from "react";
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
  /** Shown instead of the default content once the checks pass. */
  children?: ReactNode;
};

export function StartScreen({
  apiUrl,
  meta,
  onScan,
  openUrl,
  children,
}: Props) {
  const { view, retry } = useStartupCheck(apiUrl, meta.version);

  return (
    <Screen>
      {view.kind === "loading" && (
        <>
          <ActivityIndicator accessibilityLabel="Lädt" size="large" />
          <Body>Server wird geprüft ...</Body>
        </>
      )}

      {view.kind === "ok" && children !== undefined && children}

      {view.kind === "ok" && children === undefined && (
        <>
          <Title>NutriLog</Title>
          <Body>Server erreichbar. Die App ist aktuell.</Body>
          <Button label="Barcode scannen" onPress={onScan} />
        </>
      )}

      {view.kind === "outdated" && (
        <>
          <Title>Bitte installiere die neue Version</Title>
          <Body>
            Diese App ({meta.version}) ist älter als die Mindestversion{" "}
            {view.minVersion}.
          </Body>
          {view.apkUrl !== null ? (
            <Button
              label="Neue Version herunterladen"
              onPress={() => open(view.apkUrl, openUrl)}
            />
          ) : (
            <Body>
              Es gibt gerade keinen Download-Link. Frag die Person, die den
              Server betreibt.
            </Body>
          )}
        </>
      )}

      {view.kind === "health_failed" && (
        <>
          <Title>Server nicht erreichbar</Title>
          <Body>{describeFailure(view.failure)}</Body>
          <Button label="Erneut versuchen" onPress={retry} />
        </>
      )}

      {view.kind === "version_check_failed" && (
        <>
          <Title>Versionsprüfung nicht möglich</Title>
          <Body>
            {describeFailure(view.failure)} Die App kann nicht feststellen, ob
            sie aktuell ist.
          </Body>
          <Button label="Erneut versuchen" onPress={retry} />
        </>
      )}

      <Text style={styles.meta}>
        Version {meta.version ?? "unbekannt"} - Update{" "}
        {meta.updateId ?? "keines (eingebaut)"}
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
