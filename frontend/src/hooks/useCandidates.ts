import { useQuery } from "@tanstack/react-query";
import apiClient from "../api/client";
import type { Candidate, Job } from "../types";

export const candidatesKey = (jobId: string) => ["candidates", jobId] as const;

export function useJob(jobId: string) {
  return useQuery({
    queryKey: ["job", jobId],
    queryFn: async () => (await apiClient.get<Job>(`/jobs/${encodeURIComponent(jobId)}`)).data,
    retry: false,
  });
}

export function useCandidates(jobId: string) {
  return useQuery({
    queryKey: candidatesKey(jobId),
    queryFn: async () =>
      (await apiClient.get<Candidate[]>(`/jobs/${encodeURIComponent(jobId)}/candidates`)).data,
  });
}
