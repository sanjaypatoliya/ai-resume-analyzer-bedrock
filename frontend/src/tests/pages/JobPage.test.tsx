import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AxiosError } from "axios";
import { beforeEach, describe, expect, it, vi } from "vitest";
import apiClient from "../../api/client";
import { uploadToS3 } from "../../api/s3Upload";
import { JobPage } from "../../pages/JobPage";
import type { Candidate, Job } from "../../types";

vi.mock("../../api/client", () => ({ default: { get: vi.fn(), post: vi.fn(), delete: vi.fn() } }));
vi.mock("../../api/s3Upload", () => ({ uploadToS3: vi.fn() }));

const api = vi.mocked(apiClient);
const s3 = vi.mocked(uploadToS3);

const JOB: Job = {
  job_id: "j1",
  owner_id: "u1",
  title: "Python developer",
  description: "Build APIs",
  created_at: "2026-12-01T10:00:00+00:00",
  updated_at: "2026-12-01T10:00:00+00:00",
};

function candidate(id: string, name: string | null, score: number): Candidate {
  return {
    job_id: "j1",
    candidate_id: id,
    file_name: `${id}.pdf`,
    s3_key: `uploads/u1/j1/x/${id}.pdf`,
    status: "done",
    created_at: "2026-12-02T10:00:00+00:00",
    candidate_name: name,
    candidate_email: name ? `${name.toLowerCase()}@example.com` : null,
    overall_score: score,
    categories: [{ name: "Skills Match", score: 80, rationale: "Strong Python" }],
    skills: ["Python", "AWS"],
    experience: [{ title: "Dev", company: "Acme", duration: "2021-2024" }],
    education: [{ degree: "BS CS", institution: "Uni", year: "2020" }],
  };
}

function failure(status: number, detail?: string) {
  return new AxiosError("failed", "ERR", undefined, undefined, { status, data: { detail } } as never);
}

function pdf(name: string) {
  return new File(["%PDF"], name, { type: "application/pdf" });
}

let candidates: Candidate[];
let uploadCalls: string[][];
let analyseHandler: (key: string) => Promise<unknown>;

function route(url: string, body?: unknown) {
  if (url === "/jobs/j1/upload") {
    const names = (body as { file_names: string[] }).file_names;
    uploadCalls.push(names);
    return Promise.resolve({
      data: {
        uploads: names.map((name) => ({
          file_name: name,
          upload_url: "https://s3.example/up",
          upload_fields: { key: `uploads/u1/j1/x/${name}` },
          s3_key: `uploads/u1/j1/x/${name}`,
          expires_in: 300,
        })),
      },
    });
  }
  if (url === "/jobs/j1/candidates") return analyseHandler((body as { s3_key: string }).s3_key);
  return Promise.reject(new Error(`unexpected ${url}`));
}

