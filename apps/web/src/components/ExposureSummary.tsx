import { useState, type ReactNode } from "react";
import type { Analysis, MetadataField, MetadataGroup } from "../lib/api";

/** Field name without the "(stream N)" suffix videos carry. */
const nameOf = (field: MetadataField) => field.key.replace(/\s*\(stream \d+\)$/, "").toLowerCase();

function pick(fields: MetadataField[], names: string[]): string | null {
  for (const name of names) {
    const found = fields.find((field) => nameOf(field) === name && String(field.value).trim() !== "");
    if (found) return String(found.value).trim();
  }
  return null;
}

/** "2020:01:01 10:00:00" or ISO 8601 -> "1 ene 2020, 10:00". Other values pass through. */
function formatDate(raw: string): string {
  // Containers can report the same tag twice, joined with ";".
  const value = raw.split(";")[0];
  const match = /^(\d{4})[:-](\d{2})[:-](\d{2})(?:[ T](\d{2}):(\d{2}))?/.exec(value);
  if (!match) return value;
  const [, year, month, day, hour, minute] = match;
  // A trailing Z means UTC (video containers): show it in the viewer's time zone.
  if (value.endsWith("Z")) {
    const instant = new Date(value);
    if (!Number.isNaN(instant.getTime())) {
      return instant.toLocaleString("es", { dateStyle: "medium", timeStyle: "short" });
    }
  }
  const date = new Date(Number(year), Number(month) - 1, Number(day));
  if (Number.isNaN(date.getTime())) return value;
  const text = date.toLocaleDateString("es", { day: "numeric", month: "short", year: "numeric" });
  return hour ? `${text}, ${hour}:${minute}` : text;
}

function LocationActions({ latitude, longitude }: { latitude: number; longitude: number }) {
  const [copied, setCopied] = useState(false);
  const point = `${latitude},${longitude}`;
  // Plain links: nothing is sent to a map provider until the user clicks one.
  const google = `https://www.google.com/maps/search/?api=1&query=${point}`;
  const apple = `https://maps.apple.com/?ll=${point}&q=${point}`;

  return (
    <span className="location-actions">
      <a className="button ghost small" href={google} target="_blank" rel="noopener noreferrer">
        Google Maps
      </a>
      <a className="button ghost small" href={apple} target="_blank" rel="noopener noreferrer">
        Apple Maps
      </a>
      <button
        className="button ghost small"
        type="button"
        onClick={() => {
          void navigator.clipboard?.writeText(`${latitude}, ${longitude}`).then(() => setCopied(true));
        }}
      >
        {copied ? "Copiado" : "Copiar"}
      </button>
    </span>
  );
}

interface Row {
  group: MetadataGroup;
  label: string;
  value: string;
  extra?: ReactNode;
}

function exposureRows({ fields, location }: Analysis): Row[] {
  const of = (group: MetadataGroup) => fields.filter((field) => field.group === group);
  const rows: Row[] = [];

  const places = of("location");
  if (location) {
    rows.push({
      group: "location",
      label: "Dónde",
      value: `${location.latitude.toFixed(5)}, ${location.longitude.toFixed(5)}`,
      extra: <LocationActions key={`${location.latitude},${location.longitude}`} {...location} />,
    });
  } else if (places.length > 0) {
    rows.push({
      group: "location",
      label: "Dónde",
      value: pick(places, ["city", "sub-location", "state", "country"]) ?? "Datos de ubicación",
    });
  }

  const dates = of("dates");
  if (dates.length > 0) {
    const taken = pick(dates, ["datetimeoriginal", "createdate", "com.apple.quicktime.creationdate", "creation_time"]) ?? String(dates[0].value);
    rows.push({ group: "dates", label: "Cuándo", value: formatDate(taken) });
  }

  const device = of("device");
  if (device.length > 0) {
    const make = pick(device, ["make", "com.apple.quicktime.make", "manufacturer"]);
    const model = pick(device, ["model", "com.apple.quicktime.model"]);
    const camera =
      [make, model && make && model.startsWith(make) ? model.slice(make.length).trim() : model]
        .filter(Boolean)
        .join(" ") || pick(device, ["lensmodel"]);
    rows.push({ group: "device", label: "Con qué", value: camera || "Ajustes de la cámara" });
  }

  const author = of("author");
  if (author.length > 0) {
    const who = pick(author, ["artist", "creator", "author", "ownername", "by-line", "copyright"]);
    rows.push({ group: "author", label: "Quién", value: who ?? String(author[0].value) });
  }

  return rows;
}

export function ExposureSummary({
  analysis,
  selected,
}: {
  analysis: Analysis;
  selected: ReadonlySet<MetadataGroup>;
}) {
  const rows = exposureRows(analysis);
  if (rows.length === 0) return null;

  return (
    <div className="exposure">
      <h3>Lo que revela este archivo</h3>
      <dl>
        {rows.map((row) => (
          <div className="exposure-row" key={row.group}>
            <dt>{row.label}</dt>
            <dd>
              <span className="exposure-value">{row.value}</span>
              {row.extra}
            </dd>
            <dd className={`fate${selected.has(row.group) ? " is-removed" : ""}`}>
              {selected.has(row.group) ? "Se quita" : "Se conserva"}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
