"""Offene Bestellmengen aus Bestellpositionen und Wareneingängen ermitteln."""

import argparse
import csv
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path


BEISPIELE = Path(__file__).resolve().parent / "beispiele"
KENNUNG = re.compile(r"[A-Z0-9][A-Z0-9-]{0,39}")
SPALTEN = {
    "bestellen": ("auftrag", "artikel", "menge"),
    "buchen": ("beleg", "auftrag", "artikel", "menge"),
}

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS position (
        auftrag TEXT NOT NULL,
        artikel TEXT NOT NULL,
        menge INTEGER NOT NULL CHECK (menge BETWEEN 1 AND 1000000),
        PRIMARY KEY (auftrag, artikel)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS eingang (
        beleg TEXT NOT NULL PRIMARY KEY,
        auftrag TEXT NOT NULL,
        artikel TEXT NOT NULL,
        menge INTEGER NOT NULL CHECK (menge BETWEEN 1 AND 1000000),
        FOREIGN KEY (auftrag, artikel) REFERENCES position (auftrag, artikel)
    )
    """,
    "CREATE INDEX IF NOT EXISTS eingang_position ON eingang (auftrag, artikel)",
    """
    CREATE VIEW IF NOT EXISTS positionsstand AS
        SELECT p.auftrag, p.artikel, p.menge AS bestellt,
               COALESCE(SUM(e.menge), 0) AS geliefert,
               p.menge - COALESCE(SUM(e.menge), 0) AS offen
          FROM position AS p
          LEFT JOIN eingang AS e ON e.auftrag = p.auftrag AND e.artikel = p.artikel
         GROUP BY p.auftrag, p.artikel, p.menge
    """,
)


class Datenfehler(ValueError):
    """Die Datei ist lesbar, verletzt aber das Format oder eine Buchungsregel."""


def verbinde(ziel, *, nur_lesen=False):
    if nur_lesen:
        ziel = Path(ziel).resolve().as_uri() + "?mode=ro"
    verbindung = sqlite3.connect(ziel, uri=nur_lesen)
    verbindung.execute("PRAGMA foreign_keys = ON")
    return verbindung


def werte_pruefen(spalten, zellen):
    if len(zellen) != len(spalten):
        raise Datenfehler(f"{len(spalten)} Felder erwartet, {len(zellen)} erhalten.")
    *kennungen, menge = (zelle.strip() for zelle in zellen)
    for name, wert in zip(spalten[:-1], kennungen):
        if not KENNUNG.fullmatch(wert):
            raise Datenfehler(f"Ungültige Kennung im Feld {name}.")
    if not re.fullmatch(r"[0-9]{1,7}", menge) or not 1 <= int(menge) <= 1_000_000:
        raise Datenfehler("Die Menge muss eine ganze Zahl zwischen 1 und 1000000 sein.")
    return (*kennungen, int(menge))


def bestellposition(db, auftrag, artikel, menge):
    vorhanden = db.execute(
        "SELECT menge FROM position WHERE auftrag = ? AND artikel = ?", (auftrag, artikel)
    ).fetchone()
    if vorhanden is None:
        db.execute(
            "INSERT INTO position (auftrag, artikel, menge) VALUES (?, ?, ?)", (auftrag, artikel, menge)
        )
        return True
    if vorhanden[0] != menge:
        raise Datenfehler(f"Bestellposition {auftrag}/{artikel} hat bereits die Menge {vorhanden[0]}.")
    return False


def wareneingang(db, beleg, auftrag, artikel, menge):
    daten = (auftrag, artikel, menge)
    vorhanden = db.execute(
        "SELECT auftrag, artikel, menge FROM eingang WHERE beleg = ?", (beleg,)
    ).fetchone()
    if vorhanden is not None:
        if vorhanden == daten:
            return False
        raise Datenfehler(f"Beleg {beleg} ist bereits mit anderen Daten gebucht.")

    stand = db.execute(
        "SELECT offen FROM positionsstand WHERE auftrag = ? AND artikel = ?", (auftrag, artikel)
    ).fetchone()
    if stand is None:
        raise Datenfehler(f"Unbekannte Bestellposition {auftrag}/{artikel}.")
    if menge > stand[0]:
        raise Datenfehler(f"Für {auftrag}/{artikel} sind {stand[0]} Stück offen, gemeldet wurden {menge}.")
    db.execute(
        "INSERT INTO eingang (beleg, auftrag, artikel, menge) VALUES (?, ?, ?, ?)",
        (beleg, auftrag, artikel, menge),
    )
    return True


def importiere(db, datei, art):
    """Die gesamte Datei bestätigen oder alle Änderungen aus ihr zurücknehmen."""
    spalten = SPALTEN[art]
    speichern = bestellposition if art == "bestellen" else wareneingang
    neu = unveraendert = 0
    with datei.open(encoding="utf-8-sig", newline="") as quelle, db:
        zeilen = csv.reader(quelle, delimiter=";", strict=True)
        try:
            if next(zeilen, None) != list(spalten):
                raise Datenfehler("Erwartete Kopfzeile: " + ";".join(spalten))
            # Schreibrecht vor dem Abgleich sichern. Der offene Bestand darf sich
            # zwischen Lesen und Buchen durch einen zweiten Import nicht ändern.
            db.execute("BEGIN IMMEDIATE")
            for anweisung in SCHEMA:
                db.execute(anweisung)
            for zellen in zeilen:
                werte = werte_pruefen(spalten, zellen)
                if speichern(db, *werte):
                    neu += 1
                else:
                    unveraendert += 1
        except (Datenfehler, csv.Error) as fehler:
            raise Datenfehler(f"{datei.name}, Zeile {max(1, zeilen.line_num)}: {fehler}") from fehler
    return neu, unveraendert


def zeige_import(db, datei, art):
    neu, unveraendert = importiere(db, datei, art)
    bezeichnung = "Bestellpositionen" if art == "bestellen" else "Wareneingänge"
    print(f"{bezeichnung}: {neu} neu, {unveraendert} unverändert.")


def bericht(db):
    zeilen = db.execute(
        "SELECT auftrag, artikel, bestellt, geliefert, offen FROM positionsstand ORDER BY auftrag, artikel"
    )
    print("Auftrag;Artikel;Bestellt;Geliefert;Offen")
    for zeile in zeilen:
        print(";".join(str(wert) for wert in zeile))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    befehle = parser.add_subparsers(dest="befehl", required=True)
    befehle.add_parser("demo", help="Mit den Beispieldaten im Arbeitsspeicher starten.")
    for name, hilfe in [("bestellen", "Bestellpositionen importieren."),
                         ("buchen", "Wareneingänge zu Bestellpositionen buchen.")]:
        befehl = befehle.add_parser(name, help=hilfe)
        befehl.add_argument("datenbank", type=Path)
        befehl.add_argument("datei", type=Path)
    befehle.add_parser("bericht", help="Gelieferte und offene Mengen anzeigen.").add_argument(
        "datenbank", type=Path
    )
    args = parser.parse_args(argv)
    try:
        if args.befehl == "demo":
            with closing(verbinde(":memory:")) as db:
                zeige_import(db, BEISPIELE / "bestellungen.csv", "bestellen")
                zeige_import(db, BEISPIELE / "lieferungen.csv", "buchen")
                bericht(db)
        elif args.befehl == "bericht":
            with closing(verbinde(args.datenbank, nur_lesen=True)) as db:
                bericht(db)
        else:
            with closing(verbinde(args.datenbank)) as db:
                zeige_import(db, args.datei, args.befehl)
    except Datenfehler as fehler:
        print(f"Import abgelehnt: {fehler}", file=sys.stderr)
        return 1
    except (OSError, UnicodeError, sqlite3.Error) as fehler:
        print(f"Datei- oder Datenbankfehler: {fehler}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
