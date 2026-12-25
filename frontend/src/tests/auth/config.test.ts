import { beforeEach, describe, expect, it, vi } from "vitest";
import { Amplify } from "aws-amplify";
import { configureAuth, readAuthSettings } from "../../auth/config";

vi.mock("aws-amplify", () => ({ Amplify: { configure: vi.fn() } }));

const GOOD = {
  VITE_COGNITO_USER_POOL_ID: "us-east-1_AbC123xyz",
  VITE_COGNITO_CLIENT_ID: "client123",
};

beforeEach(() => vi.mocked(Amplify.configure).mockClear());

describe("readAuthSettings", () => {
  it("reads the pool and client IDs", () => {
    expect(readAuthSettings(GOOD)).toEqual({
      userPoolId: "us-east-1_AbC123xyz",
      userPoolClientId: "client123",
    });
  });

  it("trims spaces", () => {
    expect(
      readAuthSettings({
        VITE_COGNITO_USER_POOL_ID: "  us-east-1_AbC123xyz ",
        VITE_COGNITO_CLIENT_ID: " client123 ",
      }),
    ).toEqual({ userPoolId: "us-east-1_AbC123xyz", userPoolClientId: "client123" });
  });

  it("returns null when nothing is set", () => {
    expect(readAuthSettings({})).toBeNull();
  });

  it("returns null when the client ID is missing or blank", () => {
    expect(readAuthSettings({ ...GOOD, VITE_COGNITO_CLIENT_ID: undefined })).toBeNull();
    expect(readAuthSettings({ ...GOOD, VITE_COGNITO_CLIENT_ID: "  " })).toBeNull();
  });

  it.each(["", "abc", "us-east-1", "us-east-1_", "us-east_AbC", "us-east-1_ab c", "us-east-1_ab/c"])(
    "returns null for the pool ID %j",
    (id) => {
      expect(readAuthSettings({ ...GOOD, VITE_COGNITO_USER_POOL_ID: id })).toBeNull();
    },
  );
});

describe("configureAuth", () => {
  it("configures Amplify for user pool sign-in only", () => {
    expect(configureAuth(GOOD)).toBe(true);
    expect(Amplify.configure).toHaveBeenCalledOnce();
    expect(Amplify.configure).toHaveBeenCalledWith({
      Auth: { Cognito: { userPoolId: "us-east-1_AbC123xyz", userPoolClientId: "client123" } },
    });
  });

  it("does not configure Amplify when the settings are missing", () => {
    expect(configureAuth({})).toBe(false);
    expect(Amplify.configure).not.toHaveBeenCalled();
  });
});
