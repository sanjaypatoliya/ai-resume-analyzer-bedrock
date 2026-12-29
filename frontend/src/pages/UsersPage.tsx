import { useState } from "react";
import { Link } from "react-router-dom";
import { apiErrorMessage } from "../api/errors";
import { useCheckUser, useDeleteUserData, useReassignJobs } from "../hooks/useUserAdmin";
import type { UserDataCounts } from "../types";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function UsersPage() {
  const [userId, setUserId] = useState("");
  const [checked, setChecked] = useState<{ id: string; counts: UserDataCounts } | null>(null);
  const [newOwner, setNewOwner] = useState("");
  const [confirmText, setConfirmText] = useState("");
  const [deleteJobs, setDeleteJobs] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const check = useCheckUser();
  const reassign = useReassignJobs();
  const remove = useDeleteUserData();
  const busy = check.isPending || reassign.isPending || remove.isPending;

  const id = userId.trim();
  const idOk = UUID.test(id);

  function reset() {
    setChecked(null);
    setNewOwner("");
    setConfirmText("");
    setDeleteJobs(false);
  }

  async function runCheck(target: string) {
    setError(null);
    try {
      setChecked({ id: target, counts: await check.mutateAsync(target) });
    } catch (e) {
      setChecked(null);
      setError(apiErrorMessage(e));
    }
  }

  async function onCheck(e: React.FormEvent) {
    e.preventDefault();
    setMessage(null);
    reset();
    await runCheck(id);
  }

  async function onReassign(e: React.FormEvent) {
    e.preventDefault();
    if (!checked) return;
    setError(null);
    try {
      const { jobs } = await reassign.mutateAsync({ userId: checked.id, newOwnerId: newOwner.trim() });
      setMessage(`Moved ${jobs} job${jobs === 1 ? "" : "s"} to ${newOwner.trim()}.`);
      setNewOwner("");
      await runCheck(checked.id);
    } catch (e) {
      setError(apiErrorMessage(e));
    }
  }

  async function onDelete() {
    if (!checked) return;
    setError(null);
    try {
      const done = await remove.mutateAsync({ userId: checked.id, deleteJobs });
      setMessage(
        `Deleted ${done.files} file(s), ${done.candidates} candidate(s) and ${done.jobs} job(s) of ${checked.id}.`,
      );
      reset();
    } catch (e) {
      setError(apiErrorMessage(e));
    }
  }

  const newOwnerOk = UUID.test(newOwner.trim()) && newOwner.trim().toLowerCase() !== checked?.id.toLowerCase();
  const hasJobs = (checked?.counts.jobs ?? 0) > 0;
  const confirmed = !!checked && confirmText.trim() === checked.id;

  return (
    <main className="max-w-2xl mx-auto px-4 py-8 space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold text-stone-900">Users</h1>
        <Link to="/" className="text-sm text-primary-700 hover:underline">
          Back to jobs
        </Link>
      </div>
      <p className="text-sm text-stone-600">
        Hand over a user&apos;s jobs, or delete their data. Use the user&apos;s Cognito id (the <code>sub</code>).
      </p>

      {message && <p role="status" className="p-3 text-sm rounded-lg bg-green-50 text-green-800">{message}</p>}
      {error && <p role="alert" className="p-3 text-sm rounded-lg bg-red-50 text-red-700">{error}</p>}

      <form onSubmit={onCheck} className="flex gap-2">
        <input
          aria-label="User id"
          value={userId}
          onChange={(e) => setUserId(e.target.value)}
          placeholder="User id"
          className="flex-1 px-3 py-2 text-sm border border-stone-300 rounded-lg"
        />
        <button
          type="submit"
          disabled={!idOk || busy}
          className="px-4 py-2 text-sm text-white bg-primary-600 rounded-lg disabled:opacity-50"
        >
          Check
        </button>
      </form>
      {id && !idOk && <p className="text-xs text-stone-500">That does not look like a user id (36 characters with dashes).</p>}

      {checked && (
        <section className="bg-white rounded-2xl border border-stone-100 shadow-sm p-6 space-y-5">
          <p className="text-sm text-stone-800">
            <span className="font-medium">{checked.id}</span> owns {checked.counts.jobs} job
            {checked.counts.jobs === 1 ? "" : "s"}, {checked.counts.candidates} candidate
            {checked.counts.candidates === 1 ? "" : "s"} and {checked.counts.files} file
            {checked.counts.files === 1 ? "" : "s"}.
          </p>

          {hasJobs && (
            <form onSubmit={onReassign} className="space-y-2">
              <label className="block text-sm font-medium text-stone-700" htmlFor="new-owner">
                Give the jobs to
              </label>
              <div className="flex gap-2">
                <input
                  id="new-owner"
                  value={newOwner}
                  onChange={(e) => setNewOwner(e.target.value)}
                  placeholder="New owner's user id"
                  className="flex-1 px-3 py-2 text-sm border border-stone-300 rounded-lg"
                />
                <button
                  type="submit"
                  disabled={!newOwnerOk || busy}
                  className="px-4 py-2 text-sm text-white bg-primary-600 rounded-lg disabled:opacity-50"
                >
                  Reassign
                </button>
              </div>
              <p className="text-xs text-stone-500">
                The id is not looked up. Check it is right: the new owner gets the jobs, candidates and files.
              </p>
            </form>
          )}

          {hasJobs && !deleteJobs ? (
            <button
              type="button"
              onClick={() => setDeleteJobs(true)}
              className="text-xs text-red-700 underline"
            >
              Delete the jobs instead of reassigning
            </button>
          ) : (
            <div className="space-y-2 border-t border-stone-100 pt-4">
              <p className="text-sm text-red-700">
                This permanently deletes the user&apos;s {hasJobs ? "jobs, " : ""}candidates and resume files. It cannot
                be undone. The sign-in account stays.
              </p>
              <label className="block text-xs text-stone-600" htmlFor="confirm-id">
                Type the user id to confirm
              </label>
              <input
                id="confirm-id"
                value={confirmText}
                onChange={(e) => setConfirmText(e.target.value)}
                className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg"
              />
              <button
                type="button"
                onClick={() => void onDelete()}
                disabled={!confirmed || busy}
                className="px-4 py-2 text-sm text-white bg-red-600 rounded-lg disabled:opacity-50"
              >
                Delete data
              </button>
            </div>
          )}
        </section>
      )}
    </main>
  );
}
