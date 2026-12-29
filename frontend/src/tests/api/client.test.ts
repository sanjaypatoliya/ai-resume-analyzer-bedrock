import type { AxiosAdapter, InternalAxiosRequestConfig } from "axios";
import { AxiosError } from "axios";
import { fetchAuthSession } from "aws-amplify/auth";
import { beforeEach, describe, expect, it, vi } from "vitest";
import apiClient, { setUnauthorizedHandler } from "../../api/client";
import { readAuthSettings } from "../../auth/config";

vi.mock("aws-amplify/auth", () => ({ fetchAuthSession: vi.fn() }));
vi.mock("../../auth/config", () => ({ readAuthSettings: vi.fn() }));

let sent: InternalAxiosRequestConfig | null = null;

function answer(status: number) {
  const adapter: AxiosAdapter = (config) => {
    sent = config;
    const response = { data: {}, status, statusText: "", headers: {}, config };
    if (status >= 400) {
      return Promise.reject(new AxiosError("failed", String(status), config, null, response));
    }
    return Promise.resolve(response);
  };
  apiClient.defaults.adapter = adapter;
}

function tokenSession(token: string) {
  return { tokens: { accessToken: { toString: () => token } } } as never;
}

beforeEach(() => {
  vi.resetAllMocks();
  sent = null;
  setUnauthorizedHandler(null);
  vi.mocked(readAuthSettings).mockReturnValue({ userPoolId: "us-east-1_x", userPoolClientId: "c" });
  answer(200);
});

describe("request token", () => {
  it("sends the access token as a bearer header", async () => {
    vi.mocked(fetchAuthSession).mockResolvedValue(tokenSession("abc.def.ghi"));
    await apiClient.get("/jobs");
    expect(sent?.headers.get("Authorization")).toBe("Bearer abc.def.ghi");
  });

  it("fetches the token for each call, so a refreshed one is used", async () => {
    vi.mocked(fetchAuthSession)
      .mockResolvedValueOnce(tokenSession("first"))
      .mockResolvedValueOnce(tokenSession("second"));
    await apiClient.get("/jobs");
    await apiClient.get("/jobs");
    expect(sent?.headers.get("Authorization")).toBe("Bearer second");
  });

  it("sends no header when signed out", async () => {
    vi.mocked(fetchAuthSession).mockResolvedValue({} as never);
    await apiClient.get("/jobs");
    expect(sent?.headers.has("Authorization")).toBe(false);
  });

  it("still sends the call when the session cannot be read", async () => {
    vi.mocked(fetchAuthSession).mockRejectedValue(new Error("boom"));
    await apiClient.get("/jobs");
    expect(sent).not.toBeNull();
    expect(sent?.headers.has("Authorization")).toBe(false);
  });

  it("does not ask Cognito when sign-in is not set up", async () => {
    vi.mocked(readAuthSettings).mockReturnValue(null);
    await apiClient.get("/jobs");
    expect(fetchAuthSession).not.toHaveBeenCalled();
    expect(sent?.headers.has("Authorization")).toBe(false);
  });
});

describe("401 handling", () => {
  beforeEach(() => vi.mocked(fetchAuthSession).mockResolvedValue(tokenSession("t")));

  it("calls the unauthorized handler and still rejects", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    answer(401);
    await expect(apiClient.get("/jobs")).rejects.toMatchObject({ response: { status: 401 } });
    expect(handler).toHaveBeenCalledOnce();
  });

  it.each([403, 404, 500])("leaves a %i to the caller", async (status) => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    answer(status);
    await expect(apiClient.get("/jobs")).rejects.toBeDefined();
    expect(handler).not.toHaveBeenCalled();
  });

  it("works without a handler registered", async () => {
    answer(401);
    await expect(apiClient.get("/jobs")).rejects.toBeDefined();
  });
});
