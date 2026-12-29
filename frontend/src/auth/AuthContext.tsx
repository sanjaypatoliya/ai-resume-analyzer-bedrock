import { createContext, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  confirmResetPassword,
  confirmSignIn,
  fetchAuthSession,
  resetPassword,   signIn as amplifySignIn,
  signOut as amplifySignOut,
} from "aws-amplify/auth";
import { setUnauthorizedHandler } from "../api/client";
import { readAuthSettings } from "./config";
import { authErrorMessage } from "./errors";

export type Role = "admin" | "recruiter";

export interface AuthUser {
  email: string;
  groups: string[];
  /** The role the API will accept. null when the user is in neither group: no access. */
  role: Role | null;
}

export type AuthStatus = "loading" | "signedOut" | "signedIn";
export type SignInResult = "done" | "new_password";

export interface AuthContextValue {
  status: AuthStatus;
  /** False when the build has no Cognito settings. */
  configured: boolean;
  user: AuthUser | null;
  signIn: (email: string, password: string) => Promise<SignInResult>;
  completeNewPassword: (newPassword: string) => Promise<void>;
  /** Ask Cognito to email a reset code. Looks the same whether or not the email has an account. */
  requestPasswordReset: (email: string) => Promise<void>;
  confirmPasswordReset: (email: string, code: string, newPassword: string) => Promise<void>;
  signOut: () => Promise<void>;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

function roleOf(groups: string[]): Role | null {
  if (groups.includes("admin")) return "admin";
  if (groups.includes("recruiter")) return "recruiter";
  return null;
}

async function loadUser(): Promise<AuthUser | null> {
  try {
    const { tokens } = await fetchAuthSession();
    if (!tokens) return null;
    const raw = tokens.accessToken.payload["cognito:groups"];
    const groups = Array.isArray(raw) ? raw.filter((g): g is string => typeof g === "string") : [];
    const email = tokens.idToken?.payload.email;
    return { email: typeof email === "string" ? email : "", groups, role: roleOf(groups) };
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const configured = useMemo(() => readAuthSettings() !== null, []);
  const [status, setStatus] = useState<AuthStatus>(configured ? "loading" : "signedOut");
  const [user, setUser] = useState<AuthUser | null>(null);

  const refresh = useCallback(async () => {
    const loaded = await loadUser();
    setUser(loaded);
    setStatus(loaded ? "signedIn" : "signedOut");
  }, []);

  useEffect(() => {
    if (configured) void refresh();
  }, [configured, refresh]);

  const signIn = useCallback(
    async (email: string, password: string): Promise<SignInResult> => {
      try {
        const result = await amplifySignIn({ username: email.trim(), password });
        if (result.nextStep.signInStep === "CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED") {
          return "new_password";
        }
        if (!result.isSignedIn) throw new Error("Unsupported sign-in step");
      } catch (error) {
        // Already holding a session: nothing to sign in, just pick it up
        if (!(error instanceof Error && error.name === "UserAlreadyAuthenticatedException")) {
          throw new Error(authErrorMessage(error));
        }
      }
      await refresh();
      return "done";
    },
    [refresh],
  );

  const completeNewPassword = useCallback(
    async (newPassword: string) => {
      try {
        await confirmSignIn({ challengeResponse: newPassword });
      } catch (error) {
        throw new Error(authErrorMessage(error));
      }
      await refresh();
    },
    [refresh],
  );

  const requestPasswordReset = useCallback(async (email: string) => {
    try {
      await resetPassword({ username: email.trim() });
    } catch (error) {
      // Do not reveal which emails have an account
      if (error instanceof Error && error.name === "UserNotFoundException") return;
      throw new Error(authErrorMessage(error, "Could not send the code. Try again."));
    }
  }, []);

  const confirmPasswordReset = useCallback(async (email: string, code: string, newPassword: string) => {
    try {
      await confirmResetPassword({ username: email.trim(), confirmationCode: code.trim(), newPassword });
    } catch (error) {
      throw new Error(authErrorMessage(error, "Could not reset the password. Try again."));
    }
  }, []);

  const signOut = useCallback(async () => {
    try {
      await amplifySignOut();
    } finally {
      setUser(null);
      setStatus("signedOut");
    }
  }, []);

  // A 401 from the API means the session is no good: sign out, the routes send us to /login
  useEffect(() => {
    setUnauthorizedHandler(() => {
      void amplifySignOut().catch(() => {});
      setUser(null);
      setStatus("signedOut");
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  const value = useMemo(
    () => ({ status, configured, user, signIn, completeNewPassword, requestPasswordReset, confirmPasswordReset, signOut }),
    [status, configured, user, signIn, completeNewPassword, requestPasswordReset, confirmPasswordReset, signOut],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
