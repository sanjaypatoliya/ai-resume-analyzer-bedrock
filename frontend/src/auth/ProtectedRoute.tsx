import { Link, Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "./useAuth";

/** Layout for every page that needs a signed-in user with a role. */
export function ProtectedRoute() {
  const { status, user, signOut } = useAuth();
  const location = useLocation();

  if (status === "loading") {
    return <p className="p-8 text-center text-stone-500">Loading…</p>;
  }
  if (status === "signedOut" || !user) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  if (!user.role) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 px-4">
        <div className="max-w-md bg-white rounded-2xl border border-stone-100 shadow-sm p-8 text-center space-y-4">
          <h1 className="text-xl font-semibold text-stone-900">No access</h1>
          <p className="text-sm text-stone-600">
            {user.email} is signed in but has not been given a role yet. Ask an administrator to add you to a group.
          </p>
          <button onClick={() => void signOut()} className="px-4 py-2 text-sm text-primary-600 border border-primary-200 rounded-lg hover:bg-primary-50">
            Sign out
          </button>
        </div>
      </div>
    );
  }

  return (
    <>
      <header className="flex items-center justify-end gap-3 px-4 py-2 text-sm text-stone-600 border-b border-stone-100 bg-white">
        {user.role === "admin" && (
          <Link to="/admin/users" className="text-primary-700 hover:underline">
            Users
          </Link>
        )}
        <span>{user.email}</span>
        <span className="px-2 py-0.5 rounded-full bg-primary-100 text-primary-700 text-xs font-medium">{user.role}</span>
        <button onClick={() => void signOut()} className="px-3 py-1 text-primary-600 border border-primary-200 rounded-lg hover:bg-primary-50">
          Sign out
        </button>
      </header>
      <Outlet />
    </>
  );
}

/** Inside ProtectedRoute: only admins get through; everyone else goes back to the jobs page. */
export function AdminRoute() {
  const { user } = useAuth();
  return user?.role === "admin" ? <Outlet /> : <Navigate to="/" replace />;
}
