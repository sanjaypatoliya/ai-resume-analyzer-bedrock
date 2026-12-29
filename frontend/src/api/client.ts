import axios from "axios";
import { fetchAuthSession } from "aws-amplify/auth";
import { readAuthSettings } from "../auth/config";

const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_URL ?? "/api/v1",
  headers: { "Content-Type": "application/json" },
});

let onUnauthorized: (() => void) | null = null;

/** The auth provider registers what to do when the API says the session is no good. */
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  onUnauthorized = handler;
}

// Send the access token on every call. Amplify refreshes it when it has expired.
apiClient.interceptors.request.use(async (config) => {
  if (readAuthSettings() === null) return config;
  try {
    const { tokens } = await fetchAuthSession();
    if (tokens) config.headers.set("Authorization", `Bearer ${tokens.accessToken.toString()}`);
  } catch {
    // No session: send the call without a token and let the API answer 401
  }
  return config;
});

// 401 means the token is missing, expired beyond refresh, or rejected: sign out.
// 403 (signed in but wrong role) is left to the caller.
apiClient.interceptors.response.use(
  (response) => response,
  (error: unknown) => {
    if (axios.isAxiosError(error) && error.response?.status === 401) onUnauthorized?.();
    return Promise.reject(error);
  },
);

export default apiClient;
