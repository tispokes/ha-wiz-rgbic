# WiZ Fairy Lights – 8-Segment Shifting Color Loop · Version 1.1.0

> **Beispielwerte:** `abc123` und `ABC123` sind fiktive Kennungen. Ersetze alle Entitäts-IDs durch die deiner eigenen Installation. Zur [Installation per Repository-Link](README.md).

Eine eigenständige Custom-Integration für Home Assistant. Die WiZ Fairy Lights bekommen eine zusätzliche Lichtentität mit Colorloop, eine Moduswahl für Segment 1 und sechs Regler. Die offizielle WiZ-Integration bleibt installiert und unverändert.

**Vor dem Start:** Die Einrichtung liest nur den Lampenstatus. Erst der Start des Verlaufs oder das Setzen statischer Farben **überschreibt den Inhalt von Slot 256**. Es gibt keine Auswahl für andere Slots. Wenn du die bisherige Belegung brauchst, notiere sie vorher. Die Segmentfarben lassen sich nicht verlässlich aus der Lampe zurücklesen.

## Update von Version 1.0.0

1. Halte den Verlauf an und sichere deinen HA-Konfigurationsordner. Den bisherigen Integrationseintrag **nicht löschen**.
2. Entpacke die neue Version. Kopiere `custom_components/wiz_segments` aus dem entpackten Quellcode-Archiv über `/config/custom_components/wiz_segments/`. Überschreibe die vorhandenen Dateien und übernimm die neuen Dateien, insbesondere `appearance.py` und `select.py`. Falls du zusätzliche Bibliotheksprofile installiert hast, behalte ihre Unterordner in `_vendor`.
3. Starte Home Assistant vollständig neu. Die bestehende IP, Segmentzahl und Bibliotheksauswahl bleiben erhalten. Alte Einträge beginnen mit dem voreingestellten Weiß (255 und 10) sowie 100 % auf allen drei Helligkeitsreglern. Es wird kein Verlauf automatisch gestartet.
4. **Einstellungen → Geräte & Dienste → WiZ Fairy Lights – 8-Segment Shifting Color Loop → Konfigurieren**: Hier findest du die Moduswahl, den RGB-Farbwähler, die drei Helligkeiten und beide Weißkanäle. Auf der Geräteseite stehen Modus und Helligkeiten auch als eigene Entitäten bereit. Die vorhandene Lichtentität hat jetzt einen Gesamtdimmer.

Du kannst direkt zu Abschnitt 3 springen. Bei einer Neuinstallation folge Abschnitt 1.

## 1. Manuell installieren

Zielplattform: Home Assistant Core ab 2025.11. Dieser Abschnitt beschreibt die manuelle Installation. Für Marketplace und HACS siehe die [Projektseite](README.md). Der LAN-Zugriff auf die Lampe muss funktionieren.

1. **Andere Sender stoppen.** Halte Skripte oder Automationen an, die gleichzeitig Farben setzen. Die offizielle WiZ-Integration kann installiert bleiben.
2. Erstelle ein Home-Assistant-Backup. Entpacke das ZIP auf deinem Rechner.
3. Kopiere **nur** den vollständigen Ordner `custom_components/wiz_segments` aus dem entpackten Quellcode-Archiv in den Unterordner `custom_components` deines HA-Konfigurationsverzeichnisses. Lege `custom_components` bei Bedarf neben `configuration.yaml` an. Bei HA OS lautet der Zielpfad normalerweise `/config/custom_components/wiz_segments/`. Bei einem Container ist das der entsprechend eingebundene Konfigurationsordner. **Kein** zweites `custom_components` darunter anlegen.
4. Prüfe die Struktur. Die Unterordner `_vendor` und `translations` müssen mitkopiert werden. `tools`, `tests` und `beispiele` gehören nicht nach `custom_components`.

   ```text
   /config/
   |-- configuration.yaml
   `-- custom_components/
       `-- wiz_segments/
           |-- manifest.json
           |-- __init__.py
           |-- config_flow.py
           |-- light.py
           |-- number.py
           |-- ...
           |-- translations/
           `-- _vendor/
               `-- pywizlight_e28c34b2e2ee9b625c1d6384d45030c124c5a1f1/
                   |-- profile.json
                   |-- LICENSE
                   |-- bulb.py
                   `-- ...
   ```

5. **Home Assistant vollständig neu starten.** YAML neu laden allein reicht nicht. Es ist kein Eintrag in `configuration.yaml` nötig.
6. Öffne **Einstellungen → Geräte & Dienste → Integration hinzufügen**. Suche **WiZ Fairy Lights – 8-Segment Shifting Color Loop**, nicht den normalen Eintrag **WiZ**. Trage ein:

   | Feld | Beispiel für die 20-m-Lichterkette |
   |---|---|
   | IP-Adresse | Aktuelle lokale IPv4-Adresse der eigenen WiZ-Leuchte |
   | Anzahl der Segmente | `8` |
   | pywizlight-Profil | `PR #220 · e28c34b2e2ee · davkutalek/pywizlight` |

