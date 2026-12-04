import "@testing-library/react-native/matchers";
import {
  render,
  screen,
  userEvent,
  waitFor,
} from "@testing-library/react-native";
import { Text } from "react-native";
import { AccountScreen } from "./AccountScreen";
import { AuthGate } from "./AuthGate";
import { AuthProvider } from "./AuthProvider";
import type { TokenStore } from "./tokenStore";

const API = "https://api.example.invalid";

function memoryStore(initial: string | null = null) {
  let value = initial;
  const store: TokenStore & { value: () => string | null } = {
    get: async () => value,
    set: async (t) => {
      value = t;
    },
    clear: async () => {
      value = null;
    },
    value: () => value,
  };
  return store;
}

type Handler = (req: Request) => Response | Promise<Response> | Error;
type Seen = { path: string; method: string; auth: string | null; body: string };

function mockServer(handlers: Record<string, Handler>) {
  const seen: Seen[] = [];
  globalThis.fetch = jest.fn(async (input: Request) => {
    const path = new URL(input.url).pathname;
    seen.push({
      path,
      method: input.method,
      auth: input.headers.get("authorization"),
      body: await input.clone().text(),
    });
    const handler = handlers[`${input.method} ${path}`];
    if (!handler) return new Response("", { status: 404 });
    const result = await handler(input);
    if (result instanceof Error) throw result;
    return result;
  }) as unknown as typeof fetch;
  return seen;
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status });
const apiError = (code: string, status: number) =>
  json({ error: { code, message: "x" } }, status);
const user = { id: "u1", login_name: "alice" };
const loggedIn = () =>
  json({ token: "tok-1", expires_at: "2027-01-01T00:00:00Z", user });

async function renderGate(store: TokenStore) {
  await render(
    <AuthProvider apiUrl={API} store={store}>
      <AuthGate>{(name) => <Text>{`Hallo ${name}`}</Text>}</AuthGate>
      <AccountScreen />
    </AuthProvider>,
  );
}

async function fillLogin(name: string, password: string) {
  const u = userEvent.setup();
  await u.type(screen.getByLabelText("Name"), name);
  await u.type(screen.getAllByLabelText("Passwort")[0]!, password);
  await u.press(screen.getByRole("button", { name: "Anmelden" }));
}

describe("sign-in", () => {
  it("shows the login form when no token is stored", async () => {
    mockServer({});
    await renderGate(memoryStore());
    expect(
      await screen.findByRole("header", { name: "Anmelden" }),
    ).toBeTruthy();
    expect(screen.getByLabelText("Name")).toBeTruthy();
  });

  it("validates empty fields without calling the server", async () => {
    const seen = mockServer({});
    await renderGate(memoryStore());
    const u = userEvent.setup();
    await u.press(await screen.findByRole("button", { name: "Anmelden" }));
    expect(screen.getByText("Bitte Name und Passwort eingeben.")).toBeTruthy();
    expect(seen).toEqual([]);
  });

  it("signs in, stores the token and shows the signed-in content", async () => {
    const store = memoryStore();
    const seen = mockServer({ "POST /auth/login": loggedIn });
    await renderGate(store);
    await screen.findByLabelText("Name");
    await fillLogin("alice", "correct horse battery");
    expect(await screen.findByText("Hallo alice")).toBeTruthy();
    expect(store.value()).toBe("tok-1");
    expect(JSON.parse(seen[0]!.body)).toEqual({
      login_name: "alice",
      password: "correct horse battery",
    });
  });

  it("shows one message for a wrong password and clears the field", async () => {
    const store = memoryStore();
    mockServer({
      "POST /auth/login": () => apiError("invalid_credentials", 401),
    });
    await renderGate(store);
    await screen.findByLabelText("Name");
    await fillLogin("alice", "wrong password!!");
    expect(
      await screen.findByText("Name oder Passwort stimmen nicht."),
    ).toBeTruthy();
    expect(store.value()).toBeNull();
    expect(screen.getAllByLabelText("Passwort")[0]).toHaveDisplayValue("");
  });

  it("explains rate limiting", async () => {
    mockServer({ "POST /auth/login": () => apiError("rate_limited", 429) });
    await renderGate(memoryStore());
    await screen.findByLabelText("Name");
    await fillLogin("alice", "whatever password");
    expect(await screen.findByText(/Zu viele Versuche/)).toBeTruthy();
  });

  it("reports a network failure", async () => {
    mockServer({ "POST /auth/login": () => new TypeError("offline") });
    await renderGate(memoryStore());
    await screen.findByLabelText("Name");
    await fillLogin("alice", "whatever password");
    expect(await screen.findByText(/Keine Verbindung/)).toBeTruthy();
  });

  it("does not treat a malformed login response as signed in", async () => {
    const store = memoryStore();
    mockServer({ "POST /auth/login": () => json({ nope: true }) });
    await renderGate(store);
    await screen.findByLabelText("Name");
    await fillLogin("alice", "whatever password");
    expect(await screen.findByText(/nicht versteht/)).toBeTruthy();
    expect(store.value()).toBeNull();
  });
});

