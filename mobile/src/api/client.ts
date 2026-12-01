import createClient from "openapi-fetch";
import type { z } from "zod";
import {
  appInfoSchema,
  healthSchema,
  type AppInfo,
  type Health,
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
  | { kind: "http"; status: number }
  | { kind: "malformed" };

export type ApiResult<T> =
  { ok: true; data: T } | { ok: false; failure: ApiFailure };

type Fetched = { response: Response; text: string | undefined };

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
    const { response, text } = await call(controller.signal);
    if (!response.ok)
      return {
        ok: false,
        failure: { kind: "http", status: response.status },
      };
    let json: unknown;
    try {
      json = JSON.parse(text ?? "");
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
