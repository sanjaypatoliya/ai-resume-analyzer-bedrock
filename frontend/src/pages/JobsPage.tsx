import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { apiErrorMessage } from "../api/errors";
import { useCreateJob, useDeleteJob, useJobs, useUpdateJob } from "../hooks/useJobs";
import type { Job } from "../types";

const TITLE_MAX = 200;
const DESCRIPTION_MAX = 10_000;

interface JobFormProps {
  initial?: Job;
  onDone: () => void;
}

function JobForm({ initial, onDone }: JobFormProps) {
  const create = useCreateJob();
  const update = useUpdateJob();
  const [title, setTitle] = useState(initial?.title ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [error, setError] = useState<string | null>(null);
  const busy = create.isPending || update.isPending;

  async function submit(event: FormEvent) {
    event.preventDefault();
    const input = { title: title.trim(), description: description.trim() };
    if (!input.title || !input.description) {
      setError("Enter a title and a description.");
      return;
    }
    setError(null);
    try {
      if (initial) await update.mutateAsync({ jobId: initial.job_id, input });
      else await create.mutateAsync(input);
      onDone();
    } catch (e) {
      setError(apiErrorMessage(e, "Could not save the job. Try again."));
    }
  }

  return (
    <form onSubmit={submit} className="space-y-3 bg-white rounded-2xl border border-stone-100 shadow-sm p-5">
      <div>
        <label htmlFor="job-title" className="block text-sm font-medium text-stone-700">Title</label>
        <input
          id="job-title"
          value={title}
          maxLength={TITLE_MAX}
          onChange={(e) => setTitle(e.target.value)}
          className="mt-1 w-full rounded-lg border border-stone-200 px-3 py-2 text-sm"
        />
      </div>
      <div>
        <label htmlFor="job-description" className="block text-sm font-medium text-stone-700">Job description</label>
        <textarea
          id="job-description"
          value={description}
          maxLength={DESCRIPTION_MAX}
          rows={8}
          onChange={(e) => setDescription(e.target.value)}
          className="mt-1 w-full rounded-lg border border-stone-200 px-3 py-2 text-sm"
        />
      </div>
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      <div className="flex gap-2">
        <button type="submit" disabled={busy} className="px-4 py-2 text-sm text-white bg-primary-600 rounded-lg hover:bg-primary-700 disabled:opacity-50">
          {busy ? "Saving…" : initial ? "Save changes" : "Create job"}
        </button>
        <button type="button" onClick={onDone} disabled={busy} className="px-4 py-2 text-sm text-stone-600 border border-stone-200 rounded-lg hover:bg-stone-50">
          Cancel
        </button>
      </div>
    </form>
  );
}

function JobRow({ job, onEdit }: { job: Job; onEdit: () => void }) {
  const remove = useDeleteJob();
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirmDelete() {
    setError(null);
    try {
      await remove.mutateAsync(job.job_id);
    } catch (e) {
      setError(apiErrorMessage(e, "Could not delete the job. Try again."));
      setConfirming(false);
    }
  }

  return (
    <li className="bg-white rounded-2xl border border-stone-100 shadow-sm p-5 space-y-2">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <Link to={`/jobs/${job.job_id}`} className="font-medium text-primary-700 hover:underline">
            {job.title}
          </Link>
          <p className="mt-1 text-sm text-stone-600 line-clamp-2 whitespace-pre-line">{job.description}</p>
          <p className="mt-1 text-xs text-stone-400">Created {new Date(job.created_at).toLocaleDateString()}</p>
        </div>
        <div className="flex shrink-0 items-center gap-2 text-sm">
          {confirming ? (
            <>
              <span className="text-stone-600">Delete this job and its candidates?</span>
              <button onClick={() => void confirmDelete()} disabled={remove.isPending} className="px-3 py-1 text-white bg-red-600 rounded-lg hover:bg-red-700 disabled:opacity-50">
                Yes, delete
              </button>
              <button onClick={() => setConfirming(false)} className="px-3 py-1 text-stone-600 border border-stone-200 rounded-lg">
                No
              </button>
            </>
          ) : (
            <>
              <button onClick={onEdit} className="px-3 py-1 text-primary-600 border border-primary-200 rounded-lg hover:bg-primary-50">
                Edit
              </button>
              <button onClick={() => setConfirming(true)} className="px-3 py-1 text-red-600 border border-red-200 rounded-lg hover:bg-red-50">
                Delete
              </button>
            </>
          )}
        </div>
      </div>
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
    </li>
  );
}

export function JobsPage() {
  const { data: jobs, isLoading, isError, error, refetch } = useJobs();
  const [creating, setCreating] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);

  return (
    <main className="mx-auto max-w-4xl p-6 space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold text-stone-900">Jobs</h1>
        {!creating && (
          <button onClick={() => { setCreating(true); setEditingId(null); }} className="px-4 py-2 text-sm text-white bg-primary-600 rounded-lg hover:bg-primary-700">
            New job
          </button>
        )}
      </div>

      {creating && <JobForm onDone={() => setCreating(false)} />}

      {isLoading && <p className="text-stone-500">Loading jobs…</p>}
      {isError && (
        <div role="alert" className="text-sm text-red-600">
          {apiErrorMessage(error, "Could not load your jobs.")}{" "}
          <button onClick={() => void refetch()} className="underline">Try again</button>
        </div>
      )}
      {jobs && jobs.length === 0 && !creating && (
        <p className="text-stone-500">No jobs yet. Create one to start ranking candidates.</p>
      )}

      <ul className="space-y-3">
        {jobs?.map((job) =>
          editingId === job.job_id ? (
            <li key={job.job_id}>
              <JobForm initial={job} onDone={() => setEditingId(null)} />
            </li>
          ) : (
            <JobRow key={job.job_id} job={job} onEdit={() => { setEditingId(job.job_id); setCreating(false); }} />
          ),
        )}
      </ul>
    </main>
  );
}
