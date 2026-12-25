import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ProtectedRoute } from "../../auth/ProtectedRoute";
import { useAuth } from "../../auth/useAuth";

vi.mock("../../auth/useAuth", () => ({ useAuth: vi.fn() }));

const signOut = vi.fn();
function setAuth(value: object) {
  vi.mocked(useAuth).mockReturnValue({ signOut, ...value } as never);
}

function LoginSpy() {
  const location = useLocation();
  const from = (location.state as { from?: { pathname: string } } | null)?.from?.pathname;
  return <p>login page, from {from}</p>;
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/login" element={<LoginSpy />} />
        <Route element={<ProtectedRoute />}>
          <Route path="/jobs" element={<p>jobs page</p>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => vi.clearAllMocks());

describe("ProtectedRoute", () => {
  it("shows a loading message while the session is read", () => {
    setAuth({ status: "loading", user: null });
    renderAt("/jobs");
    expect(screen.getByText(/Loading/)).toBeInTheDocument();
    expect(screen.queryByText("jobs page")).not.toBeInTheDocument();
  });

  it("sends a signed-out visitor to the login page and remembers where they were going", () => {
    setAuth({ status: "signedOut", user: null });
    renderAt("/jobs");
    expect(screen.getByText("login page, from /jobs")).toBeInTheDocument();
    expect(screen.queryByText("jobs page")).not.toBeInTheDocument();
  });

  it("shows the page, the email and the role to a signed-in user", () => {
    setAuth({ status: "signedIn", user: { email: "ann@example.com", groups: ["recruiter"], role: "recruiter" } });
    renderAt("/jobs");
    expect(screen.getByText("jobs page")).toBeInTheDocument();
    expect(screen.getByText("ann@example.com")).toBeInTheDocument();
    expect(screen.getByText("recruiter")).toBeInTheDocument();
  });

  it("signs out from the header", async () => {
    setAuth({ status: "signedIn", user: { email: "ann@example.com", groups: ["admin"], role: "admin" } });
    renderAt("/jobs");
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(signOut).toHaveBeenCalledOnce();
  });

  it("does not show the page to a user with no role", async () => {
    setAuth({ status: "signedIn", user: { email: "bob@example.com", groups: [], role: null } });
    renderAt("/jobs");
    expect(screen.getByText("No access")).toBeInTheDocument();
    expect(screen.queryByText("jobs page")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(signOut).toHaveBeenCalledOnce();
  });
});
