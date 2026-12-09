import type { Analysis } from "../lib/api";

interface MetadataReportProps {
  analysis: Analysis;
}

export function MetadataReport({ analysis }: MetadataReportProps) {
  const { count, fields, location } = analysis;

  return (
    <section className="report" aria-live="polite" aria-label="Metadata encontrada">
      <h2 className="report-title">
        {count === 0
          ? "No se encontró metadata"
          : `${count} ${count === 1 ? "campo de metadata" : "campos de metadata"}`}
      </h2>

      {count === 0 && (
        <p className="report-empty">
          Este archivo ya está limpio. Aun así puedes limpiarlo para normalizarlo.
        </p>
      )}

      {location && (
        <p className="notice warning">
          Incluye ubicación GPS: <strong>{location.latitude}, {location.longitude}</strong>.
          Cualquiera con este archivo puede saber dónde se tomó.
        </p>
      )}

      {count > 0 && (
        <dl className="report-list">
          {fields.map((field, index) => (
            <div className="report-row" key={`${field.key}-${index}`}>
              <dt>{field.key}</dt>
              <dd>{String(field.value)}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
