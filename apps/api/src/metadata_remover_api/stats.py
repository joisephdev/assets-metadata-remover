"""Usage report over the tracker database.

    python -m metadata_remover_api.stats [--days 30] [--csv events.csv] [--db PATH]
"""

import argparse
import csv
import os
import sqlite3
import sys
from datetime import UTC, datetime, timedelta

TOP = 10


def _percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * fraction))]


def _since(days):
    if not days:
        return "0000"
    return (datetime.now(UTC) - timedelta(days=days)).isoformat()


def summary(conn, days=None):
    """Aggregate the tracker events of the last ``days`` days (all when None)."""
    since = _since(days)
    one = lambda sql, *args: conn.execute(sql, (since, *args)).fetchone()  # noqa: E731
    many = lambda sql, *args: conn.execute(sql, (since, *args)).fetchall()  # noqa: E731

    total, unique_ips, first, last = one(
        "SELECT COUNT(*), COUNT(DISTINCT ip), MIN(ts), MAX(ts) FROM events WHERE ts >= ?"
    )
    durations = [r[0] for r in many(
        "SELECT duration_ms FROM events WHERE ts >= ? AND outcome = 'ok' AND duration_ms IS NOT NULL"
    )]
    sizes = one(
        "SELECT SUM(bytes_in), AVG(bytes_in), MAX(bytes_in), SUM(bytes_out) "
        "FROM events WHERE ts >= ? AND outcome = 'ok'"
    )
    ok_files = one(
        "SELECT COUNT(*), SUM(has_gps), SUM(CASE WHEN fields_found > 0 THEN 1 ELSE 0 END) "
        "FROM events WHERE ts >= ? AND outcome = 'ok'"
    )
    cleaned = one(
        "SELECT COUNT(*), SUM(CASE WHEN verified_clean = 1 THEN 1 ELSE 0 END) "
        "FROM events WHERE ts >= ? AND outcome = 'ok' AND event = 'clean'"
    )
    return {
        "days": days,
        "first": first,
        "last": last,
        "total": total,
        "unique_ips": unique_ips,
        "by_event_outcome": many(
            "SELECT event, outcome, COUNT(*) FROM events WHERE ts >= ? "
            "GROUP BY event, outcome ORDER BY event, COUNT(*) DESC"
        ),
        "per_day": many(
            "SELECT substr(ts, 1, 10) d, COUNT(*), COUNT(DISTINCT ip) FROM events "
            "WHERE ts >= ? GROUP BY d ORDER BY d DESC LIMIT 14"
        ),
        "top_ips": many(
            "SELECT ip, COUNT(*), SUM(outcome = 'ok'), SUM(outcome = 'rate_limited'), MAX(country) "
            "FROM events WHERE ts >= ? GROUP BY ip ORDER BY COUNT(*) DESC LIMIT ?", TOP
        ),
        "top_countries": many(
            "SELECT country, COUNT(*) FROM events WHERE ts >= ? AND country IS NOT NULL "
            "GROUP BY country ORDER BY COUNT(*) DESC LIMIT ?", TOP
        ),
        "by_type": many(
            "SELECT category, ext, COUNT(*) FROM events WHERE ts >= ? AND category IS NOT NULL "
            "GROUP BY category, ext ORDER BY COUNT(*) DESC LIMIT ?", TOP
        ),
        "top_errors": many(
            "SELECT status, error, COUNT(*) FROM events WHERE ts >= ? AND outcome IN ('rejected','error') "
            "GROUP BY status, error ORDER BY COUNT(*) DESC LIMIT ?", TOP
        ),
        "bytes_in_total": sizes[0] or 0,
        "bytes_in_avg": sizes[1] or 0,
        "bytes_in_max": sizes[2] or 0,
        "bytes_out_total": sizes[3] or 0,
        "files_ok": ok_files[0] or 0,
        "files_with_gps": ok_files[1] or 0,
        "files_with_metadata": ok_files[2] or 0,
        "cleaned": cleaned[0] or 0,
        "cleaned_verified": cleaned[1] or 0,
        "p50_ms": _percentile(durations, 0.50),
        "p95_ms": _percentile(durations, 0.95),
    }


