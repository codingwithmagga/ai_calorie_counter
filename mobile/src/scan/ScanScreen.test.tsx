import { act, render, screen, userEvent } from "@testing-library/react-native";
import { View as MockView } from "react-native";
import { ScanScreen } from "./ScanScreen";

type Permission = {
  granted: boolean;
  canAskAgain: boolean;
  status: string;
} | null;

const mockRequest = jest.fn();
let mockPermission: Permission = null;
let mockCameraProps: {
  onBarcodeScanned?: (r: { data: string; type: string }) => void;
  onMountError?: (e: { message: string }) => void;
  barcodeScannerSettings?: { barcodeTypes: string[] };
} = {};

jest.mock("expo-camera", () => {
  return {
    useCameraPermissions: () => [mockPermission, mockRequest],
    CameraView: (props: typeof mockCameraProps) => {
      mockCameraProps = props;
      return <MockView testID="camera" />;
    },
  };
});

const granted = { granted: true, canAskAgain: true, status: "granted" };
const denied = { granted: false, canAskAgain: true, status: "denied" };
const blocked = { granted: false, canAskAgain: false, status: "denied" };
const undetermined = {
  granted: false,
  canAskAgain: true,
  status: "undetermined",
};

beforeEach(() => {
  mockRequest.mockReset();
  mockCameraProps = {};
  mockPermission = null;
});

async function scan(data: string, type = "ean13") {
  await act(async () => mockCameraProps.onBarcodeScanned?.({ data, type }));
}

describe("ScanScreen permission handling", () => {
  it("does not mount the camera or ask while the permission is still loading", async () => {
    mockPermission = null;
    await render(<ScanScreen />);
    expect(screen.queryByTestId("camera")).toBeNull();
    expect(mockRequest).not.toHaveBeenCalled();
  });

  it("explains why and asks only after the user taps the button", async () => {
    mockPermission = undetermined;
    await render(<ScanScreen />);
    expect(
      screen.getByText(/nur, um Barcodes von Produkten zu lesen/),
    ).toBeOnTheScreen();
    expect(mockRequest).not.toHaveBeenCalled();
    const user = userEvent.setup();
    await user.press(screen.getByText("Kamera erlauben"));
    expect(mockRequest).toHaveBeenCalledTimes(1);
  });

  it("offers another try after the system dialog was dismissed or denied", async () => {
    mockPermission = denied;
    await render(<ScanScreen />);
    expect(screen.getByText(/nicht erlaubt/i)).toBeOnTheScreen();
    expect(screen.queryByTestId("camera")).toBeNull();
    const user = userEvent.setup();
    await user.press(screen.getByText("Kamera erlauben"));
    expect(mockRequest).toHaveBeenCalledTimes(1);
  });

  it("points to the settings when the permission is blocked for good", async () => {
    mockPermission = blocked;
    const openSettings = jest.fn();
    await render(<ScanScreen openSettings={openSettings} />);
    expect(screen.queryByText("Kamera erlauben")).toBeNull();
    const user = userEvent.setup();
    await user.press(screen.getByText("Einstellungen öffnen"));
    expect(openSettings).toHaveBeenCalledTimes(1);
  });

  it("says so when the camera is unavailable", async () => {
    mockPermission = granted;
    await render(<ScanScreen />);
    await act(async () =>
      mockCameraProps.onMountError?.({ message: "no camera" }),
    );
    expect(
      await screen.findByText(
        /Kamera ist auf diesem Gerät gerade nicht verfügbar/i,
      ),
    ).toBeOnTheScreen();
    expect(screen.queryByTestId("camera")).toBeNull();
  });
});

describe("ScanScreen scanning", () => {
  beforeEach(() => {
    mockPermission = granted;
  });

  it("asks the camera for EAN-13, EAN-8 and UPC codes only", async () => {
    await render(<ScanScreen />);
    expect(mockCameraProps.barcodeScannerSettings?.barcodeTypes.sort()).toEqual(
      ["ean13", "ean8", "upc_a", "upc_e"],
    );
  });

  it.each(["4006381333931", "96385074", "036000291452"])(
    "shows the number %s",
    async (code) => {
      await render(<ScanScreen />);
      await scan(code);
      expect(await screen.findByText(code)).toBeOnTheScreen();
    },
  );

  it("fires only once for repeated callbacks of the same scan", async () => {
    const onScanned = jest.fn();
    await render(<ScanScreen onScanned={onScanned} />);
    const handler = mockCameraProps.onBarcodeScanned;
    await act(async () => {
      handler?.({ data: "4006381333931", type: "ean13" });
      handler?.({ data: "4006381333931", type: "ean13" });
      handler?.({ data: "96385074", type: "ean8" });
    });
    expect(onScanned).toHaveBeenCalledTimes(1);
    expect(screen.getByText("4006381333931")).toBeOnTheScreen();
    expect(screen.queryByText("96385074")).toBeNull();
    expect(mockCameraProps.onBarcodeScanned).toBeUndefined();
  });

  it("ignores values that are not a barcode number", async () => {
    await render(<ScanScreen />);
    await scan("https://evil.invalid", "ean13");
    await scan("12345", "ean13");
    await scan("12345678901234", "ean13");
    expect(screen.queryByText("https://evil.invalid")).toBeNull();
    expect(mockCameraProps.onBarcodeScanned).toBeDefined();
  });

  it("scans again after the user asks for it", async () => {
    await render(<ScanScreen />);
    await scan("4006381333931");
    const user = userEvent.setup();
    await user.press(await screen.findByText("Erneut scannen"));
    expect(screen.queryByText("4006381333931")).toBeNull();
    await scan("96385074", "ean8");
    expect(await screen.findByText("96385074")).toBeOnTheScreen();
  });
});
