import { AxiosError } from "axios";
import { describe, expect, it } from "vitest";
import { apiErrorMessage } from "../../api/errors";

function failure(status: number | null, detail?: unknown) {
  const response =
    status === null ? undefined : ({ status, data: detail === undefined ? {} : { detail } } as never);
  return new AxiosError("failed", "ERR", undefined, undefined, response);
}

describe("apiErrorMessage", () => {
  it("explains a 403 in plain words", () => {
    expect(apiErrorMessage(failure(403, "Forbidden"))).toBe("You do not have permission to do that.");
  });
  it("uses the API text for a 404", () => {
    expect(apiErrorMessage(failure(404, "Job not found"))).toBe("Job not found");
  });
  it("falls back for a 404 with no text", () => {
    expect(apiErrorMessage(failure(404))).toBe("Not found.");
  });
  it("does not dump validation details for a 422", () => {
    expect(apiErrorMessage(failure(422, [{ loc: ["body"], msg: "x" }]))).toBe("Check the values you entered.");
  });
  it("uses the API text for other errors", () => {
    expect(apiErrorMessage(failure(503, "AI service is busy"))).toBe("AI service is busy");
  });
  it("reports a missing connection", () => {
    expect(apiErrorMessage(failure(null))).toMatch(/Could not reach the server/);
  });
  it("uses the fallback for unknown errors", () => {
    expect(apiErrorMessage(new Error("boom"), "Custom")).toBe("Custom");
    expect(apiErrorMessage("x")).toBe("Something went wrong. Try again.");
    expect(apiErrorMessage(failure(500))).toBe("Something went wrong. Try again.");
  });
});
