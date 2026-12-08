"""Import legacy test sheets (.xlsx or .csv) into the TDM.

Pipeline
  1. extract   every row is stored verbatim in staging.import_row (raw jsonb)
  2. normalise header variants, date formats, decimal commas, units, name aliases
  3. validate  unknown drivers/layouts/tyre sets and impossible values are rejected
               with a readable reason; nothing is guessed silently
  4. load      each clean row becomes a run (and its laps) inside a savepoint, so a
               database constraint failure rejects that row only
  5. report    totals and the reason for every rejected row

The same file is never imported twice (file hash) and the same run is never loaded
twice, even from different files (row fingerprint).

Usage:  python -m importer.import_sheet FILE [--dry-run]
"""
import argparse
import csv
import hashlib
import io
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from app.config import settings

LEGACY_SETUP_NAME = "Legacy import (setup unknown)"
LOCAL_TZ = timezone(timedelta(hours=1))

# Header variants seen in the old sheets -> canonical field.
HEADERS = {
    "date": {"data", "date", "giorno"},
    "vehicle": {"auto", "car", "vettura", "vehicle"},
    "location": {"pista", "track", "circuito", "location"},
    "layout": {"prova", "layout", "evento", "event"},
    "driver": {"pilota", "driver"},
    "start": {"ora", "orario", "time", "start"},
    "laps": {"tempi giro", "tempi", "lap times", "laps"},
    "ambient": {"t amb", "t. amb", "temp aria", "ambient", "t aria"},
    "asphalt": {"t asfalto", "t. asfalto", "temp asfalto", "asphalt", "t pista"},
    "tire_set": {"set", "set gomme", "tyre set", "tire set"},
    "notes": {"note", "notes", "commenti"},
}


@dataclass
class Row:
    number: int
    raw: dict
    values: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- extract
def read_rows(path: Path) -> list[tuple[int, dict]]:
    """Returns (sheet row number, {canonical field: cell}) for every row below the header."""
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        sheet = load_workbook(path, data_only=True).active
        rows = list(sheet.iter_rows(values_only=True))
    else:
        text = path.read_text(encoding="utf-8-sig")
        dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=",;\t")
        rows = list(csv.reader(io.StringIO(text), dialect))
    header_idx = next(i for i, r in enumerate(rows) if r and any(_canon(c) for c in r))
    header = [_canon(c) for c in rows[header_idx]]
    return [(header_idx + 2 + i, {h: v for h, v in zip(header, r) if h})
            for i, r in enumerate(rows[header_idx + 1:])]


def _canon(cell) -> str | None:
    if cell is None:
        return None
    key = re.sub(r"\(.*?\)", "", str(cell))            # "T amb (°C)" -> "T amb"
    key = re.sub(r"\s+", " ", key).strip().lower()
    return next((canon for canon, variants in HEADERS.items() if key in variants), None)


# --------------------------------------------------------------------------- normalise
def parse_date(v) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if v in (None, ""):
        raise ValueError("missing date")
    s = str(v).strip()
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d.%m.%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"unreadable date '{s}'")


def parse_time(v) -> time | None:
    if v in (None, ""):
        return None
    if isinstance(v, time):
        return v
    if isinstance(v, datetime):
        return v.time()
    m = re.fullmatch(r"(\d{1,2})[:.h](\d{2})", str(v).strip())
    if not m:
        raise ValueError(f"unreadable start time '{v}'")
    return time(int(m[1]), int(m[2]))


def parse_temperature(v) -> float | None:
    if v in (None, "", "-", "n/a"):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).lower().replace("°", "").replace("c", "").replace(",", ".").strip()
    try:
        return float(s)
    except ValueError:
        raise ValueError(f"unreadable temperature '{v}'") from None


LAP_RE = re.compile(r"^(?:(\d+):)?(\d+(?:[.,]\d+)?)(?:\s*\+\s*(\d+(?:[.,]\d+)?))?(\*)?$")


def parse_laps(v) -> list[tuple[int, int, bool]]:
    """'1:05.32; 1:04,9+2; 66.1*' -> [(ms, penalty_ms, valid)].
    '+N' adds N seconds of penalty, a trailing '*' marks an invalid lap (out-lap, off)."""
    if v in (None, ""):
        raise ValueError("no lap times")
    if isinstance(v, (int, float)):
        v = str(v)
    laps = []
    for token in re.split(r"[;|\n]+|\s{2,}", str(v)):
        token = token.strip().replace(" ", "")
        if not token:
            continue
        if token.upper() in ("DNF", "X"):
            continue  # lap not completed: not a lap
        m = LAP_RE.match(token)
        if not m:
            raise ValueError(f"unreadable lap time '{token}'")
        minutes = int(m[1] or 0)
        seconds = float(m[2].replace(",", "."))
        penalty = float((m[3] or "0").replace(",", "."))
        laps.append((round((minutes * 60 + seconds) * 1000), round(penalty * 1000), not m[4]))
    if not laps:
        raise ValueError("no completed laps")
    return laps


