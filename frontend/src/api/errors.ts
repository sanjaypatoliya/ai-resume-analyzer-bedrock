import axios from "axios";

/** A message safe to show: the API's own text when it gave one, else a plain fallback. */
export function apiErrorMessage(error: unknown, fallback = "Something went wrong. Try again."): string {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status;
    const detail = error.response?.data?.detail;
    if (status === 403) return "You do not have permission to do that.";
    if (status === 404) return typeof detail === "string" ? detail : "Not found.";
    if (status === 422) return "Check the values you entered.";
    if (typeof detail === "string") return detail;
    if (!error.response) return "Could not reach the server. Check your connection.";
  }
  return fallback;
}
