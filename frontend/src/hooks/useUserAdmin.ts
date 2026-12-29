import { useMutation } from "@tanstack/react-query";
import apiClient from "../api/client";
import type { JobsReassigned, UserDataCounts } from "../types";

const base = (userId: string) => `/admin/users/${encodeURIComponent(userId)}`;

/** What deleting a user's data would remove. Deletes nothing. */
export function useCheckUser() {
  return useMutation({
    mutationFn: async (userId: string) =>
      (await apiClient.delete<UserDataCounts>(`${base(userId)}/data`, { params: { dry_run: true } })).data,
  });
}

export function useReassignJobs() {
  return useMutation({
    mutationFn: async ({ userId, newOwnerId }: { userId: string; newOwnerId: string }) =>
      (await apiClient.post<JobsReassigned>(`${base(userId)}/reassign-jobs`, { new_owner_id: newOwnerId })).data,
  });
}

/** Permanent. Without `deleteJobs` the API refuses (409) while the user still owns jobs. */
export function useDeleteUserData() {
  return useMutation({
    mutationFn: async ({ userId, deleteJobs }: { userId: string; deleteJobs: boolean }) =>
      (
        await apiClient.delete<UserDataCounts>(`${base(userId)}/data`, {
          params: deleteJobs ? { delete_jobs: true } : undefined,
        })
      ).data,
  });
}
