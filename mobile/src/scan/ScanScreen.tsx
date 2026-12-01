import { CameraView, useCameraPermissions } from "expo-camera";
import { useRef, useState } from "react";
import { Linking, StyleSheet, Text, View } from "react-native";
import { Body, Button, Screen, Title } from "../ui";
import { isBarcodeNumber } from "./barcode";

const BARCODE_TYPES = ["ean13", "ean8", "upc_a", "upc_e"] as const;

type Props = {
  onScanned?: (code: string) => void;
  /** Injected in tests. */
  openSettings?: () => void;
};

export function ScanScreen({ onScanned, openSettings }: Props) {
  const [permission, requestPermission] = useCameraPermissions();
  const [code, setCode] = useState<string | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  // The camera reports the same frame many times a second; a ref blocks
  // repeats that arrive before React has re-rendered.
  const handled = useRef(false);

  if (permission === null) {
    return (
      <Screen>
        <Body>Kameraberechtigung wird geprüft ...</Body>
      </Screen>
    );
  }

  if (!permission.granted) {
    return (
      <Screen>
        <Title>Kamerazugriff</Title>
        {permission.status === "undetermined" ? (
          <Body>
            NutriLog nutzt die Kamera nur, um Barcodes von Produkten zu lesen.
          </Body>
        ) : (
          <Body>
            Die Kamera ist nicht erlaubt. Ohne sie kann die App keine Barcodes
            scannen.
          </Body>
        )}
        {permission.canAskAgain ? (
          <Button
            label="Kamera erlauben"
            onPress={() => void requestPermission()}
          />
        ) : (
          <Button
            label="Einstellungen öffnen"
            onPress={() =>
              (openSettings ?? (() => void Linking.openSettings()))()
            }
          />
        )}
      </Screen>
    );
  }

  if (unavailable) {
    return (
      <Screen>
        <Title>Kamera nicht verfügbar</Title>
        <Body>Die Kamera ist auf diesem Gerät gerade nicht verfügbar.</Body>
      </Screen>
    );
  }

  function handleScan(result: { data: string }) {
    if (handled.current || !isBarcodeNumber(result.data)) return;
    handled.current = true;
    setCode(result.data);
    onScanned?.(result.data);
  }

  function scanAgain() {
    handled.current = false;
    setCode(null);
  }

  return (
    <View style={styles.fill}>
      <CameraView
        style={styles.fill}
        facing="back"
        barcodeScannerSettings={{ barcodeTypes: [...BARCODE_TYPES] }}
        onBarcodeScanned={code === null ? handleScan : undefined}
        onMountError={() => setUnavailable(true)}
      />
      <View style={styles.overlay}>
        {code === null ? (
          <Text style={styles.hint}>Richte die Kamera auf einen Barcode</Text>
        ) : (
          <>
            <Text style={styles.code} accessibilityLabel="Gescannter Barcode">
              {code}
            </Text>
            <Button label="Erneut scannen" onPress={scanAgain} />
          </>
        )}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  overlay: {
    position: "absolute",
    bottom: 0,
    left: 0,
    right: 0,
    alignItems: "center",
    gap: 12,
    padding: 24,
    backgroundColor: "rgba(0,0,0,0.6)",
  },
  hint: { color: "#fff", fontSize: 16 },
  code: { color: "#fff", fontSize: 28, fontWeight: "700" },
});
