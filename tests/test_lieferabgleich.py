import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import lieferabgleich as app


ROOT = Path(app.__file__).resolve().parent
BESTELLUNGEN = app.BEISPIELE / "bestellungen.csv"
LIEFERUNGEN = app.BEISPIELE / "lieferungen.csv"


class Buchungstest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ordner = Path(temp.name)
        self.db = app.verbinde(":memory:")
        self.addCleanup(self.db.close)
        app.importiere(self.db, BESTELLUNGEN, "bestellen")

    def daten(self, kopf, *zeilen):
        pfad = self.ordner / "eingabe.csv"
        pfad.write_text("\n".join([kopf, *zeilen]) + "\n", encoding="utf-8")
        return pfad

    def stand(self):
        return self.db.execute(
            "SELECT auftrag, artikel, bestellt, geliefert, offen FROM positionsstand ORDER BY auftrag, artikel"
        ).fetchall()

    def test_unbelieferte_positionen_im_bericht(self):
        self.assertEqual(self.stand(), [
            ("B-100", "CLIP-1", 8, 0, 8), ("B-100", "MAPPE-2", 4, 0, 4), ("B-200", "CLIP-1", 6, 0, 6)
        ])

    def test_teil_und_volllieferung_getrennt_pro_auftrag(self):
        self.assertEqual(app.importiere(self.db, LIEFERUNGEN, "buchen"), (3, 0))
        self.assertEqual(self.stand(), [
            ("B-100", "CLIP-1", 8, 5, 3), ("B-100", "MAPPE-2", 4, 4, 0), ("B-200", "CLIP-1", 6, 0, 6)
        ])

    def test_wiederholte_dateien_aendern_keine_menge(self):
        app.importiere(self.db, LIEFERUNGEN, "buchen")
        vorher = self.stand()
        self.assertEqual(app.importiere(self.db, BESTELLUNGEN, "bestellen"), (0, 3))
        self.assertEqual(app.importiere(self.db, LIEFERUNGEN, "buchen"), (0, 3))
        self.assertEqual(self.stand(), vorher)

    def test_gleicher_beleg_zweimal_in_einer_datei(self):
        pfad = self.daten("beleg;auftrag;artikel;menge", "X;B-100;CLIP-1;8", "X;B-100;CLIP-1;8")
        self.assertEqual(app.importiere(self.db, pfad, "buchen"), (1, 1))
        self.assertEqual(self.stand()[0][-1], 0)

    def test_ueberlieferung_nimmt_auch_fruehere_zeile_zurueck(self):
        app.importiere(self.db, LIEFERUNGEN, "buchen")
        vorher = self.stand()
        with self.assertRaisesRegex(app.Datenfehler, "Zeile 3.*2 Stück offen"):
            app.importiere(self.db, app.BEISPIELE / "lieferungen_fehlerhaft.csv", "buchen")
        self.assertEqual(self.stand(), vorher)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM eingang").fetchone()[0], 3)

    def test_belegnummer_mit_abweichendem_inhalt_ist_konflikt(self):
        app.importiere(self.db, LIEFERUNGEN, "buchen")
        vorher = self.stand()
        for zeile in ("E-01;B-100;CLIP-1;3", "E-01;B-200;CLIP-1;2", "E-01;B-100;MAPPE-2;2"):
            with self.subTest(zeile=zeile):
                pfad = self.daten("beleg;auftrag;artikel;menge", "FRISCH;B-200;CLIP-1;1", zeile)
                with self.assertRaisesRegex(app.Datenfehler, "anderen Daten"):
                    app.importiere(self.db, pfad, "buchen")
                self.assertEqual(self.stand(), vorher)

    def test_widersprechende_bestellmenge_wird_zurueckgerollt(self):
        pfad = self.daten("auftrag;artikel;menge", "B-999;NEU;3", "B-100;CLIP-1;9")
        with self.assertRaisesRegex(app.Datenfehler, "Zeile 3.*Menge 8"):
            app.importiere(self.db, pfad, "bestellen")
        self.assertEqual(len(self.stand()), 3)
        self.assertEqual(self.stand()[0][2], 8)

    def test_unbekannte_position(self):
        pfad = self.daten("beleg;auftrag;artikel;menge", "X;B-200;MAPPE-2;1")
        with self.assertRaisesRegex(app.Datenfehler, "Unbekannte Bestellposition"):
            app.importiere(self.db, pfad, "buchen")
        with self.assertRaises(sqlite3.IntegrityError), self.db:
            self.db.execute("INSERT INTO eingang VALUES ('X', 'B-200', 'MAPPE-2', 1)")

    def test_datenregeln_und_mengenobergrenze(self):
        for falsch in ("0", "-1", "1.5", "1000001", "9" * 25, "２", ""):
            with self.subTest(falsch=falsch):
                pfad = self.daten("auftrag;artikel;menge", f"B-300;TEST;{falsch}")
                with self.assertRaisesRegex(app.Datenfehler, "Menge"):
                    app.importiere(self.db, pfad, "bestellen")
        pfad = self.daten("auftrag;artikel;menge", " RAND ; TEIL ;1000000")
        self.assertEqual(app.importiere(self.db, pfad, "bestellen"), (1, 0))
        self.assertEqual(self.stand()[-1], ("RAND", "TEIL", 1_000_000, 0, 1_000_000))

    def test_kopf_feldanzahl_kennung_und_csv_syntax(self):
        for inhalt in ("falsch\n", "auftrag;artikel;menge\nK;A\n",
                       "auftrag;artikel;menge\nK;klein;1\n",
                       'auftrag;artikel;menge\nK;"offen;1\n'):
            with self.subTest(inhalt=inhalt):
                pfad = self.ordner / "kaputt.csv"
                pfad.write_text(inhalt, encoding="utf-8")
                with self.assertRaisesRegex(app.Datenfehler, "kaputt.csv, Zeile"):
                    app.importiere(self.db, pfad, "bestellen")
        self.assertEqual(len(self.stand()), 3)

    def test_nur_kopf_und_bom_sind_gueltig(self):
        pfad = self.daten("beleg;auftrag;artikel;menge")
        pfad.write_bytes(b"\xef\xbb\xbf" + pfad.read_bytes())
        self.assertEqual(app.importiere(self.db, pfad, "buchen"), (0, 0))


class KommandoTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ordner = Path(temp.name)
        self.ziel = self.ordner / "lieferungen.sqlite3"

    def start(self, *args):
        return subprocess.run(
            [sys.executable, "-X", "utf8", str(ROOT / "lieferabgleich.py"), *map(str, args)],
            cwd=self.ordner, text=True, encoding="utf-8", capture_output=True,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"}, check=False, timeout=10,
        )

    def test_demo_aus_fremdem_arbeitsverzeichnis(self):
        lauf = self.start("demo")
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        self.assertEqual(lauf.stdout, (app.BEISPIELE / "erwartet.txt").read_text(encoding="utf-8"))
        self.assertEqual(list(self.ordner.iterdir()), [])

    def test_cli_datei_wiederaufnahme_und_fehlermeldung(self):
        for befehl, datei in [("bestellen", BESTELLUNGEN), ("buchen", LIEFERUNGEN)]:
            lauf = self.start(befehl, self.ziel, datei)
            self.assertEqual(lauf.returncode, 0, lauf.stderr)
        erneut = self.start("buchen", self.ziel, LIEFERUNGEN)
        self.assertEqual(erneut.returncode, 0)
        self.assertIn("0 neu, 3 unverändert", erneut.stdout)
        vorher = self.start("bericht", self.ziel)
        self.assertEqual(vorher.returncode, 0, vorher.stderr)
        self.assertIn("B-100;CLIP-1;8;5;3", vorher.stdout)
        fehler = self.start("buchen", self.ziel, app.BEISPIELE / "lieferungen_fehlerhaft.csv")
        self.assertEqual(fehler.returncode, 1)
        self.assertEqual(fehler.stdout, "")
        self.assertIn("Zeile 3", fehler.stderr)
        self.assertEqual(self.start("bericht", self.ziel).stdout, vorher.stdout)

    def test_bericht_legt_keine_fehlende_datenbank_an(self):
        lauf = self.start("bericht", self.ziel)
        self.assertEqual(lauf.returncode, 2)
        self.assertEqual(lauf.stdout, "")
        self.assertFalse(self.ziel.exists())

    def test_fehlende_datei_oder_falsche_kodierung(self):
        eingabe = self.ordner / "eingabe.csv"
        self.assertEqual(self.start("bestellen", self.ziel, eingabe).returncode, 2)
        eingabe.write_bytes(b"auftrag;artikel;menge\nB;\xff;1\n")
        lauf = self.start("bestellen", self.ziel, eingabe)
        self.assertEqual(lauf.returncode, 2)
        self.assertIn("Datei- oder Datenbankfehler", lauf.stderr)
