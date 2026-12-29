import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LoginPage, passwordProblem } from "../../pages/LoginPage";
import { useAuth } from "../../auth/useAuth";

vi.mock("../../auth/useAuth", () => ({ useAuth: vi.fn() }));

const signIn = vi.fn();
const completeNewPassword = vi.fn();
const signOut = vi.fn();
const requestPasswordReset = vi.fn();
const confirmPasswordReset = vi.fn();

function setAuth(value: object = {}) {
  vi.mocked(useAuth).mockReturnValue({
    status: "signedOut",
    configured: true,
    user: null,
    signIn,
    completeNewPassword,
    requestPasswordReset,
    confirmPasswordReset,
    signOut,
    ...value,
  } as never);
}

function renderLogin(from?: string) {
  return render(
    <MemoryRouter initialEntries={[from ? { pathname: "/login", state: { from: { pathname: from } } } : "/login"]}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/" element={<p>home</p>} />
        <Route path="/jobs" element={<p>jobs page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

async function fillCredentials() {
  await userEvent.type(screen.getByLabelText("Email"), "ann@example.com");
  await userEvent.type(screen.getByLabelText("Password"), "secret-pass");
  await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

beforeEach(() => {
  vi.clearAllMocks();
  setAuth();
});

describe("forgot password", () => {
  async function openForgot() {
    renderLogin();
    await userEvent.click(screen.getByRole("button", { name: "Forgot password?" }));
  }

  it("sends a code for the email, then asks for the code and a new password", async () => {
    requestPasswordReset.mockResolvedValue(undefined);
    await openForgot();
    await userEvent.type(screen.getByLabelText("Email"), "ann@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Send code" }));
    expect(requestPasswordReset).toHaveBeenCalledWith("ann@example.com");
    expect(await screen.findByRole("status")).toHaveTextContent(/If that email has an account/);
    expect(screen.getByLabelText("Code from the email")).toBeInTheDocument();
  });

  it("resets the password and returns to sign-in with a message", async () => {
    requestPasswordReset.mockResolvedValue(undefined);
    confirmPasswordReset.mockResolvedValue(undefined);
    await openForgot();
    await userEvent.type(screen.getByLabelText("Email"), "ann@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Send code" }));
    await userEvent.type(await screen.findByLabelText("Code from the email"), "123456");
    await userEvent.type(screen.getByLabelText("New password"), "Brand-new-pass1!");
    await userEvent.type(screen.getByLabelText("Repeat new password"), "Brand-new-pass1!");
    await userEvent.click(screen.getByRole("button", { name: "Reset password" }));
    expect(confirmPasswordReset).toHaveBeenCalledWith("ann@example.com", "123456", "Brand-new-pass1!");
    expect(await screen.findByRole("status")).toHaveTextContent("Password updated");
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("checks the password rules and the repeat before calling Cognito", async () => {
    requestPasswordReset.mockResolvedValue(undefined);
    await openForgot();
    await userEvent.type(screen.getByLabelText("Email"), "ann@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Send code" }));
    await userEvent.type(await screen.findByLabelText("Code from the email"), "123456");
    await userEvent.type(screen.getByLabelText("New password"), "short");
    await userEvent.type(screen.getByLabelText("Repeat new password"), "short");
    await userEvent.click(screen.getByRole("button", { name: "Reset password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/at least 12/);
    await userEvent.clear(screen.getByLabelText("New password"));
    await userEvent.type(screen.getByLabelText("New password"), "Brand-new-pass1!");
    await userEvent.click(screen.getByRole("button", { name: "Reset password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The two passwords do not match.");
    expect(confirmPasswordReset).not.toHaveBeenCalled();
  });

  it("shows the error for a wrong code and stays on the form", async () => {
    requestPasswordReset.mockResolvedValue(undefined);
    confirmPasswordReset.mockRejectedValue(new Error("That code is not right. Check the email and try again."));
    await openForgot();
    await userEvent.type(screen.getByLabelText("Email"), "ann@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Send code" }));
    await userEvent.type(await screen.findByLabelText("Code from the email"), "000000");
    await userEvent.type(screen.getByLabelText("New password"), "Brand-new-pass1!");
    await userEvent.type(screen.getByLabelText("Repeat new password"), "Brand-new-pass1!");
    await userEvent.click(screen.getByRole("button", { name: "Reset password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/code is not right/);
    expect(screen.getByLabelText("Code from the email")).toBeInTheDocument();
  });

  it("shows the error when the code cannot be sent, and can go back to sign-in", async () => {
    requestPasswordReset.mockRejectedValue(new Error("Too many attempts. Wait a few minutes and try again."));
    await openForgot();
    await userEvent.type(screen.getByLabelText("Email"), "ann@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Send code" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Too many attempts/);
    await userEvent.click(screen.getByRole("button", { name: "Back to sign in" }));
    expect(screen.getByLabelText("Password")).toBeInTheDocument();
  });
});

describe("LoginPage", () => {
  it("signs in with the email and password", async () => {
    signIn.mockResolvedValue("done");
    renderLogin();
    await fillCredentials();
    expect(signIn).toHaveBeenCalledWith("ann@example.com", "secret-pass");
  });

  it("shows the error when sign-in fails", async () => {
    signIn.mockRejectedValue(new Error("Incorrect email or password."));
    renderLogin();
    await fillCredentials();
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
  });

  it("moves to the new-password form on first sign-in", async () => {
    signIn.mockResolvedValue("new_password");
    renderLogin();
    await fillCredentials();
    expect(await screen.findByLabelText("New password")).toBeInTheDocument();
    expect(screen.queryByLabelText("Email")).not.toBeInTheDocument();
  });

  describe("new password", () => {
    async function toNewPassword() {
      signIn.mockResolvedValue("new_password");
      renderLogin();
      await fillCredentials();
      await screen.findByLabelText("New password");
    }

    async function submit(newPassword: string, repeat: string) {
      await userEvent.type(screen.getByLabelText("New password"), newPassword);
      await userEvent.type(screen.getByLabelText("Repeat new password"), repeat);
      await userEvent.click(screen.getByRole("button", { name: /Set password/ }));
    }

    it("sends a good matching password", async () => {
      completeNewPassword.mockResolvedValue(undefined);
      await toNewPassword();
      await submit("Brand-new-pass1!", "Brand-new-pass1!");
      expect(completeNewPassword).toHaveBeenCalledWith("Brand-new-pass1!");
    });

    it("refuses a weak password without calling Cognito", async () => {
      await toNewPassword();
      await submit("short", "short");
      expect(await screen.findByRole("alert")).toHaveTextContent("at least 12");
      expect(completeNewPassword).not.toHaveBeenCalled();
    });

    it("refuses two different passwords", async () => {
      await toNewPassword();
      await submit("Brand-new-pass1!", "Brand-new-pass2!");
      expect(await screen.findByRole("alert")).toHaveTextContent("do not match");
      expect(completeNewPassword).not.toHaveBeenCalled();
    });

    it("shows the error if Cognito rejects it", async () => {
      completeNewPassword.mockRejectedValue(new Error("That password does not meet the rules."));
      await toNewPassword();
      await submit("Brand-new-pass1!", "Brand-new-pass1!");
      expect(await screen.findByRole("alert")).toHaveTextContent("does not meet the rules");
    });
  });

  it("goes back to the page the visitor wanted once signed in", () => {
    setAuth({ status: "signedIn", user: { email: "a@b.c", groups: ["admin"], role: "admin" } });
    renderLogin("/jobs");
    expect(screen.getByText("jobs page")).toBeInTheDocument();
  });

  it("goes to the home page when there was no earlier page", () => {
    setAuth({ status: "signedIn", user: { email: "a@b.c", groups: ["admin"], role: "admin" } });
    renderLogin();
    expect(screen.getByText("home")).toBeInTheDocument();
  });

  it("says so when the user has no role, and lets them sign out", async () => {
    setAuth({ status: "signedIn", user: { email: "a@b.c", groups: [], role: null } });
    renderLogin();
    expect(screen.getByRole("alert")).toHaveTextContent("has no role");
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(signOut).toHaveBeenCalled();
  });

  it("says sign-in is not set up when the build has no settings", () => {
    setAuth({ configured: false });
    renderLogin();
    expect(screen.getByRole("alert")).toHaveTextContent("not set up");
    expect(screen.queryByLabelText("Email")).not.toBeInTheDocument();
  });

  it("disables the button while signing in", async () => {
    let finish: (v: string) => void = () => {};
    signIn.mockReturnValue(new Promise((r) => (finish = r)));
    renderLogin();
    await fillCredentials();
    expect(screen.getByRole("button", { name: /Please wait/ })).toBeDisabled();
    finish("done");
    await waitFor(() => expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled());
  });
});

describe("passwordProblem", () => {
  it.each([
    ["Short1!", "at least 12"],
    ["ALLUPPER1234!!", "lower case"],
    ["alllower1234!!", "upper case"],
    ["NoDigitsHere!!!", "number"],
    ["NoSymbolsHere123", "symbol"],
  ])("%s -> %s", (password, text) => {
    expect(passwordProblem(password)).toContain(text);
  });

  it("accepts a password that follows every rule", () => {
    expect(passwordProblem("Brand-new-pass1!")).toBeNull();
  });
});
