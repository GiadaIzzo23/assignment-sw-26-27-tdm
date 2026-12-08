"""Legacy spreadsheet import: parsing, validation, idempotency."""
from datetime import date
from decimal import Decimal

import psycopg
import pytest

from importer.import_sheet import import_file, norm_set_label, parse_date, parse_laps, parse_temperature


@pytest.mark.parametrize("text, expected", [
    ("1:05.32; 1:04,9", [(65320, 0, True), (64900, 0, True)]),
    ("5.31 | 5.22", [(5310, 0, True), (5220, 0, True)]),
    ("1:10.2*; 1:09.9+2", [(70200, 0, False), (69900, 2000, True)]),
    ("4.31; DNF", [(4310, 0, True)]),
])
def test_parse_laps(text, expected):
    assert parse_laps(text) == expected


@pytest.mark.parametrize("bad", ["", "fast", "1:xx"])
def test_unreadable_laps_are_rejected(bad):
    with pytest.raises(ValueError):
        parse_laps(bad)


@pytest.mark.parametrize("text", ["12/10/2024", "2024-10-12", "12.10.2024", "12/10/24"])
def test_parse_date_formats(text):
    assert parse_date(text) == date(2024, 10, 12)


def test_impossible_date_is_rejected():
    with pytest.raises(ValueError):
        parse_date("31/04/2025")


@pytest.mark.parametrize("text, value", [("18°C", 18.0), ("20,5", 20.5), ("31 °C", 31.0), ("", None)])
def test_parse_temperature(text, value):
    assert parse_temperature(text) == value


@pytest.mark.parametrize("text, label", [("S1", "S-01"), ("s-02", "S-02"), ("S 03", "S-03")])
def test_tire_set_labels_are_normalised(text, label):
    assert norm_set_label(text) == label


SHEET = """Data;Auto;Pista;Prova;Pilota;Tempi giro;T amb (°C);T asfalto;Set;Note
20/02/2026;car-a;test track;Endurance;driver x;1:10.0* | 1:08,5 | 1:08.1+2;12°C;21;;baseline
20/02/2026;CAR-A;Test Track;skid pad;Y;5.3 | 5.2;12;22;;
20/02/2026;CAR-A;Test Track;skid pad;Y;5.3 | 5.2;12;22;;
20/02/2026;CAR-A;Test Track;Endurance;Nobody;1:09.0;12;22;;
;;;;;;;;;
20/02/2026;CAR-A;Test Track;Endurance;Driver X;1:09.0;30;12;;
"""


@pytest.fixture
def cleanup(database):
    """The import commits; remove what it created so other tests see the fixture data only."""
    yield
    with psycopg.connect(database, options="-c search_path=tdm") as conn:
        conn.execute("DELETE FROM staging.import_batch")
        conn.execute("DELETE FROM run WHERE source = 'import'")
        conn.execute("DELETE FROM test WHERE test_id NOT IN (1, 2, 3)")
        conn.execute("DELETE FROM setup_snapshot WHERE name LIKE 'Legacy import%%'")


def test_import_pipeline(database, tmp_path, cleanup):
    path = tmp_path / "legacy.csv"
    path.write_text(SHEET, encoding="utf-8")
    with psycopg.connect(database, options="-c search_path=tdm") as conn:
        report = import_file(conn, path)
        assert (report["loaded"], report["duplicate"], report["rejected"]) == (2, 1, 2)
        problems = {n: errors for n, _, errors in report["problems"]}
        assert problems[5] == ["unknown driver 'Nobody'"]
        assert "columns probably swapped" in problems[7][0]

        runs = conn.execute("""SELECT r.driver_id, r.source, rd.distance_m, bl.total_time_ms
                               FROM run r JOIN run_distance rd USING (run_id)
                               LEFT JOIN best_lap bl USING (run_id)
                               WHERE r.source = 'import' ORDER BY r.run_id""").fetchall()
        # Endurance: 3 laps x 1000 m, best valid lap 68.5 s; skidpad: 2 x 57.3 m
        assert runs == [(1, "import", 3000, 68500), (2, "import", Decimal("114.6"), 5200)]
        outcome = conn.execute("""SELECT DISTINCT outcome FROM plan_vs_actual p JOIN run r USING (run_id)
                                  WHERE r.source = 'import'""").fetchall()
        assert outcome == [("imported",)]
        conn.commit()

    # the same file is refused, and the same runs in another file are duplicates
    with psycopg.connect(database, options="-c search_path=tdm") as conn:
        with pytest.raises(SystemExit):
            import_file(conn, path)
    copy = tmp_path / "copy.csv"
    copy.write_text(SHEET + "\n", encoding="utf-8")
    with psycopg.connect(database, options="-c search_path=tdm") as conn:
        again = import_file(conn, copy)
        assert again["loaded"] == 0 and again["duplicate"] == 3
        conn.rollback()
