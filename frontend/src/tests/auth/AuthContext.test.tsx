import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { confirmResetPassword, confirmSignIn, fetchAuthSession, resetPassword, signIn, signOut } from "aws-amplify/auth";
import { AuthProvider } from "../../auth/AuthContext";
import { useAuth } from "../../auth/useAuth";
import { readAuthSettings } from "../../auth/config";

vi.mock("aws-amplify/auth", () => ({
  confirmResetPassword: vi.fn(),
  resetPassword: vi.fn(),
  confirmSignIn: vi.fn(),
  fetchAuthSession: vi.fn(),
  signIn: vi.fn(),
  signOut: vi.fn(),
}));
vi.mock("../../auth/config", () => ({ readAuthSettings: vi.fn() }));

function session(groups?: unknown, email: string | null = "ann@example.com") {
  return {
    tokens: {
      accessToken: { payload: groups === undefined ? {} : { "cognito:groups": groups } },
      idToken: { payload: email === null ? {} : { email } },
    },
  } as never;
}

let auth: ReturnType<typeof useAuth>;
function Probe() {
  auth = useAuth();
  return (
    <div>
      <span data-testid="status">{auth.status}</span>
      <span data-testid="role">{auth.user?.role ?? "none"}</span>
      <span data-testid="email">{auth.user?.email ?? ""}</span>
      <span data-testid="configured">{String(auth.configured)}</span>
    </div>
  );
}

async function renderProvider() {
  render(
    <AuthProvider>
      <Probe />
    </AuthProvider>,
  );
  await waitFor(() => expect(screen.getByTestId("status").textContent).not.toBe("loading"));
}

const status = () => screen.getByTestId("status").textContent;

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(readAuthSettings).mockReturnValue({ userPoolId: "us-east-1_x", userPoolClientId: "c" });
  vi.mocked(fetchAuthSession).mockResolvedValue({} as never);
});

describe("initial state", () => {
  it("is signed out when there is no session", async () => {
    await renderProvider();
    expect(status()).toBe("signedOut");
    expect(screen.getByTestId("configured").textContent).toBe("true");
  });

  it("is loading until the session has been read", async () => {
    let resolve: (value: never) => void = () => {};
    vi.mocked(fetchAuthSession).mockReturnValue(new Promise((r) => (resolve = r)) as never);
    render(<AuthProvider><Probe /></AuthProvider>);
    expect(status()).toBe("loading");
    await act(async () => resolve({} as never));
    await waitFor(() => expect(status()).toBe("signedOut"));
  });

  it("is signed out and does not call Cognito when the build has no settings", async () => {
    vi.mocked(readAuthSettings).mockReturnValue(null);
    await renderProvider();
    expect(status()).toBe("signedOut");
    expect(screen.getByTestId("configured").textContent).toBe("false");
    expect(fetchAuthSession).not.toHaveBeenCalled();
  });

  it("picks up an existing session with its email and role", async () => {
    vi.mocked(fetchAuthSession).mockResolvedValue(session(["recruiter"]));
    await renderProvider();
    expect(status()).toBe("signedIn");
    expect(screen.getByTestId("role").textContent).toBe("recruiter");
    expect(screen.getByTestId("email").textContent).toBe("ann@example.com");
  });

  it("is signed out if the session cannot be read", async () => {
    vi.mocked(fetchAuthSession).mockRejectedValue(new Error("boom"));
    await renderProvider();
    expect(status()).toBe("signedOut");
  });
});

describe("roles", () => {
  it.each([
    [["admin"], "admin"],
    [["recruiter"], "recruiter"],
    [["recruiter", "admin"], "admin"],
    [["other"], "none"],
    [[], "none"],
    [undefined, "none"],
    ["admin", "none"], // a string, not a list: not trusted
    [[1, null, "recruiter"], "recruiter"],
  ])("groups %j give role %s", async (groups, role) => {
    vi.mocked(fetchAuthSession).mockResolvedValue(session(groups));
    await renderProvider();
    expect(status()).toBe("signedIn");
    expect(screen.getByTestId("role").textContent).toBe(role);
  });

  it("copes with a token that has no email", async () => {
    vi.mocked(fetchAuthSession).mockResolvedValue(session(["admin"], null));
    await renderProvider();
    expect(screen.getByTestId("email").textContent).toBe("");
  });
});

