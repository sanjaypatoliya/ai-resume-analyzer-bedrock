/** Send a file straight to S3 with a presigned POST. The signed fields must come before the file. */
export async function uploadToS3(url: string, fields: Record<string, string>, file: File): Promise<void> {
  const form = new FormData();
  Object.entries(fields).forEach(([key, value]) => form.append(key, value));
  form.append("file", file);

  let response: Response;
  try {
    response = await fetch(url, { method: "POST", body: form });
  } catch {
    throw new Error("Network error during upload");
  }
  if (!response.ok) throw new Error(`Upload failed (${response.status})`);
}
