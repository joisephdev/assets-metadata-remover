import { useState } from "react";
import { ExposureSummary } from "./ExposureSummary";
import type { Analysis, MetadataGroup } from "../lib/api";
import { PRESETS, type Preset } from "../lib/presets";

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
  onSelect: (groups: MetadataGroup[]) => void;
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

export function MetadataReport({ analysis, selected, onToggle, onSelect, disabled }: MetadataReportProps) {
  const { count, fields, groups } = analysis;
  const present = groups.filter((group) => fields.some((field) => field.group === group));
  const chosen = fields.filter((field) => selected.has(field.group)).length;
  const groupsFor = (preset: Preset) => present.filter((group) => !preset.keeps.includes(group));
  const isActive = (target: MetadataGroup[]) =>
    target.length === selected.size && target.every((group) => selected.has(group));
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
      </header>

      {count > 0 && (
        <div className="presets" role="group" aria-label="Atajos de selección">
          {PRESETS.map((preset) => {
            const target = groupsFor(preset);
            // Nothing of what it would keep is in this file, so it would equal "select all".
            const pointless =
              preset.keeps.length > 0 && !preset.keeps.some((group) => present.includes(group));
            return (
              <button
                key={preset.name}
                className="preset"
                type="button"
                title={pointless ? "Este archivo no tiene datos de autoría" : preset.hint}
                aria-pressed={!pointless && isActive(target)}
                disabled={disabled || pointless}
                onClick={() => onSelect(target)}
              >
                {preset.name}
              </button>
            );
          })}
          <button className="link-button" type="button" disabled={disabled} onClick={() => onSelect([])}>
            Desmarcar todo
          </button>
        </div>
      )}

      <div className="report-scroll">
        <ExposureSummary analysis={analysis} selected={selected} />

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
      </div>

      {count > 0 && (
        <footer className="report-foot" aria-live="polite">
          Se quitarán <strong>{chosen}</strong> de {count} campos
        </footer>
      )}
    </section>
  );
}
