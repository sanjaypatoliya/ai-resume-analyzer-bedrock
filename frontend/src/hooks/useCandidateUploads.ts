import { useCallback, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import apiClient from "../api/client";
import { apiErrorMessage } from "../api/errors";
import { uploadToS3 } from "../api/s3Upload";
import { createLimiter } from "../lib/limiter";
import type { Candidate, JobUploadItem } from "../types";
import { candidatesKey } from "./useCandidates";

export const MAX_FILES_PER_BATCH = 10;
export const MAX_IN_FLIGHT = 3;

export type UploadStatus = "queued" | "uploading" | "analysing" | "failed";

export interface UploadItem {
  id: string;
  file: File;
  status: UploadStatus;
  error: string | null;
}

function isPdf(file: File): boolean {
  return file.name.toLowerCase().endsWith(".pdf");
}

/**
 * Uploads resumes for one job and analyses them, at most MAX_IN_FLIGHT at a time.
 * A finished file leaves the queue (it shows up in the ranked list); a failed one stays for retry.
 */
export function useCandidateUploads(jobId: string) {
  const queryClient = useQueryClient();
  const [items, setItems] = useState<UploadItem[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const limiter = useRef(createLimiter(MAX_IN_FLIGHT));
  const counter = useRef(0);
  const state = useRef(new Map<string, { file: File; s3Key?: string }>());

  const patch = useCallback((id: string, change: Partial<UploadItem>) => {
    setItems((current) => current.map((item) => (item.id === id ? { ...item, ...change } : item)));
  }, []);

  const finish = useCallback(
    (id: string) => {
      state.current.delete(id);
      setItems((current) => current.filter((item) => item.id !== id));
    },
    [],
  );

  /** One file: upload it unless already uploaded, then analyse it. */
  const process = useCallback(
    (id: string, presigned: JobUploadItem | null) =>
      limiter.current(async () => {
        const entry = state.current.get(id);
        if (!entry) return;
        try {
          if (!entry.s3Key) {
            patch(id, { status: "uploading", error: null });
            let target = presigned;
            if (!target) {
              const { data } = await apiClient.post<{ uploads: JobUploadItem[] }>(
                `/jobs/${encodeURIComponent(jobId)}/upload`,
                { file_names: [entry.file.name] },
              );
              target = data.uploads[0];
            }
            await uploadToS3(target.upload_url, target.upload_fields, entry.file);
            entry.s3Key = target.s3_key;
          }
          patch(id, { status: "analysing", error: null });
          await apiClient.post<Candidate>(`/jobs/${encodeURIComponent(jobId)}/candidates`, {
            s3_key: entry.s3Key,
          });
          finish(id);
          await queryClient.invalidateQueries({ queryKey: candidatesKey(jobId) });
        } catch (error) {
          patch(id, { status: "failed", error: apiErrorMessage(error, "Could not process this file.") });
        }
      }),
    [finish, jobId, patch, queryClient],
  );

  const addFiles = useCallback(
    async (picked: File[]) => {
      const pdfs = picked.filter(isPdf);
      const messages: string[] = [];
      if (pdfs.length < picked.length) messages.push("Only PDF files are accepted; others were skipped.");
      const files = pdfs.slice(0, MAX_FILES_PER_BATCH);
      if (pdfs.length > files.length) {
        messages.push(`Up to ${MAX_FILES_PER_BATCH} files at a time; the rest were skipped.`);
      }
      setNotice(messages.length ? messages.join(" ") : null);
      if (files.length === 0) return;

      const added: UploadItem[] = files.map((file) => {
        counter.current += 1;
        const id = `upload-${counter.current}`;
        state.current.set(id, { file });
        return { id, file, status: "queued", error: null };
      });
      setItems((current) => [...current, ...added]);

      // One call for the whole batch; each file then goes through the limiter
      let uploads: JobUploadItem[];
      try {
        const { data } = await apiClient.post<{ uploads: JobUploadItem[] }>(
          `/jobs/${encodeURIComponent(jobId)}/upload`,
          { file_names: files.map((file) => file.name) },
        );
        uploads = data.uploads;
      } catch (error) {
        const message = apiErrorMessage(error, "Could not start the upload.");
        added.forEach((item) => patch(item.id, { status: "failed", error: message }));
        return;
      }
      await Promise.all(added.map((item, index) => process(item.id, uploads[index] ?? null)));
    },
    [jobId, patch, process],
  );

  const retry = useCallback(
    (id: string) => {
      patch(id, { status: "queued", error: null });
      return process(id, null);
    },
    [patch, process],
  );

  const dismiss = useCallback(
    (id: string) => finish(id),
    [finish],
  );

  return { items, notice, addFiles, retry, dismiss };
}
