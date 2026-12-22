import type { MetadataGroup } from "./api";

export const ALL_GROUPS: MetadataGroup[] = [
  "location",
  "device",
  "dates",
  "author",
  "software",
  "description",
  "thumbnail",
  "other",
];

export interface Preset {
  name: string;
  hint: string;
  keeps: MetadataGroup[];
}

export const PRESETS: Preset[] = [
  { name: "Seleccionar todo", hint: "Se elimina toda la metadata", keeps: [] },
  {
    name: "Conservar autoría",
    hint: "Se conservan autor, derechos, títulos y comentarios",
    keeps: ["author", "description"],
  },
];

/** The `remove` list the API expects; empty means a full strip. */
export function removeListFor(preset: Preset): MetadataGroup[] {
  return preset.keeps.length === 0 ? [] : ALL_GROUPS.filter((group) => !preset.keeps.includes(group));
}