7. Bestätige die Einrichtung. Der Eintrag heißt beispielsweise **WiZ RGBIC ABC123**. Die MAC-Adresse wird lokal gelesen, nicht aus einem Beispiel übernommen. Die Lampen-IP lässt sich später im Menü des Eintrags über **Neu konfigurieren** ändern. Dabei muss dieselbe MAC-Adresse antworten.

## 2. Erster Test

Verwende für die folgenden Aktionen das **neue** Licht. Beispiel-ID: `light.wiz_rgbic_abc123`. Prüfe die tatsächliche Entitäts-ID auf der Geräteseite, denn HA kann einen anderen Namen oder eine Nummer vergeben. `light.wiz_rgbw_tunable_abc123` gehört zur bisherigen WiZ-Integration und ist **nicht** das Ziel der Segmentaktionen.

Unter **Entwicklerwerkzeuge → Aktionen** kannst du das neue Licht auswählen oder diesen Aufruf im YAML-Modus einfügen und ausführen:

```yaml
action: wiz_segments.start_gradient
target:
  entity_id: light.wiz_rgbic_abc123
data:
  speed: 10
  spacing: 15
  interval: 0.5
```

- **Erwartet mit den Standardwerten:** Segment 1 bleibt im kalibrierten Weiß. Rot beginnt bei Segment 2, wandert zum höheren Segmentindex und erreicht bei den Vorgaben nach etwa 4,5 Sekunden Segment 8. Ein voller Farbumlauf dauert bei ungestörter Kommunikation etwa 18 Sekunden.
- **Anhalten:** Führe `wiz_segments.stop_gradient` mit dem neuen Licht als Ziel aus. Die Bewegung endet, ohne dass die Lampe ausgeschaltet oder eine andere Szene gesetzt wird.
- **Ausschalten:** Führe `light.turn_off` mit dem neuen Licht als Ziel aus. Das beendet zuerst die Schleife und schaltet dann die Lampe aus.

Im Ordner `beispiele` sind die Dateien 01 bis 04 und 06 bis 09 einzelne Aufrufe für die Entwicklerwerkzeuge. `05_dashboard.yaml` ist eine optionale manuelle Dashboard-Karte. Passe alle Entitäts-IDs an. Die tatsächlichen Namen können je nach Sprache, HA-Version und bereits vorhandenen Entitäten abweichen.

## 3. Segment 1 und Helligkeit einstellen

### Was soll vorne leuchten?

Auf der Geräteseite kannst du **Segment 1** jederzeit umstellen. Es gibt drei Modi:

| Anzeige | `first_mode` | Ergebnis |
|---|---|---|
| Kalibriertes Weiß | `white` | Segment 1 bleibt weiß. Unter **Konfigurieren** sind Weißkanal 1 und 2 von 0 bis 255 einstellbar. Die voreingestellten Werte sind **255** und **10**. |
| Eigene Farbe | `rgb` | Wähle unter **Konfigurieren** eine RGB-Farbe und den Modus **Eigene Farbe**. Beide Weißkanäle werden für diese Ausgabe auf null gesetzt. Deine Weißkalibrierung bleibt gespeichert. |
| Im Verlauf | `gradient` | Alle acht Segmente nehmen am Regenbogen teil. Beim Start beginnt Rot auf Segment 1. Beim Umschalten während der Bewegung läuft der Rest ohne Phasensprung weiter. |

Der letzte RGB-Wert und die beiden Weißkanäle werden getrennt gespeichert. Beim Zurückwechseln brauchst du die Farbe nicht neu einzustellen. Soll der erste Abschnitt ganz dunkel sein, setze **Helligkeit Segment 1** auf 0 %.

### Getrennt oder zusammen dimmen

