import { useState, type FormEvent } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../auth/useAuth";

const MIN_PASSWORD = 12;

/** Same rules as the user pool: at least 12 characters, upper and lower case, a number and a symbol. */
export function passwordProblem(password: string): string | null {
  if (password.length < MIN_PASSWORD) return `Use at least ${MIN_PASSWORD} characters.`;
  if (!/[a-z]/.test(password)) return "Add a lower case letter.";
  if (!/[A-Z]/.test(password)) return "Add an upper case letter.";
  if (!/\d/.test(password)) return "Add a number.";
  if (!/[^A-Za-z0-9]/.test(password)) return "Add a symbol.";
  return null;
}

export function LoginPage() {
  const { status, configured, user, signIn, completeNewPassword, requestPasswordReset, confirmPasswordReset, signOut } = useAuth();
  const location = useLocation();
  const from = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname ?? "/";

  const [step, setStep] = useState<"credentials" | "new_password" | "forgot" | "reset">("credentials");
  const [code, setCode] = useState("");
  const [info, setInfo] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (status === "signedIn" && user?.role) return <Navigate to={from} replace />;

  function backToSignIn(message: string | null = null) {
    setStep("credentials");
    setPassword("");
    setNewPassword("");
    setConfirm("");
    setCode("");
    setError(null);
    setInfo(message);
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (step === "credentials") {
        if ((await signIn(email, password)) === "new_password") setStep("new_password");
      } else if (step === "forgot") {
        await requestPasswordReset(email);
        setInfo("If that email has an account, we sent a code. Check your inbox and spam folder.");
        setStep("reset");
      } else if (step === "reset") {
        const problem = passwordProblem(newPassword);
        if (problem) return setError(problem);
        if (newPassword !== confirm) return setError("The two passwords do not match.");
        await confirmPasswordReset(email, code, newPassword);
        backToSignIn("Password updated. Sign in with your new password.");
      } else {
        const problem = passwordProblem(newPassword);
        if (problem) return setError(problem);
        if (newPassword !== confirm) return setError("The two passwords do not match.");
        await completeNewPassword(newPassword);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not sign in. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const input = "w-full px-3 py-2 border border-stone-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-200";

  return (
    <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-slate-50 to-primary-50 px-4">
      <div className="w-full max-w-sm bg-white rounded-2xl shadow-sm border border-stone-100 p-8 space-y-6">
        <h1 className="text-2xl font-bold text-stone-900 text-center">Resume Analyzer</h1>

        {!configured ? (
          <p role="alert" className="text-sm text-red-600">
            Sign-in is not set up. Set VITE_COGNITO_USER_POOL_ID and VITE_COGNITO_CLIENT_ID and rebuild the app.
          </p>
        ) : status === "signedIn" && user && !user.role ? (
          <div className="space-y-4 text-center">
            <p role="alert" className="text-sm text-stone-600">
              {user.email} has no role yet. Ask an administrator to add you to a group.
            </p>
            <button onClick={() => void signOut()} className="px-4 py-2 text-sm text-primary-600 border border-primary-200 rounded-lg hover:bg-primary-50">
              Sign out
            </button>
          </div>
        ) : (
          <form onSubmit={submit} className="space-y-4">
            {step === "credentials" ? (
              <>
                <div>
                  <label htmlFor="email" className="block text-sm font-medium text-stone-700 mb-1">Email</label>
                  <input id="email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} className={input} />
                </div>
                <div>
                  <label htmlFor="password" className="block text-sm font-medium text-stone-700 mb-1">Password</label>
                  <input id="password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} className={input} />
                </div>
              </>
            ) : step === "forgot" ? (
              <>
                <p className="text-sm text-stone-600">Enter your email and we will send a code to reset your password.</p>
                <div>
                  <label htmlFor="reset-email" className="block text-sm font-medium text-stone-700 mb-1">Email</label>
                  <input id="reset-email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} className={input} />
                </div>
              </>
            ) : step === "reset" ? (
              <>
                {info && <p role="status" className="text-sm text-stone-600">{info}</p>}
                <div>
                  <label htmlFor="reset-code" className="block text-sm font-medium text-stone-700 mb-1">Code from the email</label>
                  <input id="reset-code" inputMode="numeric" autoComplete="one-time-code" required value={code} onChange={(e) => setCode(e.target.value)} className={input} />
                </div>
                <p className="text-sm text-stone-600">
                  Choose a new password: at least 12 characters with upper and lower case letters, a number and a symbol.
                </p>
                <div>
                  <label htmlFor="new-password" className="block text-sm font-medium text-stone-700 mb-1">New password</label>
                  <input id="new-password" type="password" autoComplete="new-password" required value={newPassword} onChange={(e) => setNewPassword(e.target.value)} className={input} />
                </div>
                <div>
                  <label htmlFor="confirm-password" className="block text-sm font-medium text-stone-700 mb-1">Repeat new password</label>
                  <input id="confirm-password" type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} className={input} />
                </div>
              </>
            ) : (
              <>
                <p className="text-sm text-stone-600">
                  Choose a new password: at least 12 characters with upper and lower case letters, a number and a symbol.
                </p>
                <div>
                  <label htmlFor="new-password" className="block text-sm font-medium text-stone-700 mb-1">New password</label>
                  <input id="new-password" type="password" autoComplete="new-password" required value={newPassword} onChange={(e) => setNewPassword(e.target.value)} className={input} />
                </div>
                <div>
                  <label htmlFor="confirm-password" className="block text-sm font-medium text-stone-700 mb-1">Repeat new password</label>
                  <input id="confirm-password" type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} className={input} />
                </div>
              </>
            )}
            {step === "credentials" && info && <p role="status" className="text-sm text-primary-700">{info}</p>}
            {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
            <button type="submit" disabled={busy} className="w-full py-2 bg-primary-600 text-white text-sm font-semibold rounded-lg hover:bg-primary-700 disabled:opacity-50">
              {busy
                ? "Please wait…"
                : step === "credentials"
                  ? "Sign in"
                  : step === "forgot"
                    ? "Send code"
                    : step === "reset"
                      ? "Reset password"
                      : "Set password and sign in"}
            </button>
            {step === "credentials" && (
              <button type="button" onClick={() => { setError(null); setInfo(null); setStep("forgot"); }} className="w-full text-sm text-primary-600 hover:underline">
                Forgot password?
              </button>
            )}
            {(step === "forgot" || step === "reset") && (
              <button type="button" onClick={() => backToSignIn()} className="w-full text-sm text-stone-600 hover:underline">
                Back to sign in
              </button>
            )}
          </form>
        )}
      </div>
    </div>
  );
}