def norm_set_label(v) -> str | None:
    if v in (None, ""):
        return None
    m = re.fullmatch(r"s\s*-?\s*(\d+)", str(v).strip().lower())
    return f"S-{int(m[1]):02d}" if m else str(v).strip()


def key(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip().lower()


# --------------------------------------------------------------------------- lookups
class Lookup:
    """Resolves names to ids: exact name/code first, then the alias table,
    then an unambiguous surname for drivers. Never guesses between candidates."""

    def __init__(self, conn: psycopg.Connection):
        self.conn = conn
        self.aliases = {(k, a): i for k, a, i in conn.execute("SELECT kind, alias, entity_id FROM alias")}
        self.vehicles = {key(c): i for i, c in conn.execute("SELECT vehicle_id, code FROM vehicle")}
        self.locations = {key(n): i for i, n in conn.execute("SELECT location_id, name FROM track_location")}
        self.layouts = conn.execute("SELECT layout_id, location_id, name, activity::text FROM track_layout").fetchall()
        self.drivers = conn.execute("SELECT person_id, full_name FROM driver JOIN person USING (person_id)").fetchall()
        self.sets = {n: i for i, n in conn.execute("SELECT tire_set_id, label FROM tire_set")}

    def vehicle(self, v):
        k = key(v)
        return self.vehicles.get(k) or self.aliases.get(("vehicle", k)) or self._fail("vehicle", v)

    def location(self, v):
        k = key(v)
        hit = self.locations.get(k) or [i for n, i in self.locations.items() if k and k in n]
        if isinstance(hit, list):
            return hit[0] if len(hit) == 1 else self._fail("track location", v)
        return hit

    def layout(self, location_id, v):
        k = key(v)
        if (k_alias := self.aliases.get(("layout", k))) is not None:
            return k_alias
        cands = [l for l, loc, name, act in self.layouts
                 if loc == location_id and (k == key(name) or k == act or k.replace(" ", "") == act)]
        return cands[0] if len(cands) == 1 else self._fail("layout at that track", v)

    def driver(self, v):
        k = key(v)
        if not k:
            raise LookupError("missing driver")
        if (hit := self.aliases.get(("driver", k))) is not None:
            return hit
        exact = [i for i, n in self.drivers if key(n) == k]
        if exact:
            return exact[0]
        surname = [i for i, n in self.drivers if key(n).split()[-1] == k.split()[-1]]
        return surname[0] if len(surname) == 1 else self._fail("driver", v)

    def tire_set(self, label):
        return None if label is None else self.sets.get(label) or self._fail("tyre set", label)

    @staticmethod
    def _fail(what, v):
        raise LookupError(f"unknown {what} '{v}'")


# --------------------------------------------------------------------------- validate
def normalise(row: Row, lk: Lookup) -> None:
    r = row.raw
    def attempt(name, fn):
        try:
            row.values[name] = fn()
        except (ValueError, LookupError) as e:
            row.errors.append(str(e))

    attempt("date", lambda: parse_date(r.get("date")))
    attempt("start", lambda: parse_time(r.get("start")))
    attempt("vehicle_id", lambda: lk.vehicle(r.get("vehicle")))
    attempt("location_id", lambda: lk.location(r.get("location")))
    if "location_id" in row.values:
        attempt("layout_id", lambda: lk.layout(row.values["location_id"], r.get("layout")))
    attempt("driver_id", lambda: lk.driver(r.get("driver")))
    attempt("laps", lambda: parse_laps(r.get("laps")))
    attempt("ambient", lambda: parse_temperature(r.get("ambient")))
    attempt("asphalt", lambda: parse_temperature(r.get("asphalt")))
    attempt("tire_set_id", lambda: lk.tire_set(norm_set_label(r.get("tire_set"))))
    row.values["notes"] = (str(r["notes"]).strip() or None) if r.get("notes") else None

    a, s = row.values.get("ambient"), row.values.get("asphalt")
    if a is not None and s is not None and s < a - 5:
        row.errors.append(f"asphalt {s} C colder than air {a} C: columns probably swapped")
    for ms, _, _ in row.values.get("laps", []):
        if not 1000 <= ms <= 1_800_000:
            row.errors.append(f"impossible lap time {ms} ms")


def fingerprint(v: dict) -> str:
    payload = [str(v["date"]), v["vehicle_id"], v["layout_id"], v["driver_id"],
               [l[0] for l in v["laps"]]]
    return hashlib.sha256(json.dumps(payload).encode()).hexdigest()


# --------------------------------------------------------------------------- load
def legacy_setup(conn, vehicle_id: int) -> int:
    row = conn.execute("SELECT snapshot_id FROM setup_snapshot WHERE vehicle_id = %s AND name = %s",
                       (vehicle_id, LEGACY_SETUP_NAME)).fetchone()
    if row:
        return row[0]
    return conn.execute("""INSERT INTO setup_snapshot (vehicle_id, name, reason, created_at)
                           VALUES (%s, %s, 'Setup not recorded in the legacy sheet', '2000-01-01')
                           RETURNING snapshot_id""", (vehicle_id, LEGACY_SETUP_NAME)).fetchone()[0]


def load_row(conn, v: dict) -> int:
    test_id = conn.execute(
        """INSERT INTO test (season_id, vehicle_id, location_id, test_date, status)
           SELECT season_id, %(vehicle_id)s, %(location_id)s, %(date)s, 'completed' FROM season
           WHERE %(date)s BETWEEN start_date AND end_date
           ON CONFLICT (vehicle_id, location_id, test_date)
           DO UPDATE SET status = test.status RETURNING test_id""", v).fetchone()
    if test_id is None:
        raise ValueError(f"no season covers {v['date']}")
    seq = conn.execute("SELECT coalesce(max(seq), 0) + 1 FROM run WHERE test_id = %s",
                       test_id).fetchone()[0]
    start = datetime.combine(v["date"], v["start"] or time(12, 0), LOCAL_TZ)
    if v["start"] is None:
        start += timedelta(minutes=30 * (seq - 1))  # keeps sheet order when the time is unknown
    run_id = conn.execute(
        """INSERT INTO run (test_id, vehicle_id, seq, layout_id, driver_id, setup_id, tire_set_id,
                            started_at, ambient_temp_c, asphalt_temp_c, expected_laps, notes, source)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'import') RETURNING run_id""",
        (test_id[0], v["vehicle_id"], seq, v["layout_id"], v["driver_id"],
         legacy_setup(conn, v["vehicle_id"]), v["tire_set_id"], start, v["ambient"],
         v["asphalt"], len(v["laps"]), v["notes"])).fetchone()[0]
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO lap VALUES (%s, %s, %s, %s, %s)",
                        [(run_id, n, ms, pen, ok) for n, (ms, pen, ok) in enumerate(v["laps"], 1)])
    return run_id