function renderPage(path = "/jobs/j1?tab=candidates") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/" element={<p>jobs list</p>} />
          <Route path="/jobs/:jobId" element={<JobPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function pick(...files: File[]) {
  await userEvent.upload(await screen.findByLabelText("Add resumes"), files);
}

beforeEach(() => {
  vi.resetAllMocks();
  candidates = [];
  uploadCalls = [];
  analyseHandler = async (key) => {
    const name = key.split("/").pop()!.replace(".pdf", "");
    const created = candidate(name, name, 70);
    candidates.push(created);
    return { data: created };
  };
  api.get.mockImplementation((url: string) =>
    url === "/jobs/j1" ? Promise.resolve({ data: JOB }) : Promise.resolve({ data: candidates }),
  );
  api.post.mockImplementation(route as never);
  s3.mockResolvedValue(undefined);
});

describe("page", () => {
  it("opens on the job description, without the candidates", async () => {
    renderPage("/jobs/j1");
    expect(await screen.findByRole("heading", { name: "Python developer" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Job description" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("Build APIs")).toBeInTheDocument();
    expect(screen.queryByLabelText("Add resumes")).not.toBeInTheDocument();
    expect(screen.queryByText(/No candidates yet/)).not.toBeInTheDocument();
  });

  it("switches to the candidates tab and back", async () => {
    candidates = [candidate("a", "Asha", 90)];
    renderPage("/jobs/j1");
    await userEvent.click(await screen.findByRole("tab", { name: "Candidates (1)" }));
    expect(screen.getByLabelText("Add resumes")).toBeInTheDocument();
    expect(await screen.findByText("Asha")).toBeInTheDocument();
    expect(screen.queryByText("Build APIs")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Job description" }));
    expect(screen.getByText("Build APIs")).toBeInTheDocument();
    expect(screen.queryByText("Asha")).not.toBeInTheDocument();
  });

  it("opens on the candidates tab from ?tab=candidates, with an empty list", async () => {
    renderPage();
    expect(await screen.findByRole("heading", { name: "Python developer" })).toBeInTheDocument();
    expect(screen.queryByText("Build APIs")).not.toBeInTheDocument();
    expect(await screen.findByText(/No candidates yet/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /All jobs/ })).toHaveAttribute("href", "/");
  });

  it("shows not found for a job that is not yours", async () => {
    api.get.mockRejectedValue(failure(404, "Job not found"));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Job not found");
    expect(screen.getByRole("link", { name: "Back to jobs" })).toBeInTheDocument();
  });
});

describe("ranked candidates", () => {
  it("lists them in the order the API gives, with name, email and score", async () => {
    candidates = [candidate("a", "Asha", 90), candidate("b", "Ben", 70)];
    renderPage();
    const rows = await screen.findAllByRole("listitem");
    expect(within(rows[0]).getByText("Asha")).toBeInTheDocument();
    expect(within(rows[0]).getByLabelText("Score 90")).toBeInTheDocument();
    expect(within(rows[0]).getByText(/asha@example.com/)).toBeInTheDocument();
    expect(within(rows[1]).getByText("Ben")).toBeInTheDocument();
  });

  it("colours the score by band: green from 80, amber from 60, rose below", async () => {
    candidates = [candidate("a", "Asha", 90), candidate("b", "Ben", 65), candidate("c", "Chen", 41)];
    renderPage();
    expect(await screen.findByLabelText("Score 90")).toHaveClass("bg-emerald-100");
    expect(screen.getByLabelText("Score 65")).toHaveClass("bg-amber-100");
    expect(screen.getByLabelText("Score 41")).toHaveClass("bg-rose-100");
  });

  it("shows each category as a bar coloured by band, with the number kept as text", async () => {
    const c = candidate("a", "Asha", 90);
    c.categories = [
      { name: "Skills Match", score: 90, rationale: "Strong Python" },
      { name: "Keywords", score: 65, rationale: "Some gaps" },
      { name: "Education", score: 40, rationale: "Not related" },
    ];
    candidates = [c];
    renderPage();
    await screen.findByText("Asha");
    await userEvent.click(screen.getByRole("button", { name: "Show details" }));
    const bar = (name: string) => screen.getByRole("progressbar", { name: `${name} score` });
    expect(bar("Skills Match")).toHaveAttribute("aria-valuenow", "90");
    expect(bar("Skills Match").firstElementChild).toHaveClass("bg-emerald-500");
    expect(bar("Keywords").firstElementChild).toHaveClass("bg-amber-500");
    expect(bar("Education").firstElementChild).toHaveClass("bg-rose-500");
    expect(screen.getByText("Some gaps")).toBeInTheDocument();
  });

  it("says when the resume had no name or email", async () => {
    candidates = [candidate("a", null, 60)];
    renderPage();
    expect(await screen.findByText("Name not found in resume")).toBeInTheDocument();
    expect(screen.getByText(/Email not found in resume/)).toBeInTheDocument();
  });

  it("expands a row to show the analysis, and hides it again", async () => {
    candidates = [candidate("a", "Asha", 90)];
    renderPage();
    await screen.findByText("Asha");
    expect(screen.queryByText(/Strong Python/)).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Show details" }));
    expect(screen.getByText(/Strong Python/)).toBeInTheDocument();
    expect(screen.getByText("AWS")).toBeInTheDocument();
    expect(screen.getByText("Dev")).toBeInTheDocument();
    expect(screen.getByText("Acme · 2021-2024")).toBeInTheDocument();
    expect(screen.getByText("BS CS")).toBeInTheDocument();
    expect(screen.getByText("Uni · 2020")).toBeInTheDocument();
    expect(screen.queryByText("Suggestions")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Hide details" }));
    expect(screen.queryByText(/Strong Python/)).not.toBeInTheDocument();
  });

  it("shows an error when the list cannot be loaded", async () => {
    api.get.mockImplementation((url: string) =>
      url === "/jobs/j1" ? Promise.resolve({ data: JOB }) : Promise.reject(failure(500)),
    );
    renderPage();
    expect(await screen.findByText("Could not load the candidates.")).toBeInTheDocument();
  });
});

describe("adding resumes", () => {
  it("asks for upload URLs once for the batch, uploads and analyses each file, then shows them", async () => {
    renderPage();
    await pick(pdf("one.pdf"), pdf("two.pdf"));

    expect(await screen.findByText("one")).toBeInTheDocument();
    expect(screen.getByText("two")).toBeInTheDocument();
    expect(uploadCalls).toEqual([["one.pdf", "two.pdf"]]);
    expect(s3).toHaveBeenCalledTimes(2);
    expect(api.post).toHaveBeenCalledWith("/jobs/j1/candidates", { s3_key: "uploads/u1/j1/x/one.pdf" });
    // finished files leave the queue
    await waitFor(() => expect(screen.queryByLabelText("Upload queue")).not.toBeInTheDocument());
  });

  it("runs at most 3 analyses at a time", async () => {
    const gates: Array<() => void> = [];
    let inFlight = 0;
    let peak = 0;
    analyseHandler = async (key) => {
      inFlight += 1;
      peak = Math.max(peak, inFlight);
      await new Promise<void>((resolve) => gates.push(resolve));
      inFlight -= 1;
      const name = key.split("/").pop()!.replace(".pdf", "");
      const created = candidate(name, name, 70);
      candidates.push(created);
      return { data: created };
    };
    renderPage();
    await pick(...["a", "b", "c", "d", "e"].map((n) => pdf(`${n}.pdf`)));

    await waitFor(() => expect(gates).toHaveLength(3));
    expect(peak).toBe(3);
    expect(within(screen.getByLabelText("Upload queue")).getAllByText("Waiting")).toHaveLength(2);

    gates[0]();
    await waitFor(() => expect(gates).toHaveLength(4));
    gates[1]();
    gates[2]();
    await waitFor(() => expect(gates).toHaveLength(5));
    gates[3]();
    gates[4]();

    await waitFor(() => expect(screen.getAllByText(/^[a-e]$/)).toHaveLength(5));
    expect(peak).toBe(3);
  });

  it("skips files that are not PDFs and says so", async () => {
    renderPage();
    const input = await screen.findByLabelText("Add resumes");
    // userEvent.upload honours `accept`, so send the change directly
    const { fireEvent } = await import("@testing-library/react");
    fireEvent.change(input, { target: { files: [pdf("good.pdf"), new File(["x"], "notes.txt", { type: "text/plain" })] } });

    expect(await screen.findByRole("status")).toHaveTextContent("Only PDF files are accepted");
    expect(await screen.findByText("good")).toBeInTheDocument();
    expect(uploadCalls).toEqual([["good.pdf"]]);
  });

  it("takes only the first 10 files and says so", async () => {
    renderPage();
    await pick(...Array.from({ length: 12 }, (_, i) => pdf(`f${i}.pdf`)));
    expect(await screen.findByRole("status")).toHaveTextContent("Up to 10 files at a time");
    expect(uploadCalls[0]).toHaveLength(10);
  });

  it("does nothing when only non-PDF files are chosen", async () => {
    renderPage();
    const input = await screen.findByLabelText("Add resumes");
    const { fireEvent } = await import("@testing-library/react");
    fireEvent.change(input, { target: { files: [new File(["x"], "notes.txt")] } });
    expect(await screen.findByRole("status")).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
  });

  it("marks every file failed when the upload URLs cannot be fetched", async () => {
    api.post.mockRejectedValue(failure(404, "Job not found"));
    renderPage();
    await pick(pdf("a.pdf"), pdf("b.pdf"));
    const queue = await screen.findByLabelText("Upload queue");
    await waitFor(() => expect(within(queue).getAllByText("Job not found")).toHaveLength(2));
    expect(s3).not.toHaveBeenCalled();
  });
});

describe("a failed file", () => {
  it("shows the reason, leaves the other files alone, and can be retried", async () => {
    let attempts = 0;
    analyseHandler = async (key) => {
      const name = key.split("/").pop()!.replace(".pdf", "");
      if (name === "bad" && attempts++ === 0) throw failure(503, "AI service is busy. Try again shortly.");
      const created = candidate(name, name, 70);
      candidates.push(created);
      return { data: created };
    };
    renderPage();
    await pick(pdf("good.pdf"), pdf("bad.pdf"));

    expect(await screen.findByText("good")).toBeInTheDocument();
    const queue = await screen.findByLabelText("Upload queue");
    expect(within(queue).getByText("bad.pdf")).toBeInTheDocument();
    expect(within(queue).getByText("AI service is busy. Try again shortly.")).toBeInTheDocument();

    await userEvent.click(within(queue).getByRole("button", { name: "Retry" }));

    expect(await screen.findByText("bad")).toBeInTheDocument();
    // already uploaded: no second upload, no second S3 send
    expect(s3).toHaveBeenCalledTimes(2);
    expect(uploadCalls).toEqual([["good.pdf", "bad.pdf"]]);
    await waitFor(() => expect(screen.queryByLabelText("Upload queue")).not.toBeInTheDocument());
  });

  it("asks for a fresh upload URL when the S3 upload itself failed", async () => {
    s3.mockRejectedValueOnce(new Error("Upload failed (403)"));
    renderPage();
    await pick(pdf("a.pdf"));
    const queue = await screen.findByLabelText("Upload queue");
    expect(await within(queue).findByText("Could not process this file.")).toBeInTheDocument();

    await userEvent.click(within(queue).getByRole("button", { name: "Retry" }));

    expect(await screen.findByText("a")).toBeInTheDocument();
    expect(uploadCalls).toEqual([["a.pdf"], ["a.pdf"]]);
  });

  it("can be dismissed", async () => {
    analyseHandler = async () => {
      throw failure(422);
    };
    renderPage();
    await pick(pdf("a.pdf"));
    const queue = await screen.findByLabelText("Upload queue");
    expect(await within(queue).findByText("Check the values you entered.")).toBeInTheDocument();
    await userEvent.click(within(queue).getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByLabelText("Upload queue")).not.toBeInTheDocument();
  });
});

describe("delete a candidate", () => {
  async function openConfirm(name: string) {
    const row = (await screen.findByText(name)).closest("li") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "Delete" }));
    return row;
  }

  it("asks first, and Cancel deletes nothing", async () => {
    candidates = [candidate("a", "Asha", 90)];
    renderPage();
    const row = await openConfirm("Asha");
    expect(within(row).getByText(/permanently/)).toBeInTheDocument();

    await userEvent.click(within(row).getByRole("button", { name: "Cancel" }));

    expect(api.delete).not.toHaveBeenCalled();
    expect(within(row).getByRole("button", { name: "Delete" })).toBeInTheDocument();
  });

  it("deletes after Yes and refreshes the list", async () => {
    candidates = [candidate("a", "Asha", 90), candidate("b", "Ben", 70)];
    api.delete.mockImplementation(async () => {
      candidates = candidates.filter((c) => c.candidate_id !== "a");
      return { data: undefined };
    });
    renderPage();
    const row = await openConfirm("Asha");

    await userEvent.click(within(row).getByRole("button", { name: "Yes, delete" }));

    await waitFor(() => expect(screen.queryByText("Asha")).not.toBeInTheDocument());
    expect(api.delete).toHaveBeenCalledWith("/jobs/j1/candidates/a");
    expect(screen.getByText("Ben")).toBeInTheDocument();
  });

  it("shows the error and keeps the candidate when the delete fails", async () => {
    candidates = [candidate("a", "Asha", 90)];
    api.delete.mockRejectedValue(failure(404, "Candidate not found"));
    renderPage();
    const row = await openConfirm("Asha");

    await userEvent.click(within(row).getByRole("button", { name: "Yes, delete" }));

    expect(await within(row).findByRole("alert")).toHaveTextContent("Candidate not found");
    expect(screen.getByText("Asha")).toBeInTheDocument();
  });
});

describe("view a resume", () => {
  const PDF = "https://bucket.example.com/uploads/j1/x/a.pdf?sig=1";

  function fakeTab() {
    return { location: { href: "" }, close: vi.fn(), opener: {} } as unknown as Window;
  }

  // Lazy, so a failing promise is created only when the page asks, never unhandled.
  function resumeReturns(result: () => Promise<unknown>) {
    api.get.mockImplementation((url: string) => {
      if (url.endsWith("/resume")) return result() as never;
      return url === "/jobs/j1" ? Promise.resolve({ data: JOB }) : Promise.resolve({ data: candidates });
    });
  }

  it("opens a tab first, then sends it to the PDF link", async () => {
    candidates = [candidate("a", "Asha", 90)];
    resumeReturns(() => Promise.resolve({ data: { url: PDF } }));
    const tab = fakeTab();
    const open = vi.spyOn(window, "open").mockReturnValue(tab);
    renderPage();
    const row = (await screen.findByText("Asha")).closest("li") as HTMLElement;

    await userEvent.click(within(row).getByRole("button", { name: "View resume" }));

    await waitFor(() => expect(tab.location.href).toBe(PDF));
    expect(open).toHaveBeenCalledWith("", "_blank");
    expect(tab.opener).toBeNull();
    expect(api.get).toHaveBeenCalledWith("/jobs/j1/candidates/a/resume");
    open.mockRestore();
  });

  it("closes the blank tab and shows the error when the link fails", async () => {
    candidates = [candidate("a", "Asha", 90)];
    resumeReturns(() => Promise.reject(failure(404, "Resume not found")));
    const tab = fakeTab();
    const open = vi.spyOn(window, "open").mockReturnValue(tab);
    renderPage();
    const row = (await screen.findByText("Asha")).closest("li") as HTMLElement;

    await userEvent.click(within(row).getByRole("button", { name: "View resume" }));

    expect(await within(row).findByRole("alert")).toHaveTextContent("Resume not found");
    expect(tab.close).toHaveBeenCalled();
    expect(tab.location.href).toBe("");
    open.mockRestore();
  });

  it("opens the link directly when the browser blocked the blank tab", async () => {
    candidates = [candidate("a", "Asha", 90)];
    resumeReturns(() => Promise.resolve({ data: { url: PDF } }));
    const open = vi.spyOn(window, "open").mockReturnValue(null);
    renderPage();
    const row = (await screen.findByText("Asha")).closest("li") as HTMLElement;

    await userEvent.click(within(row).getByRole("button", { name: "View resume" }));

    await waitFor(() => expect(open).toHaveBeenCalledWith(PDF, "_blank", "noopener"));
    open.mockRestore();
  });
});