| Regler | Aktionsfeld | Bereich | Gilt für |
|---|---|---|---|
| Helligkeit Segment 1 | `first_brightness` | 0–100 % | Nur Segment 1, auch im mitlaufenden Modus |
| Helligkeit ab Segment 2 | `rest_brightness` | 0–100 % | Alle Segmente ab Nummer 2, im Beispiel also 2 bis 8 |
| Gesamthelligkeit | `master_brightness` | 1–100 % | Beide Gruppen proportional. Entspricht auch dem normalen Helligkeitsregler der neuen Lichtentität. |

**Beispiel:** Stellst du Segment 1 auf 60 %, den Rest auf 100 % und die Gesamthelligkeit auf 50 %, gehen 30 % an Segment 1 und 50 % an den Rest. Drehst du die Gesamthelligkeit wieder auf 100 %, sind es wieder 60 % und 100 %. Die Integration rundet erst bei der Ausgabe auf ganze Prozent. Die beiden Gruppenwerte ändern sich beim Dimmen nicht.

0 % auf einem Gruppenregler setzt dessen Segmenthelligkeit im gesendeten Paket auf null. Das ist kein Ausschaltbefehl. Wie die Firmware sehr kleine Werte darstellt, muss die echte Lichterkette zeigen. Um die ganze Lampe auszuschalten und die Animation anzuhalten, nutze **Licht aus** bzw. `light.turn_off`. Der letzte Gesamtdimmerwert bleibt erhalten.

### Farbe und Helligkeit in einer Aktion setzen

Unter **Entwicklerwerkzeuge → Aktionen → WiZ Fairy Lights – 8-Segment Shifting Color Loop: Farbe und Helligkeit einstellen** kannst du zum Beispiel vorn ein festes Orange und den Rest in halber Helligkeit einstellen. In der Oberfläche gibt es dafür einen Farbwähler. In YAML sieht der Aufruf so aus:

```yaml
action: wiz_segments.set_appearance
target:
  entity_id: light.wiz_rgbic_abc123
data:
  first_mode: rgb
  first_rgb: [255, 96, 0]
  first_brightness: 60
  rest_brightness: 100
  master_brightness: 50
```

- Beim **laufenden Verlauf** werden Änderungen mit dem nächsten Bild wirksam. Die Bewegung startet nicht von vorne.
- Ein zuvor von dieser Integration gezeigtes **Standbild** oder ein angehaltener Verlauf wird einmal neu ausgegeben und bleibt stehen. Vor dem Senden prüft die Integration den Schaltzustand und einen gemeldeten Szenenwechsel.
- Bei **ausgeschalteter Lampe**, nach einem Neustart ohne eigenes Bild oder nach einem erkannten Wechsel in eine fremde Szene werden die Werte nur gespeichert. Starte dann bei Bedarf den Verlauf oder sende ein neues Standbild. Die Integration errät keine Segmentfarben.
- **Speicherung:** Die Einstellung gilt je Lampe und bleibt nach einem Neustart erhalten. Die Animation selbst startet nach einem Neustart, Profilwechsel oder einer geänderten Segmentzahl nicht automatisch. Die Lichtattribute `effective_first_pct` und `effective_rest_pct` zeigen die berechneten Sollwerte, keine Messwerte.

Bei `set_appearance`, `start_gradient` und `set_segments` sind `first_mode`, `first_rgb` und die drei Helligkeiten optional. Ohne expliziten Modus wählt die Angabe von `first_rgb` automatisch `rgb`. `set_appearance` kann zusätzlich `white_1` und `white_2` setzen; ohne Modus oder RGB-Angabe wird dabei `white` ausgewählt. Im Konfigurationsdialog gilt immer der sichtbar gewählte Modus. Für die ursprüngliche Weißkalibrierung und volle Helligkeit gibt es `beispiele/08_kalibriertes_weiss.yaml`.

### Verlauf bedienen

| Bedienung | Wirkung |
|---|---|
| Neues Licht einschalten oder Effekt `colorloop` wählen | Startet den Verlauf. Wenn er schon läuft, entsteht kein zweiter Task. |
| `wiz_segments.start_gradient` | Start wie oben. Optional lassen sich Tempo, Farbe und Helligkeit mitgeben. Ohne Felder gelten die aktuellen Werte. |
| Effekt `off` oder `wiz_segments.stop_gradient` | Nur die Bewegung anhalten. Der Schaltzustand bleibt erhalten. |
| `wiz_segments.set_segments` | Verlauf beenden, einschalten und die statischen Farben zeigen. |
| Neues Licht ausschalten | Verlauf beenden, dann die Lampe ausschalten. |

