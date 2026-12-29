import { afterEach, describe, expect, it, vi } from "vitest";
import { uploadToS3 } from "../../api/s3Upload";

afterEach(() => vi.unstubAllGlobals());

const file = new File(["%PDF"], "cv.pdf", { type: "application/pdf" });

describe("uploadToS3", () => {
  it("posts the signed fields first, then the file", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 204 });
    vi.stubGlobal("fetch", fetchMock);

    await uploadToS3("https://bucket.example/upload", { key: "uploads/a/cv.pdf", policy: "p" }, file);

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("https://bucket.example/upload");
    expect(init.method).toBe("POST");
    const names = Array.from((init.body as FormData).keys());
    expect(names).toEqual(["key", "policy", "file"]);
    expect((init.body as FormData).get("key")).toBe("uploads/a/cv.pdf");
  });

  it("does not send our access token to S3", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 204 });
    vi.stubGlobal("fetch", fetchMock);
    await uploadToS3("https://bucket.example/upload", {}, file);
    expect(fetchMock.mock.calls[0][1].headers).toBeUndefined();
  });

  it("fails with the status when S3 refuses", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 403 }));
    await expect(uploadToS3("https://x", {}, file)).rejects.toThrow("Upload failed (403)");
  });

  it("fails clearly on a network error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    await expect(uploadToS3("https://x", {}, file)).rejects.toThrow("Network error during upload");
  });
});