describe("signIn", () => {
  it("signs in and loads the user", async () => {
    vi.mocked(signIn).mockResolvedValue({ isSignedIn: true, nextStep: { signInStep: "DONE" } } as never);
    await renderProvider();
    vi.mocked(fetchAuthSession).mockResolvedValue(session(["admin"]));

    let result;
    await act(async () => {
      result = await auth.signIn("  ann@example.com ", "pw");
    });

    expect(result).toBe("done");
    expect(signIn).toHaveBeenCalledWith({ username: "ann@example.com", password: "pw" });
    expect(status()).toBe("signedIn");
    expect(screen.getByTestId("role").textContent).toBe("admin");
  });

  it("asks for a new password on first sign-in, then finishes", async () => {
    vi.mocked(signIn).mockResolvedValue({
      isSignedIn: false,
      nextStep: { signInStep: "CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED" },
    } as never);
    vi.mocked(confirmSignIn).mockResolvedValue({ isSignedIn: true, nextStep: { signInStep: "DONE" } } as never);
    await renderProvider();

    let result;
    await act(async () => {
      result = await auth.signIn("ann@example.com", "temp");
    });
    expect(result).toBe("new_password");
    expect(status()).toBe("signedOut");

    vi.mocked(fetchAuthSession).mockResolvedValue(session(["recruiter"]));
    await act(async () => auth.completeNewPassword("Brand-new-pass1!"));

    expect(confirmSignIn).toHaveBeenCalledWith({ challengeResponse: "Brand-new-pass1!" });
    expect(status()).toBe("signedIn");
  });

  it("shows a friendly message for a wrong password, never the service text", async () => {
    const error = Object.assign(new Error("Incorrect username or password. (internal detail)"), {
      name: "NotAuthorizedException",
    });
    vi.mocked(signIn).mockRejectedValue(error);
    await renderProvider();

    await act(async () => {
      await expect(auth.signIn("ann@example.com", "bad")).rejects.toThrow("Incorrect email or password.");
    });
    expect(status()).toBe("signedOut");
  });

  it("gives a generic message for an unknown error", async () => {
    vi.mocked(signIn).mockRejectedValue(new Error("something odd"));
    await renderProvider();
    await act(async () => {
      await expect(auth.signIn("a@b.c", "x")).rejects.toThrow("Could not sign in. Try again.");
    });
  });

  it("reports a rejected new password", async () => {
    vi.mocked(confirmSignIn).mockRejectedValue(Object.assign(new Error("policy"), { name: "InvalidPasswordException" }));
    await renderProvider();
    await act(async () => {
      await expect(auth.completeNewPassword("weak")).rejects.toThrow(/does not meet the rules/);
    });
  });

  it("asks for a reset code with the trimmed email", async () => {
    vi.mocked(resetPassword).mockResolvedValue({} as never);
    await renderProvider();
    await act(async () => auth.requestPasswordReset(" ann@example.com "));
    expect(resetPassword).toHaveBeenCalledWith({ username: "ann@example.com" });
  });

  it("does not reveal an unknown email when asking for a code", async () => {
    vi.mocked(resetPassword).mockRejectedValue(Object.assign(new Error("x"), { name: "UserNotFoundException" }));
    await renderProvider();
    await act(async () => auth.requestPasswordReset("nobody@example.com"));
  });

  it("reports other failures when asking for a code", async () => {
    vi.mocked(resetPassword).mockRejectedValue(Object.assign(new Error("x"), { name: "LimitExceededException" }));
    await renderProvider();
    await act(async () => {
      await expect(auth.requestPasswordReset("a@b.c")).rejects.toThrow(/Too many attempts/);
    });
    vi.mocked(resetPassword).mockRejectedValue(new Error("odd"));
    await act(async () => {
      await expect(auth.requestPasswordReset("a@b.c")).rejects.toThrow("Could not send the code. Try again.");
    });
  });

  it("confirms the reset with the code and the new password", async () => {
    vi.mocked(confirmResetPassword).mockResolvedValue(undefined as never);
    await renderProvider();
    await act(async () => auth.confirmPasswordReset("ann@example.com", " 123456 ", "Brand-new-pass1!"));
    expect(confirmResetPassword).toHaveBeenCalledWith({
      username: "ann@example.com",
      confirmationCode: "123456",
      newPassword: "Brand-new-pass1!",
    });
  });

  it("gives friendly messages for a wrong or expired code", async () => {
    await renderProvider();
    vi.mocked(confirmResetPassword).mockRejectedValue(Object.assign(new Error("x"), { name: "CodeMismatchException" }));
    await act(async () => {
      await expect(auth.confirmPasswordReset("a@b.c", "1", "p")).rejects.toThrow(/code is not right/);
    });
    vi.mocked(confirmResetPassword).mockRejectedValue(Object.assign(new Error("x"), { name: "ExpiredCodeException" }));
    await act(async () => {
      await expect(auth.confirmPasswordReset("a@b.c", "1", "p")).rejects.toThrow(/has expired/);
    });
    vi.mocked(confirmResetPassword).mockRejectedValue(new Error("odd"));
    await act(async () => {
      await expect(auth.confirmPasswordReset("a@b.c", "1", "p")).rejects.toThrow("Could not reset the password. Try again.");
    });
  });

  it("reports too many attempts", async () => {
    vi.mocked(signIn).mockRejectedValue(Object.assign(new Error("x"), { name: "LimitExceededException" }));
    await renderProvider();
    await act(async () => {
      await expect(auth.signIn("a@b.c", "x")).rejects.toThrow(/Too many attempts/);
    });
  });

  it("picks up the session when one already exists", async () => {
    vi.mocked(signIn).mockRejectedValue(Object.assign(new Error("x"), { name: "UserAlreadyAuthenticatedException" }));
    await renderProvider();
    vi.mocked(fetchAuthSession).mockResolvedValue(session(["recruiter"]));
    await act(async () => {
      expect(await auth.signIn("a@b.c", "x")).toBe("done");
    });
    expect(status()).toBe("signedIn");
  });
});

