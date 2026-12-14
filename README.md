# ArchiveGuard P1 · Lokaler Video-Backup-Check

Ein kleiner, lauffähiger Kommandozeilen-Pilot nach dem P0-Funktionsnachweis. Prüft genau **eine ausgewählte MP4- oder MOV-Datei** vollständig auf Decodierbarkeit und sucht bei einem nicht bestätigten Ergebnis gleichnamige Kopien am **identischen relativen Pfad** in explizit ausgewählten Backup-Verzeichnissen. Das Ergebnis ist ein JSON-Bericht. Keine Änderung, Wiederherstellung, Cloud-Datenbank oder grafische Oberfläche. Ein Ordnerscan ist noch nicht implementiert.

## In 30 Sekunden ausprobieren

Voraussetzungen: Python 3 (3.10+), vorhandenes FFmpeg im PATH, POSIX-System mit `O_NOFOLLOW` und `/dev/fd`. Getestet: Linux, Python 3.12.16, FFmpeg 7.1.6. Auf dem MacBook M4 wurde der Pilot noch nicht ausgeführt; insbesondere die FFmpeg-Dateideskriptor-Übergabe muss dort geprüft werden.

ZIP entpacken und im Ordner ausführen:

```bash
python3 demo.py
python3 -m unittest -v test_archiveguard
```

Die Demo erzeugt ausschließlich temporäre künstliche MP4-Dateien, prüft sie und entfernt sie anschließend. Zwei beschädigte Dateien werden abgelehnt; das intakte ältere Backup wird als Kandidat ausgewiesen. Kein Zugriff auf deine eigenen Medien. Der Bericht aus dem Testlauf liegt als `example-report.json` bei.

## Eigene Datei prüfen

Beispiel mit fiktiven Verzeichnissen; diese Befehle wurden nicht gegen echte persönliche Archive ausgeführt:

```bash
python3 archiveguard.py \
  --current "/Volumes/Media/Archiv" \
  --backup "/Volumes/Backup-neu/Archiv" \
  --backup "/Volumes/Backup-alt/Archiv" \
  --relative "Familie/clip.mp4" \
  --timeout 120
```

Die Wurzelverzeichnisse müssen tatsächlich vorhanden sein. Ergänze weitere Sicherungen mit `--backup`. Der Befehl erzeugt ausschließlich einen JSON-Bericht auf stdout. Wenn du ihn freiwillig in eine neue Datei außerhalb deiner Medienverzeichnisse schreiben willst, leite stdout auf eine neue Datei um, z. B. `> archiveguard-report.json`. Escape-Zeichen, Globs, absolute relative Pfade und Traversal sind nicht erlaubt. Symlink-Pfade (auch in der Wurzel) werden nicht verfolgt.

## Ergebnis lesen

| Status | Bedeutung |
|---|---|
| decodable | FFmpeg konnte die zugeordneten Video- und Audiostreams verarbeiten; mindestens ein Videoframe wurde erzeugt. |
| decode_failed | Prüfung scheiterte oder kein nicht-angehängter Videostream wurde decodiert. Kann auch durch Codec, Verschlüsselung oder inkompatible Datei entstehen. |
| missing | Pfad fehlt. |
| unsafe_path / not_regular | Symlink/ungeeigneter Pfad bzw. kein regulärer Dateityp; nicht geöffnet bzw. nicht decodiert. |
| unreadable / timeout / changed / tool_error | Keine belastbare Aussage; nicht als gesichert beschädigt oder lesbar zählen. |
| unsupported_extension | Nicht im Pilotumfang. |

Wenn die Hauptdatei decodierbar ist, werden Backups nicht zusätzlich gelesen. Ansonsten enthält `candidates` die decodierbaren gleichpfadigen Sicherungen nach beobachtetem Änderungszeitpunkt sortiert. **Das beweist weder Dateigleichheit mit dem verlorenen Original noch visuelle Fehlerfreiheit, Vollständigkeit oder tatsächliche Wiederherstellbarkeit.** Vergleiche Metadaten und Inhalt selbst, bevor du regulär eine Kopie wiederherstellst. Ein erfolgreich erstellter Bericht hat Exitcode 0, auch wenn Dateien nicht decodierbar waren; die JSON-Statuswerte sind maßgeblich.

## Sicherheitsgrenzen

- Pfadkomponenten werden mit no-follow-Verzeichnisdeskriptoren geöffnet. Reguläre Dateien werden dem Decoder über einen festgehaltenen Deskriptor übergeben; ein nachträglicher Austausch des Pfads wird geprüft.
- FFmpeg wird ohne Shell und stdin aufgerufen. Erzwingt MOV/MP4-Demuxer, nur file-Protokoll, keine extern referenzierten Tracks oder absoluten Referenzpfade. Dies ist keine vollständige Sandbox für bösartige Medien oder Beweis der Sicherheit von FFmpeg. Benutze ein gepflegtes FFmpeg und vertraute lokale Datenträger.
- Keine Schreibzugriffe auf die Medien oder Sicherungen, kein automatisches Wiederherstellen. Lesen kann systembedingt Zugriffszeiten verändern oder auf ausgelagerten/cloud-synchronisierten Dateien Download auslösen; führe nur gegen lokale, freigegebene Ordner aus.
- Dateigröße, Inode, mtime und ctime werden vor/nach der Prüfung verglichen; dies ist keine atomare Snapshot-Garantie. Keine automatische Identitätszuordnung per Dateiname jenseits des relativen Pfads.
- Timeout gilt pro Decoderlauf, nicht für eventuell blockierende Dateisystemzugriffe; große Filme können länger dauern.
- Getestet wurden 19 gezielte synthetische Fälle unter Linux, inklusive MP4/MOV, defekte und fehlende Kopien, kein Video, Alternativreihenfolge, Symlinks, FIFO, Pfadtraversal sowie simulierte Änderungen/Timeouts. Die Prüfdaten blieben in den Integritätstests unverändert. Mac und reale Archive noch nicht geprüft.

## Nächster enger Ausbau

Rekursiver Ordnerscan mit Ergebnisdatei, Fortschrittsanzeige und Abbruch, danach JPEG/PNG. Kein automatisches Kopieren/Überschreiben im MVP.
