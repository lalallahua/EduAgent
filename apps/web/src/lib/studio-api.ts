export { readEvents } from "../../../../packages/shared-types/src/workflow-api";
import { requireOk } from "../../../../packages/shared-types/src/workflow-api";

type RequestOptions = Pick<RequestInit, "signal" | "keepalive">;

export function request(path: string, method = "GET", data?: unknown, options?: RequestOptions) {
  const form = data instanceof FormData;
  const body = form ? data : data ? JSON.stringify(data) : undefined;
  // Keepalive shares a 64 KiB budget across in-flight requests. Leave room for playback and activity.
  const keepalive = options?.keepalive && typeof body === "string" && new TextEncoder().encode(body).length <= 60 * 1024;
  return fetch("/api/eduagent" + path, {
    ...options,
    method,
    headers: data && !form ? { "Content-Type": "application/json" } : undefined,
    body, keepalive,
    cache: "no-store",
  });
}

export async function api<T>(path: string, method = "GET", data?: unknown, options?: RequestOptions): Promise<T> {
  const response = await requireOk(await request(path, method, data, options));
  return response.json();
}

export async function downloadFile(path: string, filename: string) {
  const response = await requireOk(await request(path));
  const data = await response.blob();
  const address = URL.createObjectURL(data);
  const link = document.createElement("a");
  link.href = address;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(address), 1000);
}
