/**
 * Minimal ZIP writer (store only). Photos and videos are already compressed, so
 * deflating them would cost time for no gain. File contents are referenced as
 * Blobs, never copied into memory. Limited to the classic 4 GB format.
 */

const CRC_TABLE = new Uint32Array(256).map((_, index) => {
  let value = index;
  for (let bit = 0; bit < 8; bit += 1) value = value & 1 ? 0xedb88320 ^ (value >>> 1) : value >>> 1;
  return value >>> 0;
});

async function crc32(blob: Blob): Promise<number> {
  let crc = 0xffffffff;
  const reader = blob.stream().getReader();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    for (let i = 0; i < value.length; i += 1) crc = CRC_TABLE[(crc ^ value[i]) & 0xff] ^ (crc >>> 8);
  }
  return (crc ^ 0xffffffff) >>> 0;
}

/** Little-endian record from [size, value] pairs. */
function record(fields: [2 | 4, number][]): Uint8Array<ArrayBuffer> {
  const bytes = new Uint8Array(fields.reduce((total, [size]) => total + size, 0));
  const view = new DataView(bytes.buffer);
  let offset = 0;
  for (const [size, value] of fields) {
    if (size === 2) view.setUint16(offset, value, true);
    else view.setUint32(offset, value, true);
    offset += size;
  }
  return bytes;
}

/** Keeps every entry: a repeated name becomes "name (2).ext". */
export function uniqueNames(names: string[]): string[] {
  const used = new Set<string>();
  return names.map((name) => {
    const dot = name.lastIndexOf(".");
    const stem = dot > 0 ? name.slice(0, dot) : name;
    const extension = dot > 0 ? name.slice(dot) : "";
    let candidate = name;
    for (let n = 2; used.has(candidate.toLowerCase()); n += 1) candidate = `${stem} (${n})${extension}`;
    used.add(candidate.toLowerCase());
    return candidate;
  });
}

export async function buildZip(entries: { name: string; blob: Blob }[]): Promise<Blob> {
  const names = uniqueNames(entries.map((entry) => entry.name));
  const now = new Date();
  const time = (now.getHours() << 11) | (now.getMinutes() << 5) | (now.getSeconds() >> 1);
  const date = ((now.getFullYear() - 1980) << 9) | ((now.getMonth() + 1) << 5) | now.getDate();
  const UTF8 = 0x0800;

  const body: BlobPart[] = [];
  const directory: BlobPart[] = [];
  let offset = 0;
  let directorySize = 0;

  for (const [index, { blob }] of entries.entries()) {
    const name = new TextEncoder().encode(names[index]);
    const crc = await crc32(blob);
    const local = record([
      [4, 0x04034b50], [2, 20], [2, UTF8], [2, 0], [2, time], [2, date],
      [4, crc], [4, blob.size], [4, blob.size], [2, name.length], [2, 0],
    ]);
    const central = record([
      [4, 0x02014b50], [2, 20], [2, 20], [2, UTF8], [2, 0], [2, time], [2, date],
      [4, crc], [4, blob.size], [4, blob.size], [2, name.length], [2, 0], [2, 0],
      [2, 0], [2, 0], [4, 0], [4, offset],
    ]);
    body.push(local, name, blob);
    directory.push(central, name);
    offset += local.length + name.length + blob.size;
    directorySize += central.length + name.length;
  }

  const end = record([
    [4, 0x06054b50], [2, 0], [2, 0], [2, entries.length], [2, entries.length],
    [4, directorySize], [4, offset], [2, 0],
  ]);
  return new Blob([...body, ...directory, end], { type: "application/zip" });
}
