export interface Formats {
  images: string[];
  videos: string[];
  max_upload_mb: number;
  turnstile: boolean;
}

export interface CleanResult {
  blob: Blob;
  filename: string;
  fieldsRemoved: number | null;
  bytesOut: number | null;
  verified: "true" | "false" | "unknown";
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");

export async function fetchFormats(signal?: AbortSignal): Promise<Formats> {
  const response = await fetch(`${API_BASE}/api/v1/formats`, { signal });
  if (!response.ok) {
    throw new Error("No se pudo conectar con el servidor.");
  }
  return (await response.json()) as Formats;
}

function filenameFrom(header: string | null): string {
  if (!header) return "resultado-clean.zip";
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (encoded) return decodeURIComponent(encoded[1]);
  const plain = /filename="?([^";]+)"?/i.exec(header);
  return plain ? plain[1] : "resultado-clean.zip";
}

function numericHeader(value: string | null): number | null {
  if (value === null) return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

async function readError(blob: Blob, status: number): Promise<string> {
  try {
    const text = await blob.text();
    const parsed = JSON.parse(text) as { detail?: string };
    if (typeof parsed.detail === "string") return parsed.detail;
  } catch {
    // fall through to a generic message
  }
  if (status === 429) return "Demasiadas solicitudes. Espera un momento.";
  if (status === 413) return "El archivo es demasiado grande.";
  return `No se pudo procesar el archivo (error ${status}).`;
}

export function cleanFile(
  file: File,
  token: string,
  onProgress: (ratio: number) => void,
  signal: AbortSignal,
): Promise<CleanResult> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", `${API_BASE}/api/v1/clean`);
    request.responseType = "blob";

    request.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) {
        onProgress(event.loaded / event.total);
      }
    };

    request.onload = () => {
      const blob = request.response as Blob;
      if (request.status >= 200 && request.status < 300) {
        resolve({
          blob,
          filename: filenameFrom(request.getResponseHeader("Content-Disposition")),
          fieldsRemoved: numericHeader(request.getResponseHeader("X-Fields-Removed")),
          bytesOut: numericHeader(request.getResponseHeader("X-Bytes-Out")),
          verified: (request.getResponseHeader("X-Verified-Clean") ?? "unknown") as CleanResult["verified"],
        });
      } else {
        void readError(blob, request.status).then(reject);
      }
    };

    request.onerror = () => reject(new Error("Error de red. Revisa tu conexión."));
    request.onabort = () => reject(new DOMException("Cancelado", "AbortError"));

    signal.addEventListener("abort", () => request.abort(), { once: true });

    const body = new FormData();
    body.append("file", file);
    if (token) body.append("turnstile_token", token);
    request.send(body);
  });
}

export function download(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
