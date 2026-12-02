import {
  render,
  screen,
  userEvent,
  waitFor,
} from "@testing-library/react-native";
import { StartScreen } from "./StartScreen";
import type { AppMeta } from "../appMeta";

const meta: AppMeta = {
  version: "1.0.0",
  updateId: "abc-123",
  channel: "preview",
  runtimeVersion: "fp",
};

type Route = Response | Error | "hang";

function mockServer(routes: Record<string, Route>) {
  const calls: string[] = [];
  globalThis.fetch = jest.fn((input: Request) => {
    const path = new URL(input.url).pathname;
    calls.push(path);
    const route = routes[path];
    if (route === "hang") {
      return new Promise((_resolve, reject) => {
        input.signal.addEventListener("abort", () =>
          reject(new Error("abort")),
        );
      });
    }
    if (route instanceof Error) return Promise.reject(route);
    if (!route) return Promise.resolve(new Response("", { status: 404 }));
    return Promise.resolve(route.clone());
  }) as unknown as typeof fetch;
  return calls;
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status });
const healthy = json({ status: "ok" });
const info = (min: string, apk: string | null = "https://x.invalid/a.apk") =>
  json({ min_app_version: min, apk_url: apk });

async function renderStart(openUrl = jest.fn(), onScan = jest.fn()) {
  await render(
    <StartScreen
      apiUrl="https://api.example.invalid"
      meta={meta}
      onScan={onScan}
      openUrl={openUrl}
    />,
  );
  return { openUrl, onScan };
}