def _mb(value):
    return f"{(value or 0) / 1024 / 1024:.1f} MB"


def _pct(part, whole):
    return f"{100 * part / whole:.0f}%" if whole else "-"


def format_report(data):
    scope = f"last {data['days']} days" if data["days"] else "all time"
    lines = [
        f"Usage report ({scope})",
        f"  period        {data['first'] or '-'}  ->  {data['last'] or '-'}",
        f"  requests      {data['total']}    unique IPs {data['unique_ips']}",
        "",
        "Requests by event / outcome",
    ]
    lines += [f"  {e:<8} {o:<13} {n}" for e, o, n in data["by_event_outcome"]] or ["  (none)"]
    lines += [
        "",
        "Files processed successfully",
        f"  total {data['files_ok']}   with metadata {_pct(data['files_with_metadata'], data['files_ok'])}"
        f"   with GPS {_pct(data['files_with_gps'], data['files_ok'])}",
        f"  cleaned {data['cleaned']}   verified clean {_pct(data['cleaned_verified'], data['cleaned'])}",
        f"  uploaded {_mb(data['bytes_in_total'])}   avg {_mb(data['bytes_in_avg'])}   "
        f"max {_mb(data['bytes_in_max'])}   returned {_mb(data['bytes_out_total'])}",
        f"  latency p50 {data['p50_ms'] if data['p50_ms'] is not None else '-'} ms"
        f"   p95 {data['p95_ms'] if data['p95_ms'] is not None else '-'} ms",
        "",
        "Last days (requests / unique IPs)",
    ]
    lines += [f"  {d}  {n:>5}  {u:>4}" for d, n, u in data["per_day"]] or ["  (none)"]
    lines += ["", "Top IPs (requests / ok / rate-limited / country)"]
    lines += [f"  {ip or '-':<40} {n:>5} {ok or 0:>5} {rl or 0:>5}  {c or '-'}"
              for ip, n, ok, rl, c in data["top_ips"]] or ["  (none)"]
    lines += ["", "Top countries"]
    lines += [f"  {c}  {n}" for c, n in data["top_countries"]] or ["  (none)"]
    lines += ["", "File types"]
    lines += [f"  {cat:<6} {ext or '-':<7} {n}" for cat, ext, n in data["by_type"]] or ["  (none)"]
    lines += ["", "Top failures"]
    lines += [f"  {s}  {n:>4}  {e or '-'}" for s, e, n in data["top_errors"]] or ["  (none)"]
    return "\n".join(lines)


def export_csv(conn, path, days=None):
    """Write the raw events as CSV to ``path`` (``-`` for standard output)."""
    cursor = conn.execute("SELECT * FROM events WHERE ts >= ? ORDER BY id", (_since(days),))

    def write(handle):
        writer = csv.writer(handle)
        writer.writerow([column[0] for column in cursor.description])
        writer.writerows(cursor)

    if path == "-":
        write(sys.stdout)
    else:
        with open(path, "w", newline="", encoding="utf-8") as handle:
            write(handle)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Usage report from the tracker database.")
    parser.add_argument("--db", default=os.getenv("TRACKER_DB", ""), help="SQLite file (default: $TRACKER_DB)")
    parser.add_argument("--days", type=int, default=None, help="Only the last N days")
    parser.add_argument("--csv", metavar="FILE", help="Export the raw events to CSV (FILE or - for stdout)")
    args = parser.parse_args(argv)

    if not args.db or not os.path.exists(args.db):
        print("Tracker database not found. Set TRACKER_DB or pass --db.", file=sys.stderr)
        return 2
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    if args.csv:
        export_csv(conn, args.csv, args.days)
        if args.csv != "-":
            print(f"Exported to {args.csv}")
    else:
        print(format_report(summary(conn, args.days)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