Die bisherigen drei Regler bleiben erhalten:

| Regler | Feld | Vorgabe | Bereich und Wirkung |
|---|---|---|---|
| Geschwindigkeit | `speed` | 10 | 1 bis 60 Grad pro Bild. Der Wert wird abgezogen, die Vorgabe ergibt also −10° pro Bild. Größer bedeutet schneller. |
| Farbabstand | `spacing` | 15 | 1 bis 120 Grad zwischen benachbarten farbigen Segmenten. |
| Bildintervall | `interval` | 0,5 s | 0,25 bis 5 s in 0,05-s-Schritten. Kleiner bedeutet häufigere Pakete. In YAML Dezimalpunkt verwenden. |

### Statische Farben

Die Liste `colors` richtet sich nach dem Modus. Jeder Eintrag enthält drei ganze Zahlen von 0 bis 255. Identische Nachbarn bleiben getrennt. Ungültige Listen stoppen keinen laufenden Verlauf.

- **Weiß oder eigene Farbe:** genau sieben RGB-Tripel für die Segmente 2 bis 8. Das Beispiel unten setzt `first_mode` ausdrücklich, damit es unabhängig vom vorherigen Modus funktioniert.
- **Im Verlauf:** genau acht RGB-Tripel für die Segmente 1 bis 8. Trotz des Modusnamens bleibt ein statischer Aufruf ein Standbild. Siehe `beispiele/09_statisch_alle.yaml`.
- Wechselst du bei einem Standbild von sieben auf acht freie Farben, übernimmt Segment 1 zunächst die Farbe von Segment 2. Hattest du dagegen schon acht Farben geschickt, bleibt die erste Farbe unter dem Weiß oder der Fixfarbe gespeichert, solange das Bild im Speicher ist.

```yaml
action: wiz_segments.set_segments
target:
  entity_id: light.wiz_rgbic_abc123
data:
  first_mode: white
  colors:
    - [255, 0, 0]     # 2
    - [255, 96, 0]    # 3
    - [255, 200, 0]   # 4
    - [0, 255, 0]     # 5
    - [0, 210, 255]   # 6
    - [0, 0, 255]     # 7
    - [180, 0, 255]   # 8
```

### Was die Integration sendet

- Lokaler Unicast über UDP-Port 38899, ohne zusätzlichen Push-Listener. Kein Zugriff auf die WiZ-Cloud. Die Einrichtung verwendet `getSystemConfig` und `getPilot`. Die Segmentzahl wird manuell festgelegt und nie durch ein eventuell fehlendes `swHead` überschrieben. Die Integration unterstützt 2 bis 12 Segmente, einen Schritt pro Segment.
- Die private Bibliothek erzeugt die Nachricht mit `SegmentStep(rgb=..., brightness=...)` und `PilotBuilder(segments=...).set_pilot_message(state=True)`. Der Adapter setzt `sceneId` auf **256**, ergänzt die erkannte MAC-Adresse und trägt nur im Weißmodus die zwei Weißkanäle in den ersten Schritt ein. In der Grundeinstellung ist das unverändert `[0, 0, 0, 0, 255, 10, 0, 100, 0, 0, 0, 0, 1]`. Helligkeit steht bei jedem Segment an Index 7. Jeder Vektor hat 13 Werte, `modifier` ist 100 und `support` ist 17. Unmittelbar vor `await light.send(...)` prüft der Adapter Slot, Vektoren und Sollhelligkeiten erneut. Ausschalten ist ein separater Befehl ohne Szenenwechsel.
- Home Assistant berechnet die Farben fortlaufend. Nur der bewusste Start und ein statischer Farbaufruf setzen `state: true`. Vor jedem Folgebild liest HA den Schaltzustand; Folgepakete enthalten keinen erneuten Einschaltbefehl. Meldet die Lampe `aus`, endet der Verlauf. Nach einer bestätigten Rückmeldung von Slot 256 beendet ein gemeldeter Wechsel in einen anderen Modus ebenfalls den Verlauf. Im Leerlauf wird der Status regulär alle 15 Sekunden gelesen.
- WiZ-App und offizielle Integration steuern dieselbe Hardware. Halte den Verlauf vor anderen Farbbefehlen an. Meldet die Firmware keinen verwertbaren Szenenwechsel, ist eine anderweitige Farbänderung nicht sicher zu erkennen. Die Segmententität zeigt keine erfundenen Ist-Farben. Ein in der Lampe dauerhaft gespeicherter Colorloop wird weder vorausgesetzt noch eingerichtet.