describe("StartScreen", () => {
  it("shows loading while the requests are pending", async () => {
    mockServer({ "/health": "hang", "/app-info": "hang" });
    await renderStart();
    expect(screen.getByText("Server wird geprüft ...")).toBeOnTheScreen();
    expect(screen.queryByText(/aktuell/)).toBeNull();
  });

  it("shows ok after loading and calls both endpoints", async () => {
    const calls = mockServer({
      "/health": healthy,
      "/app-info": info("1.0.0"),
    });
    await renderStart();
    expect(await screen.findByText(/Die App ist aktuell/)).toBeOnTheScreen();
    expect(calls.sort()).toEqual(["/app-info", "/health"]);
  });

  it("shows app version and update id", async () => {
    mockServer({ "/health": healthy, "/app-info": info("1.0.0") });
    await renderStart();
    expect(
      await screen.findByText(/Version 1\.0\.0 - Update abc-123/),
    ).toBeOnTheScreen();
  });

  it("says when no update is installed", async () => {
    mockServer({ "/health": healthy, "/app-info": info("1.0.0") });
    await render(
      <StartScreen
        apiUrl="https://api.example.invalid"
        meta={{ ...meta, updateId: null }}
        onScan={jest.fn()}
      />,
    );
    expect(
      await screen.findByText(/Update keines \(eingebaut\)/),
    ).toBeOnTheScreen();
  });

  it("does not claim the app is current when its own version is unknown", async () => {
    mockServer({ "/health": healthy, "/app-info": info("1.0.0") });
    await render(
      <StartScreen
        apiUrl="https://api.example.invalid"
        meta={{ ...meta, version: null }}
        onScan={jest.fn()}
      />,
    );
    expect(
      await screen.findByText("Versionsprüfung nicht möglich"),
    ).toBeOnTheScreen();
    expect(screen.queryByText(/Die App ist aktuell/)).toBeNull();
    expect(screen.getByText(/Version unbekannt/)).toBeOnTheScreen();
  });

  it("opens the scanner from the ok state", async () => {
    mockServer({ "/health": healthy, "/app-info": info("1.0.0") });
    const { onScan } = await renderStart();
    const user = userEvent.setup();
    await user.press(await screen.findByText("Barcode scannen"));
    expect(onScan).toHaveBeenCalledTimes(1);
  });

  it("shows a network error and retries successfully", async () => {
    mockServer({
      "/health": new TypeError("Network request failed"),
      "/app-info": new TypeError("Network request failed"),
    });
    await renderStart();
    expect(
      await screen.findByText("Server nicht erreichbar"),
    ).toBeOnTheScreen();
    expect(screen.getByText(/Keine Verbindung/)).toBeOnTheScreen();
    expect(screen.queryByText(/aktuell/)).toBeNull();

    mockServer({ "/health": healthy, "/app-info": info("1.0.0") });
    const user = userEvent.setup();
    await user.press(screen.getByText("Erneut versuchen"));
    expect(await screen.findByText(/Die App ist aktuell/)).toBeOnTheScreen();
  });

  it("shows a timeout", async () => {
    jest.useFakeTimers();
    try {
      mockServer({ "/health": "hang", "/app-info": "hang" });
      await renderStart();
      await jest.advanceTimersByTimeAsync(10_001);
      expect(await screen.findByText(/zu langsam/)).toBeOnTheScreen();
    } finally {
      jest.useRealTimers();
    }
  });

  it("shows an HTTP error", async () => {
    mockServer({
      "/health": json({ detail: "boom" }, 503),
      "/app-info": info("1.0.0"),
    });
    await renderStart();
    expect(await screen.findByText(/HTTP 503/)).toBeOnTheScreen();
    expect(screen.queryByText(/aktuell/)).toBeNull();
  });

  it("shows a malformed /health response", async () => {
    mockServer({
      "/health": json({ unexpected: 1 }),
      "/app-info": info("1.0.0"),
    });
    await renderStart();
    expect(await screen.findByText(/nicht versteht/)).toBeOnTheScreen();
    expect(screen.queryByText(/aktuell/)).toBeNull();
  });

  it("does not claim the app is current when /app-info fails", async () => {
    mockServer({ "/health": healthy, "/app-info": json({}, 500) });
    await renderStart();
    expect(
      await screen.findByText("Versionsprüfung nicht möglich"),
    ).toBeOnTheScreen();
    expect(screen.queryByText(/Die App ist aktuell/)).toBeNull();
    expect(
      screen.getByText(/nicht feststellen, ob sie aktuell ist/),
    ).toBeOnTheScreen();
  });

  it("does not claim the app is current when /app-info is malformed", async () => {
    mockServer({
      "/health": healthy,
      "/app-info": json({ min_app_version: "soon" }),
    });
    await renderStart();
    expect(
      await screen.findByText("Versionsprüfung nicht möglich"),
    ).toBeOnTheScreen();
    expect(screen.queryByText(/Die App ist aktuell/)).toBeNull();
  });

  it("shows the outdated screen with a download that opens the https link", async () => {
    mockServer({ "/health": healthy, "/app-info": info("1.1.0") });
    const { openUrl } = await renderStart();
    expect(
      await screen.findByText("Bitte installiere die neue Version"),
    ).toBeOnTheScreen();
    expect(screen.queryByText("Barcode scannen")).toBeNull();
    const user = userEvent.setup();
    await user.press(screen.getByText("Neue Version herunterladen"));
    expect(openUrl).toHaveBeenCalledWith("https://x.invalid/a.apk");
  });

  it("offers no download for a non-https link", async () => {
    mockServer({
      "/health": healthy,
      "/app-info": info("1.1.0", "http://x.invalid/a.apk"),
    });
    const { openUrl } = await renderStart();
    await screen.findByText("Bitte installiere die neue Version");
    expect(screen.queryByText("Neue Version herunterladen")).toBeNull();
    expect(screen.getByText(/keinen Download-Link/)).toBeOnTheScreen();
    expect(openUrl).not.toHaveBeenCalled();
  });

  it("is not outdated when the version equals the minimum", async () => {
    mockServer({ "/health": healthy, "/app-info": info("1.0.0") });
    await renderStart();
    await waitFor(() =>
      expect(
        screen.queryByText("Bitte installiere die neue Version"),
      ).toBeNull(),
    );
  });
});
