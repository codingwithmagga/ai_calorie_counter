import { createApiClient, fetchAppInfo, fetchHealth } from "./client";

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function clientWith(impl: (req: Request) => Promise<Response>) {
  return createApiClient("https://api.example.invalid", ((input: Request) =>
    impl(input)) as unknown as typeof fetch);
}

describe("fetchHealth", () => {
  it("returns data for a valid response and calls the right URL", async () => {
    const seen: string[] = [];
    const client = clientWith(async (req) => {
      seen.push(req.url);
      return json({ status: "ok" });
    });
    expect(await fetchHealth(client)).toEqual({
      ok: true,
      data: { status: "ok" },
    });
    expect(seen).toEqual(["https://api.example.invalid/health"]);
  });

  it("reports a network failure when fetch rejects", async () => {
    const client = clientWith(async () => {
      throw new TypeError("Network request failed");
    });
    expect(await fetchHealth(client)).toEqual({
      ok: false,
      failure: { kind: "network" },
    });
  });

  it("reports a timeout when the request is aborted by the deadline", async () => {
    // Fake timers make the deadline deterministic: the abort can only happen
    // after the request is pending.
    jest.useFakeTimers();
    try {
      let pending = false;
      const client = clientWith(
        (req) =>
          new Promise((_resolve, reject) => {
            pending = true;
            req.signal.addEventListener("abort", () =>
              reject(new Error("aborted")),
            );
          }),
      );
      const result = fetchHealth(client, 20);
      await jest.advanceTimersByTimeAsync(0);
      expect(pending).toBe(true);
      await jest.advanceTimersByTimeAsync(21);
      expect(await result).toEqual({
        ok: false,
        failure: { kind: "timeout" },
      });
    } finally {
      jest.useRealTimers();
    }
  });

  it.each([500, 503, 404])("reports HTTP status %i", async (status) => {
    const client = clientWith(async () => json({ detail: "x" }, status));
    expect(await fetchHealth(client)).toEqual({
      ok: false,
      failure: { kind: "http", status },
    });
  });

  it.each([
    ["wrong shape", json({ nope: true })],
    ["wrong status value", json({ status: "broken" })],
    ["wrong type", json({ status: 1 })],
    ["null body", json(null)],
    ["array body", json([])],
  ])("reports a malformed response: %s", async (_name, response) => {
    const client = clientWith(async () => response);
    expect(await fetchHealth(client)).toEqual({
      ok: false,
      failure: { kind: "malformed" },
    });
  });

  it("reports a malformed response for a body that is not JSON", async () => {
    const client = clientWith(
      async () => new Response("<html>captive portal</html>", { status: 200 }),
    );
    expect(await fetchHealth(client)).toEqual({
      ok: false,
      failure: { kind: "malformed" },
    });
  });

  it("reports a malformed response for an empty 200", async () => {
    const client = clientWith(async () => new Response("", { status: 200 }));
    expect(await fetchHealth(client)).toEqual({
      ok: false,
      failure: { kind: "malformed" },
    });
  });
});

describe("fetchAppInfo", () => {
  it("returns data for a valid response", async () => {
    const body = {
      min_app_version: "1.2.3",
      apk_url: "https://x.invalid/a.apk",
    };
    const client = clientWith(async () => json(body));
    expect(await fetchAppInfo(client)).toEqual({ ok: true, data: body });
  });

  it("accepts a null apk_url", async () => {
    const body = { min_app_version: "0.0.0", apk_url: null };
    const client = clientWith(async () => json(body));
    expect(await fetchAppInfo(client)).toEqual({ ok: true, data: body });
  });

  it.each([
    ["missing apk_url", { min_app_version: "1.0.0" }],
    ["version not semver", { min_app_version: "latest", apk_url: null }],
    ["version is a number", { min_app_version: 1, apk_url: null }],
    ["apk_url is a number", { min_app_version: "1.0.0", apk_url: 5 }],
  ])("reports a malformed response: %s", async (_name, body) => {
    const client = clientWith(async () => json(body));
    expect(await fetchAppInfo(client)).toEqual({
      ok: false,
      failure: { kind: "malformed" },
    });
  });

  it("reports HTTP errors", async () => {
    const client = clientWith(async () => json({}, 502));
    expect(await fetchAppInfo(client)).toEqual({
      ok: false,
      failure: { kind: "http", status: 502 },
    });
  });
});