describe("restoring a session", () => {
  it("signs in again from the stored token", async () => {
    const seen = mockServer({ "GET /auth/me": () => json(user) });
    await renderGate(memoryStore("tok-1"));
    expect(await screen.findByText("Hallo alice")).toBeTruthy();
    expect(seen[0]!.auth).toBe("Bearer tok-1");
  });

  it("drops an expired token and says so", async () => {
    const store = memoryStore("old");
    mockServer({ "GET /auth/me": () => apiError("unauthenticated", 401) });
    await renderGate(store);
    expect(await screen.findByText(/Sitzung ist abgelaufen/)).toBeTruthy();
    expect(store.value()).toBeNull();
  });

  it("keeps the token when the server is unreachable and allows a retry", async () => {
    const store = memoryStore("tok-1");
    let down = true;
    mockServer({
      "GET /auth/me": () => (down ? new TypeError("offline") : json(user)),
    });
    await renderGate(store);
    expect(await screen.findByText("Anmeldung nicht prüfbar")).toBeTruthy();
    expect(store.value()).toBe("tok-1");
    down = false;
    await userEvent
      .setup()
      .press(screen.getByRole("button", { name: "Erneut versuchen" }));
    expect(await screen.findByText("Hallo alice")).toBeTruthy();
  });
});

describe("logout and account deletion", () => {
  it("logs out on the server and forgets the token", async () => {
    const store = memoryStore("tok-1");
    const seen = mockServer({
      "GET /auth/me": () => json(user),
      "POST /auth/logout": () => new Response(null, { status: 204 }),
    });
    await renderGate(store);
    await screen.findByText("Hallo alice");
    await userEvent
      .setup()
      .press(screen.getByRole("button", { name: "Abmelden" }));
    await waitFor(() => expect(store.value()).toBeNull());
    expect(await screen.findByLabelText("Name")).toBeTruthy();
    expect(
      seen.some((s) => s.path === "/auth/logout" && s.auth === "Bearer tok-1"),
    ).toBe(true);
  });

  it("logs out locally even when the server is unreachable", async () => {
    const store = memoryStore("tok-1");
    mockServer({
      "GET /auth/me": () => json(user),
      "POST /auth/logout": () => new TypeError("offline"),
    });
    await renderGate(store);
    await screen.findByText("Hallo alice");
    await userEvent
      .setup()
      .press(screen.getByRole("button", { name: "Abmelden" }));
    await waitFor(() => expect(store.value()).toBeNull());
  });

  it("deletes the account only after the password was entered", async () => {
    const store = memoryStore("tok-1");
    const seen = mockServer({
      "GET /auth/me": () => json(user),
      "DELETE /account": () => new Response(null, { status: 204 }),
    });
    await renderGate(store);
    await screen.findByText("Hallo alice");
    const u = userEvent.setup();
    await u.press(screen.getByRole("button", { name: "Konto löschen ..." }));
    await u.press(
      screen.getByRole("button", { name: "Konto endgültig löschen" }),
    );
    expect(screen.getByText("Bitte gib dein Passwort ein.")).toBeTruthy();
    expect(seen.some((s) => s.method === "DELETE")).toBe(false);

    await u.type(
      screen.getAllByLabelText("Passwort")[0]!,
      "correct horse battery",
    );
    await u.press(
      screen.getByRole("button", { name: "Konto endgültig löschen" }),
    );
    expect(await screen.findByText("Dein Konto wurde gelöscht.")).toBeTruthy();
    expect(store.value()).toBeNull();
    const del = seen.find((s) => s.method === "DELETE")!;
    expect(del.auth).toBe("Bearer tok-1");
    expect(JSON.parse(del.body)).toEqual({ password: "correct horse battery" });
  });

  it("keeps the account and the session when the password is wrong", async () => {
    const store = memoryStore("tok-1");
    mockServer({
      "GET /auth/me": () => json(user),
      "DELETE /account": () => apiError("invalid_credentials", 401),
    });
    await renderGate(store);
    await screen.findByText("Hallo alice");
    const u = userEvent.setup();
    await u.press(screen.getByRole("button", { name: "Konto löschen ..." }));
    await u.type(screen.getAllByLabelText("Passwort")[0]!, "wrong password!!");
    await u.press(
      screen.getByRole("button", { name: "Konto endgültig löschen" }),
    );
    expect(
      await screen.findByText("Name oder Passwort stimmen nicht."),
    ).toBeTruthy();
    expect(store.value()).toBe("tok-1");
    expect(screen.getByText("Hallo alice")).toBeTruthy();
  });

  it("signs out with a notice when the session expired during deletion", async () => {
    const store = memoryStore("tok-1");
    mockServer({
      "GET /auth/me": () => json(user),
      "DELETE /account": () => apiError("unauthenticated", 401),
    });
    await renderGate(store);
    await screen.findByText("Hallo alice");
    const u = userEvent.setup();
    await u.press(screen.getByRole("button", { name: "Konto löschen ..." }));
    await u.type(
      screen.getAllByLabelText("Passwort")[0]!,
      "correct horse battery",
    );
    await u.press(
      screen.getByRole("button", { name: "Konto endgültig löschen" }),
    );
    expect(await screen.findByText(/Sitzung ist abgelaufen/)).toBeTruthy();
    expect(store.value()).toBeNull();
  });
});