def import_file(conn: psycopg.Connection, path: Path) -> dict:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if conn.execute("SELECT 1 FROM staging.import_batch WHERE file_sha256 = %s", (digest,)).fetchone():
        raise SystemExit(f"{path.name} was already imported (same content)")
    batch = conn.execute("INSERT INTO staging.import_batch (file_name, file_sha256) VALUES (%s, %s) "
                         "RETURNING batch_id", (path.name, digest)).fetchone()[0]
    lk = Lookup(conn)
    report = {"loaded": 0, "rejected": 0, "duplicate": 0, "problems": []}
    seen: set[str] = set()
    for n, raw in read_rows(path):
        if not any(str(x or "").strip() for x in raw.values()):
            continue  # blank spacer row
        row = Row(n, raw)
        normalise(row, lk)
        status, fp, run_id = "rejected", None, None
        if not row.errors:
            fp = fingerprint(row.values)
            already = conn.execute("SELECT 1 FROM staging.import_row WHERE fingerprint = %s "
                                   "AND status = 'loaded'", (fp,)).fetchone()
            if fp in seen or already:
                status = "duplicate"
            else:
                try:
                    with conn.transaction():  # savepoint: one bad row does not abort the file
                        run_id = load_row(conn, row.values)
                    status = "loaded"
                    seen.add(fp)
                except (psycopg.errors.IntegrityError, ValueError) as e:
                    msg = e.diag.message_primary if isinstance(e, psycopg.Error) else str(e)
                    row.errors.append(f"rejected by the database: {msg}")
        report[status] += 1
        if status != "loaded":
            report["problems"].append((n, status, row.errors))
        conn.execute("""INSERT INTO staging.import_row (batch_id, row_number, raw, status, errors,
                            fingerprint, run_id) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                     (batch, n, Jsonb({k: str(v) if v is not None else None for k, v in raw.items()}),
                      status, row.errors, fp, run_id))
    conn.execute("""UPDATE staging.import_batch SET rows_total = %s, rows_loaded = %s,
                    rows_rejected = %s WHERE batch_id = %s""",
                 (report["loaded"] + report["rejected"] + report["duplicate"],
                  report["loaded"], report["rejected"], batch))
    report["batch_id"] = batch
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("file", type=Path)
    ap.add_argument("--dry-run", action="store_true", help="validate and report, then roll back")
    args = ap.parse_args(argv)
    with psycopg.connect(settings.database_url, options="-c search_path=tdm") as conn:
        report = import_file(conn, args.file)
        print(f"{args.file.name}: {report['loaded']} loaded, {report['duplicate']} duplicates, "
              f"{report['rejected']} rejected")
        for n, status, errors in report["problems"]:
            print(f"  row {n:>3} {status:<9} " + "; ".join(errors or ["already imported"]))
        if args.dry_run:
            conn.rollback()
            print("dry run: nothing was saved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
