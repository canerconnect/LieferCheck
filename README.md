# LieferCheck

Teillieferungen mit Python und SQLite abgleichen.

Ein Versandlager erwartet acht Packungen Klammern. Zwei Teillieferungen bringen erst zwei und dann drei Packungen. Das Programm zeigt die drei noch offenen Packungen und erkennt, wenn dieselbe Lieferdatei erneut eingelesen wird. Alle Belege, Artikel und Bestellungen in diesem Projekt sind frei erfunden.

## Bestellungen und Teillieferungen verknüpfen

Die [vorherige Arbeitsprobe zur Produktdatenprüfung](https://github.com/canerconnect/DatenAudit/tree/main/produktdaten) prüft einzelne CSV-Zeilen und erkennt doppelte Artikelnummern in einer Datei. Hier wird die Prüfung über mehrere Dateien und Programmstarts hinweg fortgesetzt. SQLite verbindet jede Lieferung über Auftrag und Artikel mit genau einer Bestellposition. Ein `LEFT JOIN` im Bericht zeigt auch Artikel, für die noch keine Lieferung eingetroffen ist.

Eine Lieferdatei gilt als vollständig gebucht, wenn jede ihrer Zeilen passt. Ein identischer Beleg zählt nur einmal. Meldet eine spätere Zeile mehr Stück als noch offen sind, nimmt eine Transaktion alle neuen Buchungen dieser Datei zurück. Die Tests machen beide Regeln nachvollziehbar.

## Starten und testen

Voraussetzung ist Python 3.12 oder 3.13 mit dem Standardmodul `sqlite3`. Der Interpreter führt den Quelltext direkt aus. Öffne im Hauptverzeichnis eine Konsole und starte die Demo und die Tests.

```sh
python lieferabgleich.py demo
python -m unittest discover -s tests -v
```

Die Demo nutzt eine Datenbank im Arbeitsspeicher. Die automatisierten Tests prüfen auch Aufrufe aus einem anderen Arbeitsverzeichnis und das erneute Öffnen einer Datenbankdatei. GitHub Actions führt die Tests unter Python 3.12 und 3.13 aus und vergleicht die Demo mit der mitgelieferten Erwartung.

### Ausgabe der Demo

```text
Bestellpositionen: 3 neu, 0 unverändert.
Wareneingänge: 3 neu, 0 unverändert.
Auftrag;Artikel;Bestellt;Geliefert;Offen
B-100;CLIP-1;8;5;3
B-100;MAPPE-2;4;4;0
B-200;CLIP-1;6;0;6
```

`CLIP-1` kommt in zwei Aufträgen vor. Die fünf gelieferten Stück gehören zu `B-100`. In `B-200` bleiben alle sechs offen.

## Mit einer eigenen Datenbank arbeiten

Die folgenden Befehle legen beim ersten Import `lager.sqlite3` im aktuellen Verzeichnis an.

```sh
python lieferabgleich.py bestellen lager.sqlite3 beispiele/bestellungen.csv
python lieferabgleich.py buchen lager.sqlite3 beispiele/lieferungen.csv
python lieferabgleich.py bericht lager.sqlite3
python lieferabgleich.py buchen lager.sqlite3 beispiele/lieferungen.csv
```

Beim zweiten Einlesen der Lieferungen erscheint `Wareneingänge: 0 neu, 3 unverändert.`. Eine Lieferung wird über ihre Beleg-ID erkannt. Wenn Auftrag, Artikel oder Menge eines bereits verbuchten Belegs abweichen, meldet das Programm einen Konflikt. Dasselbe gilt für eine geänderte Menge einer bestehenden Bestellposition.

Probiere im selben Verzeichnis anschließend die absichtlich fehlerhafte Beispieldatei aus.

```sh
python lieferabgleich.py buchen lager.sqlite3 beispiele/lieferungen_fehlerhaft.csv
python lieferabgleich.py bericht lager.sqlite3
```

Die erste Zeile nach dem Kopf meldet ein weiteres Stück. Die nächste beansprucht drei Stück, obwohl jetzt nur zwei offen wären. Der Import meldet den Fehler in Zeile 3 und endet mit Code 1. Im anschließenden Bericht stehen für `B-100/CLIP-1` weiter fünf gelieferte und drei offene Stück.

### Eingabeformat

Beide Dateien verwenden UTF-8 und Semikolon als Trennzeichen. Der Import akzeptiert auch UTF-8 mit BOM. Die Spaltenfolge steht in den Beispieldateien.

| Datei | Spalten | Regel |
| --- | --- | --- |
| Bestellungen | `auftrag`, `artikel`, `menge` | Auftrag und Artikel bilden gemeinsam den Schlüssel. |
| Lieferungen | `beleg`, `auftrag`, `artikel`, `menge` | Jede Beleg-ID bezeichnet genau eine Lieferposition. |

Kennungen beginnen mit einem Großbuchstaben von A bis Z oder einer Ziffer. Danach sind auch Bindestriche erlaubt, insgesamt bis zu 40 Zeichen. Mengen sind ganze Stückzahlen von 1 bis 1.000.000 mit höchstens sieben Ziffern. Äußere Leerzeichen werden entfernt. Eine Datei mit Kopfzeile allein ist ein gültiger leerer Import. Der Rückgabecode ist 0 bei Erfolg, 1 bei Format- oder Buchungsfehlern und 2 bei Aufruf-, Datei- oder Datenbankfehlern.

## Zum Selbermachen

Ergänze `--nur-offene` beim Befehl `bericht`. Schreibe zuerst einen Test mit den mitgelieferten Daten. Mit dem Schalter sollen genau die zwei Zeilen für `CLIP-1` erscheinen. Der abgeschlossene Posten `MAPPE-2` entfällt, die Kopfzeile bleibt erhalten. Der Aufruf ohne Schalter soll weiterhin alle drei Positionen zeigen.

## Entstehung

Die Ausgangsversion dieses Lernprojekts einschließlich Quelltext, Beispieldaten, Anleitung und Tests wurde mit KI erstellt. Eigene Erweiterungen lassen sich mit einem Test und einem separaten Commit dokumentieren.

<!-- portfolio-week: 2026-W49 -->
