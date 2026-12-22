import { download } from "../lib/api";
import { formatBytes } from "../lib/format";
import type { BatchItem } from "../lib/useBatch";

function statusText(item: BatchItem): string {
  if (item.status === "pending") return "En cola";
  if (item.status === "working") return "Limpiando…";
  if (item.status === "error") return item.error ?? "Error";
  const { fieldsRemoved, verified } = item.result!;
  const fields = fieldsRemoved === 1 ? "1 campo quitado" : `${fieldsRemoved ?? 0} campos quitados`;
  return verified === "false" ? `${fields} · con residuos` : fields;
}

export function BatchList({
  items,
  running,
  onRemove,
}: {
  items: BatchItem[];
  running: boolean;
  onRemove: (id: number) => void;
}) {
  const done = items.filter((item) => item.status === "done").length;

  return (
    <section className="report" aria-label="Archivos del lote">
      <header>
        <div className="panel-head">
          <h2>{items.length} archivos</h2>
        </div>
        <p className="panel-sub" aria-live="polite">
          {done === 0 ? "Se limpian uno a uno." : `${done} de ${items.length} limpios.`}
        </p>
      </header>

      <div className="report-scroll">
        <ul className="batch">
          {items.map((item) => (
            <li className={`batch-row is-${item.status}`} key={item.id}>
              <div className="file-meta">
                <span className="file-name" title={item.file.name}>
                  {item.file.name}
                </span>
                <span className="batch-status">
                  {formatBytes(item.file.size)} · {statusText(item)}
                </span>
              </div>
              {item.result ? (
                <button
                  className="button ghost small"
                  type="button"
                  onClick={() => download(item.result!.blob, item.result!.filename)}
                >
                  Descargar
                </button>
              ) : (
                !running && (
                  <button
                    className="button ghost small"
                    type="button"
                    onClick={() => onRemove(item.id)}
                    aria-label={`Quitar ${item.file.name}`}
                  >
                    Quitar
                  </button>
                )
              )}
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
