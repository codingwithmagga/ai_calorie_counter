import createClient from "openapi-fetch";
import type { z } from "zod";
import {
  appInfoSchema,
  emptySchema,
  errorResponseSchema,
  healthSchema,
  loginResponseSchema,
  userSchema,
  type AppInfo,
  type Health,
  type LoginResponse,
  type User,
} from "./schemas";
import type { paths } from "./schema";

export const REQUEST_TIMEOUT_MS = 10_000;

export function createApiClient(baseUrl: string, fetchImpl?: typeof fetch) {
  return createClient<paths>({ baseUrl, fetch: fetchImpl });
}

/** Why a request did not produce valid data. */
export type ApiFailure =
  | { kind: "network" }
  | { kind: "timeout" }
  | { kind: "http"; status: number; code?: string }
  | { kind: "malformed" };

export type ApiResult<T> =
  { ok: true; data: T } | { ok: false; failure: ApiFailure };

type Fetched = {
  response: Response;
  text: string | undefined;
  /** openapi-fetch hands back error bodies already parsed when they are JSON. */
  errorText?: unknown;
};

/** The stable error code of an error response, if it has the usual shape. */
function errorCode(errorBody: unknown): string | undefined {
  let value = errorBody;
  if (typeof value === "string") {
    try {
      value = JSON.parse(value);
    } catch {
      return undefined;
    }
  }
  const parsed = errorResponseSchema.safeParse(value);
  return parsed.success ? parsed.data.error.code : undefined;
}

async function request<T>(
  call: (signal: AbortSignal) => Promise<Fetched>,
  schema: z.ZodType<T>,
  timeoutMs: number,
): Promise<ApiResult<T>> {
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  try {
    const { response, text, errorText } = await call(controller.signal);
    if (!response.ok) {
      const code = errorCode(errorText);
      return {
        ok: false,
        failure:
          code === undefined
            ? { kind: "http", status: response.status }
            : { kind: "http", status: response.status, code },
      };
    }
    let json: unknown;
    try {
      // 204 and other empty bodies are valid for endpoints that return nothing.
      json = (text ?? "") === "" ? undefined : JSON.parse(text ?? "");
    } catch {
      return { ok: false, failure: { kind: "malformed" } };
    }
    const parsed = schema.safeParse(json);
    return parsed.success
      ? { ok: true, data: parsed.data }
      : { ok: false, failure: { kind: "malformed" } };
  } catch {
    // fetch rejects only when no response arrived: offline, DNS, TLS, abort.
    return {
      ok: false,
      failure: { kind: timedOut ? "timeout" : "network" },
    };
  } finally {
    clearTimeout(timer);
  }
}

type Client = ReturnType<typeof createApiClient>;

export function fetchHealth(
  client: Client,
  timeoutMs = REQUEST_TIMEOUT_MS,
): Promise<ApiResult<Health>> {
  return request(
    async (signal) => {
      const { response, data } = await client.GET("/health", {
        signal,
        parseAs: "text",
      });
      return { response, text: data };
    },
    healthSchema,
    timeoutMs,
  );
}

export function fetchAppInfo(
  client: Client,
  timeoutMs = REQUEST_TIMEOUT_MS,
): Promise<ApiResult<AppInfo>> {
  return request(
    async (signal) => {
      const { response, data } = await client.GET("/app-info", {
        signal,
        parseAs: "text",
      });
      return { response, text: data };
    },
    appInfoSchema,
    timeoutMs,
  );
}

const bearer = (token: string) => ({ Authorization: `Bearer ${token}` });

export function login(
  client: Client,
  loginName: string,
  password: string,
  timeoutMs = REQUEST_TIMEOUT_MS,
): Promise<ApiResult<LoginResponse>> {
  return request(
    async (signal) => {
      const { response, data, error } = await client.POST("/auth/login", {
        signal,
        parseAs: "text",
        body: { login_name: loginName, password },
      });
      return { response, text: data, errorText: error };
    },
    loginResponseSchema,
    timeoutMs,
  );
}

export function fetchMe(
  client: Client,
  token: string,
  timeoutMs = REQUEST_TIMEOUT_MS,
): Promise<ApiResult<User>> {
  return request(
    async (signal) => {
      const { response, data, error } = await client.GET("/auth/me", {
        signal,
        parseAs: "text",
        headers: bearer(token),
      });
      return { response, text: data, errorText: error };
    },
    userSchema,
    timeoutMs,
  );
}

export function logout(
  client: Client,
  token: string,
  timeoutMs = REQUEST_TIMEOUT_MS,
): Promise<ApiResult<undefined>> {
  return request(
    async (signal) => {
      const { response, data, error } = await client.POST("/auth/logout", {
        signal,
        parseAs: "text",
        headers: bearer(token),
      });
      return { response, text: data, errorText: error };
    },
    emptySchema,
    timeoutMs,
  );
}

export function deleteAccount(
  client: Client,
  token: string,
  password: string,
  timeoutMs = REQUEST_TIMEOUT_MS,
): Promise<ApiResult<undefined>> {
  return request(
    async (signal) => {
      const { response, data, error } = await client.DELETE("/account", {
        signal,
        parseAs: "text",
        headers: bearer(token),
        body: { password },
      });
      return { response, text: data, errorText: error };
    },
    emptySchema,
    timeoutMs,
  );
}