## 4. Einen anderen PR oder Branch verwenden

**Dieser Abschnitt ist für die Erstinstallation nicht nötig.** Unter **Einstellungen → Geräte & Dienste → WiZ Fairy Lights – 8-Segment Shifting Color Loop → Konfigurieren** kannst du pro Lampe Anzahl und lokal vorhandenes Profil auswählen. Jedes Profil ist ein bestimmter Commit. Es gibt kein automatisches Nachladen beim Start oder beim Öffnen der Liste.

Neue Profile bereitest du auf einem Rechner mit Python ab 3.11 und Zugriff auf die öffentliche GitHub-API vor. Der Rechner muss nicht Home Assistant sein. Öffne ein Terminal im entpackten Projektordner. Die Beispiele zeigen die drei unterstützten Quelltypen. Für andere Stände passe die Nummer, den Repository-Namen, den Branch oder die Commit-ID an.

```bash
python3 tools/prepare_profile.py --pr 220
python3 tools/prepare_profile.py --repo davkutalek/pywizlight --branch rgbic-segments
python3 tools/prepare_profile.py --repo davkutalek/pywizlight --commit e28c34b2e2ee9b625c1d6384d45030c124c5a1f1
```

1. Wähle **einen** Aufruf. Bei `--pr` ist das Basisprojekt ohne weitere Angaben `sbidy/pywizlight`. Das Werkzeug zeigt Quelle und vollständige Commit-ID an. Ohne `--expect` schreibt es nichts.
2. **Prüfe den Code und vertraue nur bekannten Quellen.** Ein Profil läuft nach Auswahl als Python-Code mit den Rechten von HA. Prüfsummen erkennen Änderungen, sind aber keine Sicherheitsprüfung des Codes. Wiederhole den ersten Aufruf mit dem genau angezeigten Zusatz `--expect` und der vollständigen geprüften ID. Hat sich der Branch inzwischen bewegt, bricht das Werkzeug ab. Ein schon vorhandener Commit wird nicht überschrieben. Der mitgelieferte Commit muss nicht neu erzeugt werden.
3. Das Werkzeug prüft den Quellstand gegen die Git-Blob-IDs, die Syntax und die für diesen Adapter erforderliche Schnittstelle. Es legt das neue Verzeichnis `pywizlight_<Commit-ID>` unter `custom_components/wiz_segments/_vendor` an. **Kopiere nur diesen neuen Unterordner** vollständig in den entsprechenden `_vendor`-Ordner in HA. Behalte den mitgelieferten Stand für den Rückweg. Starte HA neu.
4. Öffne **Konfigurieren**, wähle das hinzugefügte Profil und speichere. Die Integration prüft die API durch den Aufbau einer Testnachricht **ohne Senden** und lädt den Eintrag beim Profilwechsel neu. Prüfe die Lichtattribute `pywizlight_profile` und `pywizlight_commit` unter **Entwicklerwerkzeuge → Zustände**. Starte den Verlauf erst danach neu.
5. **Zurückwechseln:** Wähle im selben Dialog wieder `PR #220` mit `e28c34b2e2ee`. Entferne ein zusätzliches Profil erst, wenn kein Eintrag es mehr benutzt.

Das Werkzeug ist kein universeller Paketmanager. Es erwartet die Modulstruktur dieser pywizlight-Laufzeit, eine MIT-Lizenz, Standardbibliotheksimporte und die Segment-API aus dem PR. Ein Branch ohne `SegmentStep`, `PilotBuilder(segments=...)`, `send` oder `async_close` ist kein passender Ersatz. HA erhält kein beliebiges URL-Feld und installiert keine anderen Pakete nach.

## 5. Wenn etwas nicht funktioniert

