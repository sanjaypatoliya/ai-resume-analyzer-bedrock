import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AxiosError } from "axios";
import { beforeEach, describe, expect, it, vi } from "vitest";
import apiClient from "../../api/client";
import { JobsPage } from "../../pages/JobsPage";
import type { Job } from "../../types";

vi.mock("../../api/client", () => ({
  default: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
}));

const api = vi.mocked(apiClient);

function job(id: string, title: string): Job {
  return {
    job_id: id,
    owner_id: "u1",
    title,
    description: `${title} description`,
    created_at: "2026-12-01T10:00:00+00:00",
    updated_at: "2026-12-01T10:00:00+00:00",
  };
}

const JOBS = [job("j1", "Python developer"), job("j2", "Data engineer")];

function failure(status: number, detail?: string) {
  return new AxiosError("failed", "ERR", undefined, undefined, { status, data: { detail } } as never);
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <JobsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.resetAllMocks();
  api.get.mockResolvedValue({ data: JOBS });
});

describe("list", () => {
  it("shows the jobs, each linking to its page", async () => {
    renderPage();
    const link = await screen.findByRole("link", { name: "Python developer" });
    expect(link).toHaveAttribute("href", "/jobs/j1");
    expect(screen.getByRole("link", { name: "Data engineer" })).toHaveAttribute("href", "/jobs/j2");
    expect(api.get).toHaveBeenCalledWith("/jobs");
  });

  it("shows a loading message first", () => {
    api.get.mockReturnValue(new Promise(() => {}));
    renderPage();
    expect(screen.getByText(/Loading jobs/)).toBeInTheDocument();
  });

  it("shows an empty state", async () => {
    api.get.mockResolvedValue({ data: [] });
    renderPage();
    expect(await screen.findByText(/No jobs yet/)).toBeInTheDocument();
  });

  it("shows an error with a way to retry", async () => {
    api.get.mockRejectedValueOnce(failure(500));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load your jobs.");
    api.get.mockResolvedValue({ data: JOBS });
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Python developer")).toBeInTheDocument();
  });

  it("says so on a 403", async () => {
    api.get.mockRejectedValue(failure(403, "Forbidden"));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("You do not have permission");
  });
});

describe("create", () => {
  async function open() {
    renderPage();
    await screen.findByText("Python developer");
    await userEvent.click(screen.getByRole("button", { name: "New job" }));
  }

  it("creates a job, trims the text, closes the form and reloads the list", async () => {
    api.post.mockResolvedValue({ data: job("j3", "New") });
    await open();
    await userEvent.type(screen.getByLabelText("Title"), "  QA engineer ");
    await userEvent.type(screen.getByLabelText("Job description"), " Test things ");
    api.get.mockResolvedValue({ data: [...JOBS, job("j3", "QA engineer")] });
    await userEvent.click(screen.getByRole("button", { name: "Create job" }));

    expect(api.post).toHaveBeenCalledWith("/jobs", { title: "QA engineer", description: "Test things" });
    expect(await screen.findByText("QA engineer")).toBeInTheDocument();
    expect(screen.queryByLabelText("Title")).not.toBeInTheDocument();
  });

  it("does not send an empty form", async () => {
    await open();
    await userEvent.type(screen.getByLabelText("Title"), "   ");
    await userEvent.click(screen.getByRole("button", { name: "Create job" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Enter a title and a description.");
    expect(api.post).not.toHaveBeenCalled();
  });

  it("keeps the form and shows the error when saving fails", async () => {
    api.post.mockRejectedValue(failure(500));
    await open();
    await userEvent.type(screen.getByLabelText("Title"), "T");
    await userEvent.type(screen.getByLabelText("Job description"), "D");
    await userEvent.click(screen.getByRole("button", { name: "Create job" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not save the job.");
    expect(screen.getByLabelText("Title")).toHaveValue("T");
  });

  it("cancel closes the form", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByLabelText("Title")).not.toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
  });
});

describe("edit", () => {
  async function openFirst() {
    renderPage();
    await screen.findByText("Python developer");
    await userEvent.click(screen.getAllByRole("button", { name: "Edit" })[0]);
  }

  it("fills the form and saves changes with a PATCH", async () => {
    api.patch.mockResolvedValue({ data: job("j1", "Senior Python developer") });
    await openFirst();
    const title = screen.getByLabelText("Title");
    expect(title).toHaveValue("Python developer");
    await userEvent.clear(title);
    await userEvent.type(title, "Senior Python developer");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith("/jobs/j1", {
        title: "Senior Python developer",
        description: "Python developer description",
      }),
    );
    await waitFor(() => expect(screen.queryByLabelText("Title")).not.toBeInTheDocument());
  });

  it("shows a 404 when the job is gone", async () => {
    api.patch.mockRejectedValue(failure(404, "Job not found"));
    await openFirst();
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Job not found");
  });
});

describe("delete", () => {
  it("asks first, then deletes and reloads", async () => {
    api.delete.mockResolvedValue({});
    renderPage();
    await screen.findByText("Python developer");
    await userEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
    expect(api.delete).not.toHaveBeenCalled();

    api.get.mockResolvedValue({ data: [JOBS[1]] });
    await userEvent.click(screen.getByRole("button", { name: "Yes, delete" }));

    expect(api.delete).toHaveBeenCalledWith("/jobs/j1");
    await waitFor(() => expect(screen.queryByText("Python developer")).not.toBeInTheDocument());
    expect(screen.getByText("Data engineer")).toBeInTheDocument();
  });

  it("No leaves the job alone", async () => {
    renderPage();
    await screen.findByText("Python developer");
    await userEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
    await userEvent.click(screen.getByRole("button", { name: "No" }));
    expect(api.delete).not.toHaveBeenCalled();
    expect(screen.getAllByRole("button", { name: "Delete" })).toHaveLength(2);
  });

  it("shows the error on that job when deleting fails", async () => {
    api.delete.mockRejectedValue(failure(500));
    renderPage();
    await screen.findByText("Python developer");
    const first = screen.getAllByRole("listitem")[0];
    await userEvent.click(within(first).getByRole("button", { name: "Delete" }));
    await userEvent.click(within(first).getByRole("button", { name: "Yes, delete" }));
    expect(await within(first).findByRole("alert")).toHaveTextContent("Could not delete the job.");
    expect(screen.getByText("Python developer")).toBeInTheDocument();
  });
});
