import { useState, type ChangeEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { apiErrorMessage } from "../api/errors";
import { fetchResumeUrl, useCandidates, useDeleteCandidate, useJob } from "../hooks/useCandidates";
import { useCandidateUploads, type UploadItem } from "../hooks/useCandidateUploads";
import type { Candidate } from "../types";

const STATUS_TEXT: Record<UploadItem["status"], string> = {
  queued: "Waiting",
  uploading: "Uploading…",
  analysing: "Analysing…",
  failed: "Failed",
};

function UploadQueue({
  items,
  onRetry,
  onDismiss,
}: {
  items: UploadItem[];
  onRetry: (id: string) => void;
  onDismiss: (id: string) => void;
}) {
  if (items.length === 0) return null;
  return (
    <ul className="space-y-2" aria-label="Upload queue">
      {items.map((item) => (
        <li key={item.id} className="flex items-center justify-between gap-3 bg-white rounded-xl border border-stone-100 px-4 py-2 text-sm">
          <span className="truncate text-stone-800">{item.file.name}</span>
          <span className="flex shrink-0 items-center gap-3">
            <span className={item.status === "failed" ? "text-red-600" : "text-stone-500"}>
              {item.status === "failed" && item.error ? item.error : STATUS_TEXT[item.status]}
            </span>
            {item.status === "failed" && (
              <>
                <button onClick={() => onRetry(item.id)} className="text-primary-600 hover:underline">Retry</button>
                <button onClick={() => onDismiss(item.id)} className="text-stone-500 hover:underline">Dismiss</button>
              </>
            )}
          </span>
        </li>
      ))}
    </ul>
  );
}

function scoreBar(score: number): string {
  if (score >= 80) return "bg-emerald-500";
  if (score >= 60) return "bg-amber-500";
  return "bg-rose-500";
}

const SECTION_TITLE = "text-xs font-semibold uppercase tracking-wide text-stone-500";

function CandidateDetails({ candidate }: { candidate: Candidate }) {
  return (
    <div className="mt-4 space-y-6 border-t border-stone-100 pt-4 text-sm text-stone-700">
      <section>
        <h4 className={SECTION_TITLE}>Scores</h4>
        <ul className="mt-3 space-y-4">
          {candidate.categories.map((category) => (
            <li key={category.name}>
              <div className="flex items-baseline justify-between">
                <span className="font-medium text-stone-900">{category.name}</span>
                <span className="font-semibold text-stone-900">{category.score}</span>
              </div>
              <div
                role="progressbar"
                aria-label={`${category.name} score`}
                aria-valuenow={category.score}
                aria-valuemin={0}
                aria-valuemax={100}
                className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-stone-100"
              >
                <div className={`h-full rounded-full ${scoreBar(category.score)}`} style={{ width: `${Math.min(100, Math.max(0, category.score))}%` }} />
              </div>
              <p className="mt-1 text-stone-600">{category.rationale}</p>
            </li>
          ))}
        </ul>
      </section>
      {candidate.skills.length > 0 && (
        <section>
          <h4 className={SECTION_TITLE}>Skills</h4>
          <ul className="mt-3 flex flex-wrap gap-1.5">
            {candidate.skills.map((skill) => (
              <li key={skill} className="rounded-full bg-primary-50 px-2.5 py-0.5 text-xs font-medium text-primary-700">{skill}</li>
            ))}
          </ul>
        </section>
      )}
      {candidate.experience.length > 0 && (
        <section>
          <h4 className={SECTION_TITLE}>Experience</h4>
          <ul className="mt-3 space-y-3 border-l-2 border-stone-100 pl-4">
            {candidate.experience.map((item, index) => (
              <li key={index}>
                <p className="font-medium text-stone-900">{item.title}</p>
                <p className="text-stone-500">{item.company} · {item.duration}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
      {candidate.education.length > 0 && (
        <section>
          <h4 className={SECTION_TITLE}>Education</h4>
          <ul className="mt-3 space-y-3 border-l-2 border-stone-100 pl-4">
            {candidate.education.map((item, index) => (
              <li key={index}>
                <p className="font-medium text-stone-900">{item.degree}</p>
                <p className="text-stone-500">{item.institution} · {item.year}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function CandidateRow({ candidate, rank, jobId }: { candidate: Candidate; rank: number; jobId: string }) {
  const [open, setOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [opening, setOpening] = useState(false);
  const [resumeError, setResumeError] = useState<string | null>(null);
  const remove = useDeleteCandidate(jobId);

  // The tab opens first, inside the click, so the browser's popup blocker allows it.
  async function viewResume() {
    setResumeError(null);
    setOpening(true);
    const tab = window.open("", "_blank");
    if (tab) tab.opener = null;
    try {
      const url = await fetchResumeUrl(jobId, candidate.candidate_id);
      if (tab) tab.location.href = url;
      else window.open(url, "_blank", "noopener");
    } catch (error) {
      tab?.close();
      setResumeError(apiErrorMessage(error, "Could not open the resume."));
    } finally {
      setOpening(false);
    }
  }

  return (
    <li className="bg-white rounded-2xl border border-stone-100 shadow-sm p-4">
      <div className="flex items-center justify-between gap-4">
        <div className="flex min-w-0 items-center gap-4">
          <span className="w-6 text-sm text-stone-400">{rank}</span>
          <div className="min-w-0">
            <p className="font-medium text-stone-900 truncate">{candidate.candidate_name ?? "Name not found in resume"}</p>
            <p className="text-sm text-stone-500 truncate">
              {candidate.candidate_email ?? "Email not found in resume"} · {candidate.file_name}
            </p>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-3">
          <span className={`rounded-full px-3 py-1 text-sm font-semibold ${scoreTone(candidate.overall_score)}`} aria-label={`Score ${candidate.overall_score}`}>
            {candidate.overall_score}
          </span>
          <button
            onClick={() => setOpen((value) => !value)}
            aria-expanded={open}
            className="px-3 py-1 text-sm text-primary-600 border border-primary-200 rounded-lg hover:bg-primary-50"
          >
            {open ? "Hide details" : "Show details"}
          </button>
          <button
            onClick={() => void viewResume()}
            disabled={opening}
            className="px-3 py-1 text-sm text-primary-600 border border-primary-200 rounded-lg hover:bg-primary-50 disabled:opacity-50"
          >
            View resume
          </button>
          {!confirming && (
            <button
              onClick={() => setConfirming(true)}
              className="px-3 py-1 text-sm text-red-600 border border-red-200 rounded-lg hover:bg-red-50"
            >
              Delete
            </button>
          )}
        </div>
      </div>
      {resumeError && (
        <p role="alert" className="mt-3 text-sm text-red-600">{resumeError}</p>
      )}
      {confirming && (
        <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
          <span className="text-red-700">Delete this resume and its score permanently?</span>
          <button
            onClick={() => remove.mutate(candidate.candidate_id, { onSuccess: () => setConfirming(false) })}
            disabled={remove.isPending}
            className="px-3 py-1 text-white bg-red-600 rounded-lg disabled:opacity-50"
          >
            Yes, delete
          </button>
          <button
            onClick={() => {
              remove.reset();
              setConfirming(false);
            }}
            disabled={remove.isPending}
            className="text-stone-600 hover:underline"
          >
            Cancel
          </button>
          {remove.isError && (
            <span role="alert" className="text-red-600">
              {apiErrorMessage(remove.error, "Could not delete the resume.")}
            </span>
          )}
        </div>
      )}
      {open && <CandidateDetails candidate={candidate} />}
    </li>
  );
}

function scoreTone(score: number): string {
  if (score >= 80) return "bg-emerald-100 text-emerald-800";
  if (score >= 60) return "bg-amber-100 text-amber-800";
  return "bg-rose-100 text-rose-800";
}

type Tab = "description" | "candidates";

function TabButton({ id, label, active, onSelect }: { id: Tab; label: string; active: boolean; onSelect: (id: Tab) => void }) {
  return (
    <button
      role="tab"
      id={`tab-${id}`}
      aria-selected={active}
      aria-controls={`panel-${id}`}
      onClick={() => onSelect(id)}
      className={`px-4 py-2 text-sm font-medium border-b-2 -mb-px ${
        active ? "border-primary-600 text-primary-600" : "border-transparent text-stone-500 hover:text-stone-700"
      }`}
    >
      {label}
    </button>
  );
}

export function JobPage() {
  const { jobId = "" } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const tab: Tab = searchParams.get("tab") === "candidates" ? "candidates" : "description";
  function selectTab(next: Tab) {
    setSearchParams(next === "candidates" ? { tab: "candidates" } : {}, { replace: true });
  }
  const job = useJob(jobId);
  const candidates = useCandidates(jobId);
  const uploads = useCandidateUploads(jobId);

  function onPick(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []);
    event.target.value = "";
    void uploads.addFiles(files);
  }

  if (job.isLoading) return <p className="p-6 text-stone-500">Loading job…</p>;
  if (job.isError || !job.data) {
    return (
      <main className="mx-auto max-w-4xl p-6 space-y-3">
        <p role="alert" className="text-red-600">{apiErrorMessage(job.error, "Could not load this job.")}</p>
        <Link to="/" className="text-primary-600 hover:underline">Back to jobs</Link>
      </main>
    );
  }

  return (
    <main className="mx-auto max-w-4xl p-6 space-y-6">
      <div>
        <Link to="/" className="text-sm text-primary-600 hover:underline">← All jobs</Link>
        <h1 className="mt-2 text-2xl font-semibold text-stone-900">{job.data.title}</h1>
      </div>

      <div role="tablist" aria-label="Job sections" className="flex gap-2 border-b border-stone-200">
        <TabButton id="description" label="Job description" active={tab === "description"} onSelect={selectTab} />
        <TabButton
          id="candidates"
          label={candidates.data ? `Candidates (${candidates.data.length})` : "Candidates"}
          active={tab === "candidates"}
          onSelect={selectTab}
        />
      </div>

      {tab === "description" && (
        <section role="tabpanel" id="panel-description" aria-labelledby="tab-description">
          <p className="text-sm text-stone-600 whitespace-pre-line">{job.data.description}</p>
        </section>
      )}

      {tab === "candidates" && (
        <div role="tabpanel" id="panel-candidates" aria-labelledby="tab-candidates" className="space-y-6">
          <section className="space-y-3">
            <label className="inline-block px-4 py-2 text-sm text-white bg-primary-600 rounded-lg hover:bg-primary-700 cursor-pointer">
              Add resumes
              <input type="file" accept=".pdf,application/pdf" multiple onChange={onPick} className="sr-only" aria-label="Add resumes" />
            </label>
            <span className="ml-3 text-sm text-stone-500">PDF only, up to 10 at a time.</span>
            {uploads.notice && <p role="status" className="text-sm text-amber-700">{uploads.notice}</p>}
            <UploadQueue items={uploads.items} onRetry={(id) => void uploads.retry(id)} onDismiss={uploads.dismiss} />
          </section>

          <section className="space-y-3">
            <h2 className="text-lg font-medium text-stone-900">Candidates</h2>
            {candidates.isLoading && <p className="text-stone-500">Loading candidates…</p>}
            {candidates.isError && (
              <p role="alert" className="text-sm text-red-600">
                {apiErrorMessage(candidates.error, "Could not load the candidates.")}
              </p>
            )}
            {candidates.data && candidates.data.length === 0 && (
              <p className="text-stone-500">No candidates yet. Add resumes to rank them against this job.</p>
            )}
            <ol className="space-y-3">
              {candidates.data?.map((candidate, index) => (
                <CandidateRow key={candidate.candidate_id} candidate={candidate} rank={index + 1} jobId={jobId} />
              ))}
            </ol>
          </section>
        </div>
      )}
    </main>
  );
}
