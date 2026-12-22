import { useRef, useState } from "react";
import { ApiError, cleanFile, download, type CleanResult } from "./api";
import { buildZip } from "./zip";

export const MAX_BATCH = 20;

export interface BatchItem {
  id: number;
  file: File;
  status: "pending" | "working" | "done" | "error";
  result?: CleanResult;
  error?: string;
  /** Rejected before upload (format or size); retrying cannot help. */
  rejected?: boolean;
}

const wait = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => {
      clearTimeout(timer);
      reject(new DOMException("Cancelado", "AbortError"));
    });
  });

/** Cleans several files one after another through the single-file endpoint. */
export function useBatch() {
  const [items, setItems] = useState<BatchItem[]>([]);
  const [running, setRunning] = useState(false);
  const [zipping, setZipping] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  const patch = (id: number, change: Partial<BatchItem>) =>
    setItems((current) => current.map((item) => (item.id === id ? { ...item, ...change } : item)));

  const load = (next: BatchItem[]) => {
    abortRef.current?.abort();
    setItems(next);
  };

  const remove = (id: number) => setItems((current) => current.filter((item) => item.id !== id));

  /** Forget results, e.g. when the user changes what to remove. */
  const invalidate = () =>
    setItems((current) =>
      current.map((item) =>
        item.rejected ? item : { id: item.id, file: item.file, status: "pending" as const },
      ),
    );

  const downloadAll = async (all: BatchItem[] = items) => {
    const done = all.flatMap((item) => (item.result ? [item.result] : []));
    if (done.length === 0) return;
    setZipping(true);
    try {
      const blob =
        done.length === 1
          ? done[0].blob
          : await buildZip(done.map((result) => ({ name: result.filename, blob: result.blob })));
      const name = done.length === 1 ? done[0].filename : "ghostfile-limpios.zip";
      download(blob, name);
    } finally {
      setZipping(false);
    }
  };

  const run = async (groups: readonly string[]) => {
    const controller = new AbortController();
    abortRef.current = controller;
    const { signal } = controller;
    setRunning(true);
    const finished = items.map((item) => ({ ...item }));

    try {
      for (const item of finished) {
        if (item.status === "done" || item.rejected) continue;
        patch(item.id, { status: "working", error: undefined });

        for (let attempt = 1; ; attempt += 1) {
          try {
            item.result = await cleanFile(item.file, "", () => {}, signal, groups);
            item.status = "done";
            patch(item.id, { status: "done", result: item.result });
            break;
          } catch (caught) {
            if (signal.aborted) throw caught;
            const error = caught instanceof ApiError ? caught : null;
            // A short burst limit or a busy server clears up by itself; an
            // hourly quota (long Retry-After) does not.
            const transient =
              error && [429, 503].includes(error.status) && (error.retryAfter ?? 0) <= 60;
            if (transient && attempt < 6) {
              await wait(3000, signal);
              continue;
            }
            const message = caught instanceof Error ? caught.message : "Algo salió mal.";
            item.status = "error";
            patch(item.id, { status: "error", error: message });
            // Over the hourly quota the rest would fail the same way.
            if (error?.status === 429) return;
            break;
          }
        }
      }
      await downloadAll(finished);
    } catch {
      // Cancelled: put the file in flight back in the queue.
      setItems((current) =>
        current.map((item) => (item.status === "working" ? { ...item, status: "pending" } : item)),
      );
    } finally {
      abortRef.current = null;
      setRunning(false);
    }
  };

  const cancel = () => abortRef.current?.abort();

  return { items, running, zipping, load, remove, invalidate, run, cancel, downloadAll };
}
