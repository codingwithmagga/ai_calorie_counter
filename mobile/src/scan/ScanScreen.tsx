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
        <Body>Checking camera permission...</Body>
      </Screen>
    );
  }

  if (!permission.granted) {
    return (
      <Screen>
        <Title>Camera access</Title>
        {permission.status === "undetermined" ? (
          <Body>NutriLog uses the camera only to read product barcodes.</Body>
        ) : (
          <Body>
            The camera is not allowed. Without it the app cannot scan barcodes.
          </Body>
        )}
        {permission.canAskAgain ? (
          <Button
            label="Allow camera"
            onPress={() => void requestPermission()}
          />
        ) : (
          <Button
            label="Open settings"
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
        <Title>Camera not available</Title>
        <Body>The camera is not available on this device right now.</Body>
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
          <Text style={styles.hint}>Point the camera at a barcode</Text>
        ) : (
          <>
            <Text style={styles.code} accessibilityLabel="Scanned barcode">
              {code}
            </Text>
            <Button label="Scan again" onPress={scanAgain} />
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
