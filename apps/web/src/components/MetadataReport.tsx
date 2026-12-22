import { useState } from "react";
import type { Analysis, MetadataGroup } from "../lib/api";

export const GROUP_LABELS: Record<MetadataGroup, string> = {
  location: "Ubicación",
  device: "Dispositivo y cámara",
  dates: "Fechas",
  author: "Autor y derechos",
  software: "Software",
  description: "Títulos y comentarios",
  thumbnail: "Miniaturas",
  other: "Otros",
};

interface MetadataReportProps {
  analysis: Analysis;
  selected: ReadonlySet<MetadataGroup>;
  onToggle: (group: MetadataGroup) => void;
  onSetAll: (checked: boolean) => void;
  disabled?: boolean;
}

interface GroupRowProps {
  group: MetadataGroup;
  fields: Analysis["fields"];
  checked: boolean;
  disabled?: boolean;
  defaultOpen: boolean;
  onToggle: (group: MetadataGroup) => void;
}

function GroupRow({ group, fields, checked, disabled, defaultOpen, onToggle }: GroupRowProps) {
  const [open, setOpen] = useState(defaultOpen);
  const panelId = `group-${group}`;

  return (
    <li className={`group${checked ? " is-selected" : ""}`}>
      <div className="group-head">
        <label className="group-toggle">
          <input
            type="checkbox"
            checked={checked}
            disabled={disabled}
            onChange={() => onToggle(group)}
          />
          <span className="group-name">{GROUP_LABELS[group]}</span>
        </label>
        <button
          type="button"
          className="group-expander"
          aria-expanded={open}
          aria-controls={panelId}
          onClick={() => setOpen((value) => !value)}
        >
          <span className="group-count">{fields.length}</span>
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="m6 9 6 6 6-6" />
          </svg>
          <span className="visually-hidden">
            {open ? "Ocultar campos de" : "Ver campos de"} {GROUP_LABELS[group]}
          </span>
        </button>
      </div>
      {open && (
        <dl className="group-fields" id={panelId}>
          {fields.map((field, index) => (
            <div className="field" key={`${field.key}-${index}`}>
              <dt>{field.key}</dt>
              <dd>{String(field.value)}</dd>
            </div>
          ))}
        </dl>
      )}
    </li>
  );
}

function LocationCard({ latitude, longitude }: { latitude: number; longitude: number }) {
  const [copied, setCopied] = useState(false);
  const point = `${latitude},${longitude}`;
  // Plain links: nothing is sent to a map provider until the user clicks one.
  const google = `https://www.google.com/maps/search/?api=1&query=${point}`;
  const apple = `https://maps.apple.com/?ll=${point}&q=${point}`;

  const copy = () => {
    void navigator.clipboard?.writeText(`${latitude}, ${longitude}`).then(() => setCopied(true));
  };

  return (
    <div className="location">
      <p className="location-title">Este archivo revela dónde se tomó</p>
      <p className="location-point">
        {latitude.toFixed(5)}, {longitude.toFixed(5)}
      </p>
      <div className="location-actions">
        <a className="button ghost small" href={google} target="_blank" rel="noopener noreferrer">
          Google Maps
        </a>
        <a className="button ghost small" href={apple} target="_blank" rel="noopener noreferrer">
          Apple Maps
        </a>
        <button className="button ghost small" type="button" onClick={copy}>
          {copied ? "Copiado" : "Copiar"}
        </button>
      </div>
    </div>
  );
}

export function MetadataReport({ analysis, selected, onToggle, onSetAll, disabled }: MetadataReportProps) {
  const { count, fields, location, groups } = analysis;
  const present = groups.filter((group) => fields.some((field) => field.group === group));
  const chosen = fields.filter((field) => selected.has(field.group)).length;
  // A long report starts folded, except the part that matters most.
  const openByDefault = (group: MetadataGroup) => count <= 12 || group === "location";

  return (
    <section className="report" aria-label="Metadata encontrada">
      <header className="panel-head">
        <div>
          <h2>
            {count === 0
              ? "No se encontró metadata"
              : `${count} ${count === 1 ? "campo de metadata" : "campos de metadata"}`}
          </h2>
          <p className="panel-sub">
            {count === 0
              ? "Este archivo ya está limpio."
              : "Marca lo que quieres quitar. Lo demás se conserva."}
          </p>
        </div>
        {count > 0 && (
          <div className="toolbar">
            <button className="link-button" type="button" disabled={disabled} onClick={() => onSetAll(true)}>
              Marcar todo
            </button>
            <button className="link-button" type="button" disabled={disabled} onClick={() => onSetAll(false)}>
              Ninguno
            </button>
          </div>
        )}
      </header>

      {location && (
        <LocationCard
          key={`${location.latitude},${location.longitude}`}
          latitude={location.latitude}
          longitude={location.longitude}
        />
      )}

      <ul className="groups">
        {present.map((group) => (
          <GroupRow
            key={group}
            group={group}
            fields={fields.filter((field) => field.group === group)}
            checked={selected.has(group)}
            disabled={disabled}
            defaultOpen={openByDefault(group)}
            onToggle={onToggle}
          />
        ))}
      </ul>

      {count > 0 && (
        <footer className="report-foot" aria-live="polite">
          Se quitarán <strong>{chosen}</strong> de {count} campos
        </footer>
      )}
    </section>
  );
}