| Symptom | Nächster Schritt |
|---|---|
| Integration fehlt in der Suche | Prüfe den Pfad bis `wiz_segments/manifest.json`, starte HA neu und lade danach den Browser neu. Keine verschachtelten ZIP-Ordner. |
| Einrichtung scheitert | Prüfe die aktuelle IP, die lokale Kommunikation in der WiZ-App und die Erreichbarkeit vom **HA-System** aus. |
| Nur das erste Bild erscheint | Prüfe unter **Einstellungen → System → Protokolle** die Meldungen zu `wiz_segments`. Die Lampe muss `setPilot` bestätigen und `getPilot` mit gültigem Schaltzustand beantworten. Die Folgeframes ohne `state` sind auf echter Hardware noch zu bestätigen. Diese Fassung nutzt unsignierte lokale Anfragen; eine Signaturpflicht kann das Schreiben verhindern. |
| Farben springen oder werden ersetzt | Beende konkurrierende Skripte oder Automationen. Teste zuerst `03_statisch.yaml`, dann den Start. Prüfe, dass acht Segmente eingetragen sind. |
| Helligkeit oder Farbe ändert sich nicht | Prüfe den Modus, die Gruppenregler und die Gesamthelligkeit. Nach einem Neustart fehlt das letzte eigene Standbild. Führe einmal `start_gradient` oder `set_segments` aus. Prüfe die berechneten Prozentwerte in den Lichtattributen. |
| Licht vorübergehend nicht verfügbar | Bei ungültigem Status, Fehlern oder drei ausbleibenden Bestätigungen hintereinander während der Bewegung endet der Verlauf. Nach wiederhergestellter Verbindung startet er aus Sicherheitsgründen nicht selbsttätig. |
| Profil ist nicht ladbar | Kopiere den gesamten Profilordner unverändert neu. Prüfe die ausgewählte Commit-ID; wähle bei Bedarf das mitgelieferte Profil. |

**Deinstallation:** Verlauf anhalten, unter Geräte & Dienste den Eintrag von **WiZ Fairy Lights – 8-Segment Shifting Color Loop** entfernen, nur `custom_components/wiz_segments` löschen und HA neu starten. Die offizielle WiZ-Integration bleibt bestehen. Dies stellt eine frühere Belegung des Slots nicht wieder her.

## 6. Herkunft und Prüfumfang

- Quelle: [pywizlight, PR #220](https://github.com/sbidy/pywizlight/pull/220), `davkutalek/pywizlight`, Branch `rgbic-segments`, festgehaltener Commit `e28c34b2e2ee9b625c1d6384d45030c124c5a1f1`. Die wirksame Auswahl erfolgt über die Commit-ID, nicht über die Versionszeichenfolge `0.6.7`.
- Enthalten sind die 14 benötigten Python-Laufzeitmodule, die ursprüngliche MIT-Lizenz und `profile.json` mit Git-Blob-IDs der Originale und SHA-256-Werten der eingebetteten Dateien. Nicht enthalten ist das separate Kommandozeilenprogramm `cli.py`. Die private Kopie nutzt relative Paketimporte und die Slot-Konstante 256 mit angepasstem Kommentar. Die globale Installation von `pywizlight` wird weder ersetzt noch umgebogen. Siehe auch das [Manifest der offiziellen WiZ-Integration](https://raw.githubusercontent.com/home-assistant/core/dev/homeassistant/components/wiz/manifest.json).
- Die HA-Anbindung orientiert sich an den APIs für [Entitätsaktionen](https://contributors.home-assistant.io/blog/2025/09/25/entity-services-api-changes/) und [Optionsdialoge](https://contributors.home-assistant.io/core/integrations/options-flow/).
- Offline geprüft: Ein kompletter Umlauf wurde mit dem ursprünglichen Referenzverlauf verglichen. Alle 36 Bilder mit je acht Segmentvektoren stimmen überein. Zusätzlich geprüft wurden die drei Modi, beide Weißkanäle, die prozentuale Skalierung, Live-Wechsel, Standbilder und das Speichern der Optionen. Die Tests benutzen die echte private PR-Bibliothek bis zur Serialisierung, simulieren aber den UDP-Transport, die Lampenantworten und die Home-Assistant-Schnittstellen. Keine Inbetriebnahme an einer realen Lampe, kein laufender HA-Core und kein Live-Downloadtest des Zusatzwerkzeugs.

Die netzwerkfreien Tests lassen sich ab Python 3.11 **im entpackten Projektordner auf einem PC** wiederholen. Dabei wird keine echte Lampe angesprochen:

```bash
python3 -B -m unittest discover -s tests -v
```
