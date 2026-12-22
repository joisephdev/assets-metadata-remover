import { useCallback, useEffect, useRef, useState } from "react";
import { BatchList } from "./components/BatchList";
import { Dropzone } from "./components/Dropzone";
import { FilePreview } from "./components/FilePreview";
import { MetadataReport } from "./components/MetadataReport";
import { TurnstileWidget } from "./components/Turnstile";
import {
  analyzeFile,
  cleanFile,
  download,
  fetchFormats,
  type Analysis,
  type CleanResult,
  type Formats,
  type MetadataGroup,
} from "./lib/api";
import { extensionOf, formatBytes } from "./lib/format";
import { PRESETS, removeListFor } from "./lib/presets";
import { MAX_BATCH, useBatch, type BatchItem } from "./lib/useBatch";

type Phase = "idle" | "uploading" | "processing" | "done" | "error";
type Task = "analyze" | "clean";

const FALLBACK_ACCEPT =
  ".jpg,.jpeg,.png,.tiff,.tif,.webp,.heic,.heif,.gif,.mp4,.mov,.mkv,.avi,.m4v,.webm,.wmv,.flv,.3gp";

const turnstileSiteKey = (import.meta.env.VITE_TURNSTILE_SITE_KEY ?? "").trim();

export default function App() {
  const [formats, setFormats] = useState<Formats | null>(null);
  const [formatsError, setFormatsError] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [token, setToken] = useState("");
  const [phase, setPhase] = useState<Phase>("idle");
  const [progress, setProgress] = useState(0);
  const [result, setResult] = useState<CleanResult | null>(null);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  // Groups the user wants removed; every group present starts selected.
  const [selected, setSelected] = useState<ReadonlySet<MetadataGroup>>(new Set());
  const [task, setTask] = useState<Task>("clean");
  const [error, setError] = useState<string | null>(null);
  const [turnstileKey, setTurnstileKey] = useState(0);

  const abortRef = useRef<AbortController | null>(null);
  const batch = useBatch();
  const [batchPreset, setBatchPreset] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    fetchFormats(controller.signal)
      .then(setFormats)
      .catch((caught) => {
        // React StrictMode aborts the first request in development; that is not a failure.
        if (!(caught instanceof DOMException && caught.name === "AbortError")) {
          setFormatsError(true);
        }
      });
    return () => controller.abort();
  }, []);

  const maxBytes = (formats?.max_upload_mb ?? 200) * 1024 * 1024;
  const accept = formats
    ? [...formats.images, ...formats.videos].join(",")
    : FALLBACK_ACCEPT;

  const rejection = useCallback(
    (next: File): string | null => {
      const allowed = formats ? new Set([...formats.images, ...formats.videos]) : null;
      const extension = extensionOf(next.name);
      if (allowed && !allowed.has(extension)) {
        return `Formato no admitido (${extension || "sin extensión"}).`;
      }
      if (next.size > maxBytes) {
        return `El archivo supera el límite de ${formats?.max_upload_mb ?? 200} MB.`;
      }
      return null;
    },
    [formats, maxBytes],
  );

  const selectFiles = (chosen: File[]) => {
    setError(null);
    setResult(null);
    setAnalysis(null);
    setPhase("idle");
    setProgress(0);

    if (chosen.length === 1) {
      const problem = rejection(chosen[0]);
      batch.load([]);
      setFile(problem ? null : chosen[0]);
      setError(problem);
      return;
    }

    setFile(null);
    if (chosen.length > MAX_BATCH) {
      setError(`Se admiten ${MAX_BATCH} archivos por lote. Tomamos los primeros ${MAX_BATCH}.`);
    }
    batch.load(
      chosen.slice(0, MAX_BATCH).map((next, id): BatchItem => {
        const problem = rejection(next);
        return problem
          ? { id, file: next, status: "error", error: problem, rejected: true }
          : { id, file: next, status: "pending" };
      }),
    );
  };

  const toggleGroup = (group: MetadataGroup) =>
    setSelected((current) => {
      const next = new Set(current);
      if (!next.delete(group)) next.add(group);
      return next;
    });

  const selectGroups = (groups: MetadataGroup[]) => setSelected(new Set(groups));

  const reset = () => {
    batch.load([]);
    setFile(null);
    setResult(null);
    setAnalysis(null);
    setError(null);
    setToken("");
    setProgress(0);
    setPhase("idle");
    setTurnstileKey((key) => key + 1);
  };

  const cancel = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setPhase("idle");
    setProgress(0);
  };

  const run = async (next: Task) => {
    if (!file) return;
    if (formats?.turnstile && turnstileSiteKey && !token) {
      setError("Completa la verificación anti-bots para continuar.");
      return;
    }

    const controller = new AbortController();
    abortRef.current = controller;
    setTask(next);
    setError(null);
    setResult(null);
    if (next === "analyze") setAnalysis(null);
    setPhase("uploading");
    setProgress(0);

    const onProgress = (ratio: number) => {
      if (ratio < 1) {
        setPhase("uploading");
        setProgress(ratio);
      } else {
        setPhase("processing");
        setProgress(1);
      }
    };

    try {
      if (next === "analyze") {
        const found = await analyzeFile(file, token, onProgress, controller.signal);
        setAnalysis(found);
        setSelected(new Set(found.fields.map((field) => field.group)));
        setPhase("idle");
      } else {
        // Everything selected (or nothing analysed) means a full strip, which also
        // catches tags the analysis does not list.
        const present = new Set(analysis?.fields.map((field) => field.group));
        const partial = analysis !== null && [...present].some((group) => !selected.has(group));
        const remove = partial ? [...selected] : [];
        const cleaned = await cleanFile(file, token, onProgress, controller.signal, remove);
        setResult(cleaned);
        setPhase("done");
        download(cleaned.blob, cleaned.filename);
      }
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === "AbortError") {
        setPhase("idle");
        setProgress(0);
        return;
      }
      setError(caught instanceof Error ? caught.message : "Algo salió mal.");
      setPhase("error");
    } finally {
      abortRef.current = null;
      // Each Turnstile token is single use, so the next request needs a new one.
      setToken("");
      setTurnstileKey((key) => key + 1);
    }
  };

  const analysedGroups = new Set(analysis?.fields.map((field) => field.group));
  const nothingSelected = analysedGroups.size > 0 && selected.size === 0;
  const partialSelection = [...analysedGroups].some((group) => !selected.has(group));
  const busy = phase === "uploading" || phase === "processing";
  const percent = Math.round(progress * 100);

  const inBatch = batch.items.length > 0;
  const hasResults = inBatch || analysis !== null || (phase === "done" && result !== null);
  const queued = batch.items.filter((item) => !item.rejected && item.status !== "done").length;
  const cleanedCount = batch.items.filter((item) => item.status === "done").length;
  const batchBytes = batch.items.reduce((total, item) => total + item.file.size, 0);
  // Bot verification tokens are single use, so batches need it to be off.
  const allowBatch = !(formats?.turnstile && turnstileSiteKey);
  const finished = phase === "done" && result !== null;

  return (
    <div className="app">
      <header className="topbar">
        <img className="logo" src="/logo.png" width="32" height="32" alt="" decoding="async" />
        <span className="brand">Ghostfile</span>
        <span className="badge">Privacidad primero</span>
      </header>

      <main className={`workspace${hasResults ? " has-results" : ""}`}>
        <section className="panel panel-input" aria-label="Archivo">
          <div className="intro" aria-hidden={hasResults}>
            <div className="intro-inner">
              <h1>Descubre y quita la metadata de tus archivos</h1>
              <p className="subtitle">
                GPS, autor, fecha, cámara y más. Sube una imagen o un video, revisa qué
                metadata contiene y límpiala cuando quieras.
              </p>
            </div>
          </div>

          {!finished && (
            <Dropzone
              accept={accept}
              disabled={busy || batch.running}
              compact={file !== null || inBatch}
              multiple={allowBatch}
              onSelect={selectFiles}
            />
          )}

          {file && (
            <div className="file-row">
              <div className="file-meta">
                <span className="file-name" title={file.name}>
                  {file.name}
                </span>
                <span className="file-size">{formatBytes(file.size)}</span>
              </div>
              {!busy && !finished && (
                <button
                  className="button tiny ghost"
                  type="button"
                  onClick={() => {
                    setFile(null);
                    setAnalysis(null);
                    setError(null);
                  }}
                  aria-label="Quitar archivo seleccionado"
                >
                  Quitar
                </button>
              )}
            </div>
          )}

          {file && <FilePreview file={file} />}

          {inBatch && (
            <>
              <div className="file-row">
                <div className="file-meta">
                  <span className="file-name">{batch.items.length} archivos</span>
                  <span className="file-size">{formatBytes(batchBytes)}</span>
                </div>
                {!batch.running && (
                  <button className="button tiny ghost" type="button" onClick={reset}>
                    Quitar
                  </button>
                )}
              </div>
              <div className="presets" role="group" aria-label="Qué quitar de todos">
                {PRESETS.map((preset, index) => (
                  <button
                    key={preset.name}
                    className="preset"
                    type="button"
                    title={preset.hint}
                    aria-pressed={batchPreset === index}
                    disabled={batch.running}
                    onClick={() => {
                      if (index === batchPreset) return;
                      setBatchPreset(index);
                      batch.invalidate();
                    }}
                  >
                    {preset.name}
                  </button>
                ))}
              </div>
              <p className="formats">{PRESETS[batchPreset].hint}</p>
            </>
          )}

          {!file && !inBatch && formats && (
            <p className="formats">
              <strong>{formats.images.length + formats.videos.length} formatos</strong> · hasta{" "}
              <strong>{formats.max_upload_mb} MB</strong>
            </p>
          )}
          {formatsError && (
            <p className="notice warning">
              No se pudo cargar la configuración del servidor. Algunos límites pueden no
              mostrarse.
            </p>
          )}

          {formats?.turnstile && turnstileSiteKey && !busy && !finished && (
            <TurnstileWidget key={turnstileKey} siteKey={turnstileSiteKey} onToken={setToken} />
          )}

          {busy && (
            <div className="progress-block" aria-live="polite">
              <div className="progress-label">
                <span>
                  {phase === "uploading"
                    ? "Subiendo archivo"
                    : task === "analyze"
                      ? "Leyendo metadata"
                      : "Quitando metadata"}
                </span>
                <span>{phase === "uploading" ? `${percent}%` : "…"}</span>
              </div>
              <div
                className="progress-track"
                role="progressbar"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={phase === "uploading" ? percent : undefined}
              >
                <div
                  className={`progress-fill${phase === "processing" ? " indeterminate" : ""}`}
                  style={phase === "uploading" ? { width: `${percent}%` } : undefined}
                />
              </div>
            </div>
          )}

          {error && (
            <p className="notice error" role="alert">
              {error}
            </p>
          )}

          <div className="actions">
            {inBatch ? (
              <>
                {queued > 0 && (
                  <button
                    className="button primary"
                    type="button"
                    disabled={batch.running}
                    onClick={() => void batch.run(removeListFor(PRESETS[batchPreset]))}
                  >
                    {batch.running
                      ? "Limpiando…"
                      : `Limpiar ${queued} ${queued === 1 ? "archivo" : "archivos"}`}
                  </button>
                )}
                {!batch.running && cleanedCount > 0 && (
                  <button
                    className={`button ${queued > 0 ? "secondary" : "primary"}`}
                    type="button"
                    disabled={batch.zipping}
                    onClick={() => void batch.downloadAll()}
                  >
                    {batch.zipping
                      ? "Preparando…"
                      : cleanedCount === 1
                        ? "Descargar archivo"
                        : "Descargar ZIP"}
                  </button>
                )}
                {batch.running && (
                  <button className="button ghost" type="button" onClick={batch.cancel}>
                    Cancelar
                  </button>
                )}
              </>
            ) : finished && result ? (
              <>
                <button
                  className="button primary"
                  type="button"
                  onClick={() => download(result.blob, result.filename)}
                >
                  Descargar archivo
                </button>
                <button className="button ghost" type="button" onClick={reset}>
                  Procesar otro archivo
                </button>
              </>
            ) : (
              <>
                <button
                  className="button secondary"
                  type="button"
                  onClick={() => void run("analyze")}
                  disabled={!file || busy}
                >
                  {busy && task === "analyze" ? "Analizando…" : "Analizar metadata"}
                </button>
                <button
                  className="button primary"
                  type="button"
                  onClick={() => void run("clean")}
                  disabled={!file || busy || nothingSelected}
                >
                  {busy && task === "clean"
                    ? "Limpiando…"
                    : analysis && partialSelection
                      ? "Limpiar lo seleccionado"
                      : "Limpiar metadata"}
                </button>
                {busy && (
                  <button className="button ghost" type="button" onClick={cancel}>
                    Cancelar
                  </button>
                )}
              </>
            )}
          </div>

          <p className="privacy">
            Tu archivo se procesa en el servidor y se borra al terminar: no guardamos su
            contenido ni su metadata. Para medir el uso y evitar abusos registramos tu IP,
            el nombre y el tamaño del archivo durante 90 días.
          </p>
        </section>

        <section className="panel panel-results" aria-label="Resultados" aria-hidden={!hasResults}>
          {inBatch ? (
            <BatchList items={batch.items} running={batch.running} onRemove={batch.remove} />
          ) : finished && result ? (
            <div className="result" aria-live="polite">
              <div className="result-icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="30" height="30" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="m4 12.5 5 5L20 6.5" />
                </svg>
              </div>
              <h2>Archivo limpio</h2>
              <p className="result-file">{result.filename}</p>

              <dl className="stats">
                <div>
                  <dt>Campos eliminados</dt>
                  <dd>{result.fieldsRemoved ?? "—"}</dd>
                </div>
                <div>
                  <dt>Tamaño final</dt>
                  <dd>{result.bytesOut ? formatBytes(result.bytesOut) : "—"}</dd>
                </div>
                <div>
                  <dt>Verificación</dt>
                  <dd>
                    {result.verified === "true"
                      ? "Sin residuos"
                      : result.verified === "false"
                        ? "Con residuos"
                        : "No disponible"}
                  </dd>
                </div>
              </dl>

              {result.verified === "false" && (
                <p className="notice warning">
                  Se detectaron restos de metadata. Prueba con otro formato o revisa el
                  archivo con <code>exiftool</code>.
                </p>
              )}
            </div>
          ) : (
            analysis && (
              <MetadataReport
                analysis={analysis}
                selected={selected}
                onToggle={toggleGroup}
                onSelect={selectGroups}
                disabled={busy}
              />
            )
          )}
        </section>
      </main>
    </div>
  );
}
