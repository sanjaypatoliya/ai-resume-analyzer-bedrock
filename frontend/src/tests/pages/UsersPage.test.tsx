import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AxiosError } from "axios";
import { beforeEach, describe, expect, it, vi } from "vitest";
import apiClient from "../../api/client";
import { UsersPage } from "../../pages/UsersPage";

vi.mock("../../api/client", () => ({
  default: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
}));

const api = vi.mocked(apiClient);
const ALICE = "11111111-1111-4111-8111-111111111111";
const BOB = "22222222-2222-4222-8222-222222222222";

function failure(status: number, detail?: string) {
  return new AxiosError("failed", "ERR", undefined, undefined, { status, data: { detail } } as never);
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <UsersPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function check(id = ALICE) {
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("User id"), id);
  await user.click(screen.getByRole("button", { name: "Check" }));
  return user;
}

beforeEach(() => {
  vi.resetAllMocks();
  api.delete.mockResolvedValue({ data: { files: 4, candidates: 3, jobs: 2 } });
});

describe("check", () => {
  it("asks for a dry run and shows the counts", async () => {
    renderPage();
    await check();
    expect(await screen.findByText(/owns 2 jobs, 3 candidates and 4 files/)).toBeInTheDocument();
    expect(api.delete).toHaveBeenCalledWith(`/admin/users/${ALICE}/data`, { params: { dry_run: true } });
  });

  it("will not check something that is not a user id", async () => {
    renderPage();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("User id"), "alice");
    expect(screen.getByRole("button", { name: "Check" })).toBeDisabled();
    expect(screen.getByText(/does not look like a user id/)).toBeInTheDocument();
    expect(api.delete).not.toHaveBeenCalled();
  });

  it("shows the API's error", async () => {
    api.delete.mockRejectedValue(failure(403));
    renderPage();
    await check();
    expect(await screen.findByRole("alert")).toHaveTextContent("You do not have permission");
    expect(screen.queryByText(/owns/)).not.toBeInTheDocument();
  });
});

describe("reassign", () => {
  it("needs a valid owner that is not the same user", async () => {
    renderPage();
    const user = await check();
    await screen.findByText(/owns 2 jobs/);
    const button = screen.getByRole("button", { name: "Reassign" });
    await user.type(screen.getByLabelText("Give the jobs to"), "bob");
    expect(button).toBeDisabled();
    await user.clear(screen.getByLabelText("Give the jobs to"));
    await user.type(screen.getByLabelText("Give the jobs to"), ALICE);
    expect(button).toBeDisabled();
    await user.clear(screen.getByLabelText("Give the jobs to"));
    await user.type(screen.getByLabelText("Give the jobs to"), BOB);
    expect(button).toBeEnabled();
  });

  it("sends the new owner, reports the move and checks again", async () => {
    renderPage();
    const user = await check();
    await screen.findByText(/owns 2 jobs/);
    api.post.mockResolvedValue({ data: { jobs: 2 } });
    api.delete.mockResolvedValue({ data: { files: 0, candidates: 0, jobs: 0 } });

    await user.type(screen.getByLabelText("Give the jobs to"), BOB);
    await user.click(screen.getByRole("button", { name: "Reassign" }));

    expect(await screen.findByRole("status")).toHaveTextContent(`Moved 2 jobs to ${BOB}`);
    expect(api.post).toHaveBeenCalledWith(`/admin/users/${ALICE}/reassign-jobs`, { new_owner_id: BOB });
    expect(await screen.findByText(/owns 0 jobs/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Give the jobs to")).not.toBeInTheDocument();
  });

  it("shows a failure", async () => {
    renderPage();
    const user = await check();
    await screen.findByText(/owns 2 jobs/);
    api.post.mockRejectedValue(failure(400, "New owner is the same user"));
    await user.type(screen.getByLabelText("Give the jobs to"), BOB);
    await user.click(screen.getByRole("button", { name: "Reassign" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("New owner is the same user");
  });
});

describe("delete", () => {
  it("hides delete while the user has jobs, until the admin chooses to delete them", async () => {
    renderPage();
    const user = await check();
    await screen.findByText(/owns 2 jobs/);
    expect(screen.queryByRole("button", { name: "Delete data" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Delete the jobs instead/ }));
    expect(screen.getByRole("button", { name: "Delete data" })).toBeDisabled();
  });

  it("deletes the jobs too, only after the id is typed", async () => {
    renderPage();
    const user = await check();
    await screen.findByText(/owns 2 jobs/);
    await user.click(screen.getByRole("button", { name: /Delete the jobs instead/ }));
    api.delete.mockClear();
    api.delete.mockResolvedValue({ data: { files: 4, candidates: 3, jobs: 2 } });

    await user.type(screen.getByLabelText(/Type the user id/), BOB);
    expect(screen.getByRole("button", { name: "Delete data" })).toBeDisabled();
    await user.clear(screen.getByLabelText(/Type the user id/));
    await user.type(screen.getByLabelText(/Type the user id/), ALICE);
    await user.click(screen.getByRole("button", { name: "Delete data" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Deleted 4 file(s), 3 candidate(s) and 2 job(s)");
    expect(api.delete).toHaveBeenCalledWith(`/admin/users/${ALICE}/data`, { params: { delete_jobs: true } });
    expect(screen.queryByText(/owns/)).not.toBeInTheDocument();
  });

  it("offers delete straight away for a user with no jobs, without delete_jobs", async () => {
    api.delete.mockResolvedValue({ data: { files: 1, candidates: 0, jobs: 0 } });
    renderPage();
    const user = await check();
    await screen.findByText(/owns 0 jobs/);
    expect(screen.queryByLabelText("Give the jobs to")).not.toBeInTheDocument();
    api.delete.mockClear();
    api.delete.mockResolvedValue({ data: { files: 1, candidates: 0, jobs: 0 } });

    await user.type(screen.getByLabelText(/Type the user id/), ALICE);
    await user.click(screen.getByRole("button", { name: "Delete data" }));

    await waitFor(() => expect(api.delete).toHaveBeenCalledWith(`/admin/users/${ALICE}/data`, { params: undefined }));
  });

  it("shows the 409 when jobs appeared since the check", async () => {
    api.delete.mockResolvedValue({ data: { files: 0, candidates: 0, jobs: 0 } });
    renderPage();
    const user = await check();
    await screen.findByText(/owns 0 jobs/);
    api.delete.mockRejectedValue(failure(409, "User still owns 1 job(s). Reassign them first."));
    await user.type(screen.getByLabelText(/Type the user id/), ALICE);
    await user.click(screen.getByRole("button", { name: "Delete data" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("User still owns 1 job(s)");
  });
});
