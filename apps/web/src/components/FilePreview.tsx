import { useEffect, useState } from "react";
import { extensionOf } from "../lib/format";

const VIDEO_EXTENSIONS = new Set([".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".wmv", ".flv", ".3gp"]);

/** Local preview of the chosen file. Nothing is uploaded to render it. */
export function FilePreview({ file }: { file: File }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const next = URL.createObjectURL(file);
    setUrl(next);
    setFailed(false);
    return () => URL.revokeObjectURL(next);
  }, [file]);

  if (!url) return null;

  // Browsers cannot decode every accepted format (HEIC, TIFF, AVI...).
  if (failed) {
    return <p className="preview-empty">Sin vista previa para este formato. Se puede limpiar igual.</p>;
  }

  return (
    <figure className="preview">
      {VIDEO_EXTENSIONS.has(extensionOf(file.name)) ? (
        <video src={url} controls muted playsInline preload="metadata" onError={() => setFailed(true)} />
      ) : (
        <img src={url} alt={`Vista previa de ${file.name}`} onError={() => setFailed(true)} />
      )}
    </figure>
  );
}