describe("signOut", () => {
  it("signs out and clears the user", async () => {
    vi.mocked(fetchAuthSession).mockResolvedValue(session(["admin"]));
    vi.mocked(signOut).mockResolvedValue(undefined as never);
    await renderProvider();

    await act(async () => auth.signOut());

    expect(signOut).toHaveBeenCalled();
    expect(status()).toBe("signedOut");
    expect(screen.getByTestId("role").textContent).toBe("none");
  });

  it("clears the user even if the sign-out call fails", async () => {
    vi.mocked(fetchAuthSession).mockResolvedValue(session(["admin"]));
    vi.mocked(signOut).mockRejectedValue(new Error("offline"));
    await renderProvider();

    await act(async () => {
      await expect(auth.signOut()).rejects.toThrow("offline");
    });
    expect(status()).toBe("signedOut");
  });
});

describe("useAuth", () => {
  it("throws outside the provider", () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    expect(() => render(<Probe />)).toThrow(/inside AuthProvider/);
    spy.mockRestore();
  });
});

describe("expired session", () => {
  it("signs out when the API answers 401", async () => {
    vi.mocked(fetchAuthSession).mockResolvedValue(session(["admin"]));
    vi.mocked(signOut).mockResolvedValue(undefined as never);
    await renderProvider();
    expect(status()).toBe("signedIn");

    const { default: apiClient } = await import("../../api/client");
    apiClient.defaults.adapter = (config) =>
      Promise.reject(
        Object.assign(new Error("401"), {
          isAxiosError: true,
          config,
          response: { status: 401, data: {}, headers: {}, statusText: "", config },
        }),
      );
    vi.mocked(readAuthSettings).mockReturnValue(null); // skip token lookup
    await act(async () => {
      await apiClient.get("/jobs").catch(() => {});
    });

    await waitFor(() => expect(status()).toBe("signedOut"));
    expect(signOut).toHaveBeenCalled();
  });
});
