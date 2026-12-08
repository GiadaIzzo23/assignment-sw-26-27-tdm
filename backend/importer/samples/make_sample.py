"""Builds legacy_2024_25.xlsx, a deliberately messy copy of the old test log.

It reproduces the problems found in real hand-kept sheets: a title row above the
header, mixed date formats, decimal commas, units typed in cells, nicknames,
duplicated rows, swapped columns, typos and blank spacer rows.
"""
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook

ROWS = [
    # Data, Auto, Pista, Prova, Pilota, Ora, Tempi giro, T amb (°C), T asfalto, Set, Note
    ("12/10/2024", "EV-24", "Karting Circuit North", "Endurance", "Giorgio", "10:15",
     "1:12.40*; 1:09.85; 1:09,42; 1:10.10+2; 1:09.77; 1:09.60", "18°C", "27", "S1", "baseline"),
    ("12/10/2024", "ev24", "karting", "endu", "G. Neri", "11.20",
     "1:09.30; 1:09.12; 1:08.95; 1:09.40", "19", "29 °C", "S1", ""),
    ("12/10/2024", "EV-24", "Karting Circuit North", "AX", "Marco Bianchi", "",
     "58.2; 57,6; 57.31; 57.9", "20,5", "31", "s-02", "new driver"),
    ("12/10/2024", "EV-24", "Karting Circuit North", "AX", "Marco Bianchi", "",
     "58.2; 57,6; 57.31; 57.9", "20,5", "31", "s-02", "new driver"),          # duplicate
    (None,) * 11,
    (datetime(2024, 11, 9), "Gen 4", "Airfield", "Skid pad", "Sara", "9:40",
     "5.31 | 5.22 | 5,19 | 5.25", "12", "17", "S 03", ""),
    (datetime(2024, 11, 9), "Gen 4", "Airfield", "ACC", "conti", "10:05", "4.12", "12", "18", "S 03", ""),
    (datetime(2024, 11, 9), "Gen 4", "Airfield", "ACC", "Luca F.", "10:20", "4.31; DNF", "13", "18", "S 03",
     "launch control fault on 2nd attempt"),
    (datetime(2024, 11, 9), "Gen 4", "Airfield", "Skid pad", "Zeno", "10:45",
     "5.40; 5.38", "13", "19", "S 03", "guest driver"),                         # unknown driver
    ("2024-11-09", "EV-24", "Airfield", "Skidpad", "bianchi", "11:30",
     "5.28; 5.21; 0.4", "14", "20", "S-03", "timing gate glitch"),              # impossible lap
    (None,) * 11,
    ("9.3.2025", "EV-24", "Karting Circuit North", "Endurance", "neri g.", "14:00",
     "1:10.2; 1:09.9; 1:09.5; 1:09.8; 1:10.0; 1:09.7; 1:09.6; 1:09.9", "30", "15", "S-04",
     ""),                                                                       # swapped temps
    ("9.3.2025", "EV-24", "Karting Circuit North", "Endurance", "Sara", "15:10",
     "1:11.0*; 1:09.4; 1:09.1; 1:08.9; 1:09.0; 1:08.8", "16", "26", "S-04", "best stint"),
    ("9/3/25", "EV-24", "Karting Circuit North", "Autocross", "Luca F.", "",
     "57.8; 57.2; 56.9", "16", "26", "S-12", ""),                              # unknown tyre set
    ("05/04/2025", "EV-24", "Karting Circuit North", "Endurance", "Marco", "10:00",
     "1:08.9; 1:08.6; 1:08.4; 1:08.7; 1:08.5; 1:08.3; 1:08.6", "21", "33", "S-05", "new rear bar"),
    ("05/04/2025", "EV-24", "Karting Circuit North", "Endurance", "Giorgio", "11:10",
     "1:08.7; 1:08.2; 1:08.0; 1:08.4; 1:08.1", "22", "35", "s5", ""),
    ("05/04/2025", "EV-24", "Karting Circuit North", "Autocross", "Sara", "12:00",
     "56.4; 55.9+2; 55.7", "23", "37", "S-05", "cone at the slalom"),
    ("31/04/2025", "EV-24", "Karting Circuit North", "Autocross", "Sara", "",
     "56.0", "23", "36", "S-05", ""),                                           # impossible date
]


def build(path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Test log 24-25"
    ws.append(["STAGIONE 2024/25 - LOG TEST (non modificare le colonne!)"])
    ws.append([])
    ws.append(["Data", "Auto", "Pista", "Prova", "Pilota", "Ora", "Tempi giro",
               "T amb (°C)", "T asfalto", "Set", "Note"])
    for r in ROWS:
        ws.append(list(r))
    wb.save(path)


if __name__ == "__main__":
    build(Path(__file__).with_name("legacy_2024_25.xlsx"))
