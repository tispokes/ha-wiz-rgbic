# WiZ Fairy Lights – 8-Segment Shifting Color Loop · Version 1.2.3

> **Beispielwerte:** `abc123` und `ABC123` sind fiktive Kennungen. Ersetze alle Entitäts-IDs durch die deiner eigenen Installation. Zur [Installation per Repository-Link](README.md).

**Segment 1 ist ein eigenes Licht.** Tippe im Dashboard auf **Segment 1**, um den normalen Lichtdialog mit Farbkreis zu öffnen. Die mitgelieferte Kachel zeigt die Helligkeit und den Farbtemperaturregler direkt an. Darunter kannst du Warmweiß und Kaltweiß einzeln einstellen. Währenddessen läuft der Verlauf auf den Segmenten 2 bis 8 weiter.

| Was willst du steuern? | Ziel auf dem Gerät WiZ RGBIC ABC123 | Beispiel-ID |
|---|---|---|
| Farbe, Weiß, Helligkeit oder Ein/Aus nur für Segment 1 | **Segment 1** | `light.wiz_rgbic_abc123_segment_1` |
| Verlauf, Standbild, Gesamtdimmer oder die ganze Kette | **Hauptlicht** | `light.wiz_rgbic_abc123` |
| Bisherige WiZ-Funktionen außerhalb dieser Integration | Offizielles WiZ-Licht | `light.wiz_rgbw_tunable_abc123` |

Wähle bei den normalen Lichtaktionen die jeweilige **Entität**, nicht pauschal das Gerät oder den Raum. Das Gerät enthält jetzt zwei Lichter. Die vier Aktionen `wiz_segments.*` richten sich nur an das Hauptlicht.

**Ausschließlich Slot 256.** Die Einrichtung und ein HA-Neustart lesen nur den Zustand. Start, Standbild und bewusstes Einschalten von Segment 1 aus dem ausgeschalteten Zustand schreiben ein vollständiges Bild in diesen Slot. Eine frühere Belegung kann dabei verloren gehen. Die Einzelfarben lassen sich nicht verlässlich auslesen. Die offizielle Integration und ihre Bibliothek bleiben unverändert.

## Update auf 1.2.3

Ab 1.2.3 sendet die Integration für ausgeschaltete Segmente auch auf allen Farb- und Weißkanälen null. Deine gespeicherten Farben und Helligkeiten bleiben erhalten. Die automatische Wiederverbindung aus 1.2.2 und die Dashboard-Karte bleiben unverändert. Nach dem Update einmal **Start** drücken.

1. Sichere die HA-Konfiguration. Halte den Verlauf an. Beende konkurrierende Sender, falls vorhanden. **Den bestehenden Integrationseintrag nicht löschen.**
2. Entpacke die ZIP-Datei und kopiere den kompletten Ordner `custom_components/wiz_segments` über `/config/custom_components/wiz_segments/`. Überschreibe die bisherigen Dateien, einschließlich `translations`. Behalte eventuelle eigene Profilordner in `_vendor`.
3. Starte Home Assistant **vollständig** neu. IP, Segmentzahl, Profil und bereits gespeicherte Farb- und Helligkeitswerte bleiben erhalten. Einträge ohne solche Werte beginnen mit den Weißkanälen 255 und 10 sowie 100 % Helligkeit. Kein automatischer Animationsstart.
4. Öffne **Einstellungen → Geräte & Dienste → WiZ Fairy Lights – 8-Segment Shifting Color Loop → WiZ RGBIC ABC123**. Prüfe die neuen Entitäten. Ersetze bei Bedarf die alte Dashboard-Karte durch `beispiele/05_dashboard.yaml`. Weiter mit [Abschnitt 2](#2-dashboard-einrichten).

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

## 2. Dashboard einrichten

**Ohne YAML:** Füge dem Dashboard eine Kachel für das Licht **Segment 1** hinzu. Wähle als Funktionen **Helligkeit** und **Farbtemperatur**. Füge bei Bedarf eine Entitätenkarte mit **Segment 1 Warmweiß** und **Segment 1 Kaltweiß** hinzu. Die beiden Regler findest du auch direkt auf der Geräteseite. Zum Starten des Verlaufs dient das Hauptlicht mit dem Effekt `colorloop`.

**Mit der fertigen Karte:**

1. Öffne `beispiele/05_dashboard.yaml` aus dem entpackten Quellcode-Archiv in einem Texteditor. Die Datei ist eine einzelne Karte, kein gesamtes Dashboard und kein Teil der `configuration.yaml`.
2. Vergleiche die Licht-, Zahlen- und Auswahl-IDs mit deiner Geräteseite. Ersetze abweichende IDs **überall** in der Karte. Namen können je nach Sprache, HA-Version und vorhandenen Entitäten abweichen. Die Vorlage verwendet bei den neuen Zahlen die Endungen `_segment_1_warm_white` und `_segment_1_cold_white`.
3. Im Dashboard: **Bearbeiten → Karte hinzufügen → Manuell**. Füge den kompletten Inhalt ein und speichere. Keine Zusatzkarten erforderlich.
4. Tippe auf **Start**. Tippe danach auf den **Namen Segment 1** oder auf **Farbkreis**. Wähle im normalen Lichtdialog das Farbsymbol. Das **Lampensymbol** auf der Kachel schaltet dagegen nur Segment 1 ein oder aus. Der Farbkreis gehört zum Lichtdialog und steht nicht dauerhaft offen.

| Bedienelement | Ergebnis |
|---|---|
| Helligkeit auf der Kachel | Nur Segment 1. Synchron mit der Zahl **Helligkeit Segment 1**. |
| Farbtemperatur auf der Kachel | Wechselt zu reinem Weiß und mischt beide Weißkanäle ohne RGB. |
| Warmweiß und Kaltweiß | Stellt die aktiven Kanalanteile von 0 bis 255 einzeln ein. Nach einer RGB-Auswahl mischst du damit Weiß zur Farbe. |
| **Mein Weiß** | Wählt reines Weiß mit den voreingestellten Rohwerten 255 und 10. Verändert weder die Helligkeit noch die Farben der anderen Segmente. |
| **Mitlaufen** | Nimmt Segment 1 in den bestehenden Verlauf auf. Startet selbst keine Bewegung. |
| **Start** / **Anhalten** / **Kette aus** | Startet den Verlauf, friert das Bild ein oder schaltet die gesamte Kette aus. |

### Wenn die Kette schon an oder ganz aus ist

- **Laufender Verlauf:** Die nächste reguläre Ausgabe übernimmt die Änderung. Die Segmente 2 bis 8 springen nicht zur Startfarbe zurück.
- **Eigenes Standbild oder Pause:** Neu gezeichnet wird das letzte lokal bestätigte Grundbild mit der neuen Einstellung. Die Bewegung bleibt aus.
- **Kette aus:** Bewusstes Einschalten des Lichts **Segment 1** aktiviert nur den ersten Abschnitt. HA sendet für alle übrigen Abschnitte Schwarz mit 0 % Helligkeit. Ihr gespeicherter Helligkeitswert bleibt für den nächsten Start erhalten. Im Modus **Im Verlauf** steht das erste Segment im Einzelbetrieb auf der Startfarbe Rot. Auch die nativen Lichtregler verwenden `light.turn_on` und können so das erste Segment einschalten.
- **Nur Segment 1 aus:** Die Integration sendet Schwarz mit 0 % Helligkeit. Sie behält die gewählte Farbe und stellt beim Einschalten die letzte positive Helligkeit wieder her. Das Hauptlicht bleibt an, auch wenn im Einzelbetrieb nun alles dunkel aussieht. Zum Ausschalten der gesamten Kette nutze **Kette aus**.
- **Kette an, Bild unbekannt:** Nach einem Neustart oder einem erkannten externen Szenenwechsel kann **Segment 1** den Status *Unbekannt* haben. Die Integration ersetzt dann keine fremden Farben durch geratene Werte. Wähle bewusst **Start** oder sende ein eigenes Standbild. Erst dann kann Segment 1 unabhängig geändert werden. Hat sich die Kette seit der letzten Anzeige ausgeschaltet, wird ein veralteter Farbbefehl nicht zum Einschaltbefehl.
- **Nur vorbereiten:** Die separaten Zahlenregler, die Moduswahl, der Optionsdialog und `wiz_segments.set_appearance` schalten die Kette nie ein. Ohne eigenes Bild speichern sie nur die Auswahl. Solange die Helligkeit von Segment 1 bei 0 % steht, wird eine neue Farbe nur für die nächste Nutzung gespeichert.

## 3. Farben und Helligkeit

### Warmweiß und Kaltweiß zuordnen

**Voreingestellt sind die WiZ-Rohwerte 255 an Index 4 und 10 an Index 5.** Nicht gesichert ist, welches LED-Weiß an welchem Index liegt. Die Integration nimmt zunächst **Index 4 warm / Index 5 kalt** an. Wirkt die Farbtemperatur umgekehrt, wähle unter **Einstellungen → Geräte & Dienste → WiZ Fairy Lights – 8-Segment Shifting Color Loop → Konfigurieren → Zuordnung der Weißkanäle** die andere Reihenfolge. Speichere und stelle die gewünschte Temperatur erneut ein. Der Tausch selbst ändert weder das gesendete Farbpaar noch die Kalibrierung.

Die Skala von **2.200 bis 6.500 K** ist eine **Näherung**, keine Messung an deiner Kette. Am warmen Ende wird nur Warmweiß, am kalten nur Kaltweiß angesteuert. Dazwischen mischt die Integration die Kanäle linear mit einer Gesamtsumme von 255. Die beiden Einzelregler dürfen dagegen unabhängig voneinander jeweils bis 255 reichen. Die Kelvin-Anzeige im Weißmodus ergibt sich dann aus dem Verhältnis. Sind beide Anteile null, gibt es keine sinnvolle Temperatur. Ein schwarzer Farbwert kann trotz positiver Helligkeit dunkel aussehen.

### Vier Modi für Segment 1

| Modus | `first_mode` | Funktionsweise |
|---|---|---|
| Weiß (Warm/Kalt) | `white` | Nur die beiden gespeicherten Weißwerte. Dein ursprüngliches Weiß erhältst du jederzeit mit **Mein Weiß**. |
| Eigene Farbe | `rgb` | Der Farbkreis setzt RGB. Die aktiven Weißregler stehen auf null. Die zuletzt gespeicherten Weißwerte bleiben bis zu einer neuen Mischung erhalten. |
| RGB + Weiß | `rgbww` | RGB und beide Weißanteile zugleich. Wähle erst die gewünschte Farbe, ziehe dann einen oder beide Weißregler hoch. Wählst du diesen Modus direkt, werden gespeicherte RGB- und Weißwerte kombiniert. |
| Im Verlauf | `gradient` | Alle Abschnitte folgen dem Verlauf bzw. der statischen Liste. Eine neue feste Farbe löst nur Segment 1 heraus. Ein Weißregler wechselt von hier zu reinem Weiß. |

Die nativen Lichtaktionen funktionieren auch in Automationen. Dieses Beispiel aus `beispiele/12_segment_1_rgbww.yaml` setzt Segment 1 auf Orange mit beiden Weißanteilen. Die [HA-Lichtplattform](https://contributors.home-assistant.io/core/entities/light/) erwartet bei `rgbww_color` **Rot, Grün, Blau, Kaltweiß, Warmweiß**. Diese Reihenfolge ist in HA immer gleich, unabhängig von der WiZ-Zuordnung.

```yaml
# Home Assistant channel order: red, green, blue, cold white, warm white (0 to 255 each).
action: light.turn_on
target:
  entity_id: light.wiz_rgbic_abc123_segment_1
data:
  rgbww_color: [255, 96, 0, 20, 120]
  brightness_pct: 60
```

Die restlichen nativen Beispiele: `10_segment_1_rgb.yaml` für reines RGB, `11_segment_1_weiss.yaml` für die Temperatur sowie `13_segment_1_aus.yaml` und `14_segment_1_ein.yaml` für getrenntes Schalten. Nutze in einem Aufruf nur eine der drei Farbangaben `rgb_color`, `rgbww_color` oder `color_temp_kelvin`. Die Helligkeit ist zusätzlich möglich.

### Getrennt oder zusammen dimmen

| Regler | Aktionsfeld | Bereich | Gilt für |
|---|---|---|---|
| Helligkeit Segment 1 | `first_brightness` | 0–100 % | Nur Segment 1, auch im mitlaufenden Modus |
| Helligkeit ab Segment 2 | `rest_brightness` | 0–100 % | Alle Segmente ab Nummer 2, im Beispiel also 2 bis 8 |
| Gesamthelligkeit | `master_brightness` | 1–100 % | Beide Gruppen proportional. Entspricht auch dem normalen Helligkeitsregler des Hauptlichts. |

**Beispiel:** Stellst du Segment 1 auf 60 %, den Rest auf 100 % und die Gesamthelligkeit auf 50 %, gehen 30 % an Segment 1 und 50 % an den Rest. Drehst du die Gesamthelligkeit wieder auf 100 %, sind es wieder 60 % und 100 %. Die Integration rundet erst bei der Ausgabe auf ganze Prozent. Die beiden Gruppenwerte ändern sich beim Dimmen nicht.

Bei **effektiv 0 %** sendet die Integration für jedes betroffene Segment null für Rot, Grün, Blau, beide Weißkanäle und die Helligkeit. Das gilt auch, wenn der Gesamtdimmer einen kleinen Wert auf 0 % abrundet. Die gespeicherten Einstellungen bleiben erhalten. Die Kette als Ganzes bleibt eingeschaltet. Um die ganze Lampe auszuschalten und die Animation anzuhalten, nutze **Kette aus** bzw. `light.turn_off` mit dem Hauptlicht als Ziel. Der letzte Gesamtdimmerwert bleibt erhalten.

### Mehrere Einstellungen auf einmal vorbereiten

Mit `wiz_segments.set_appearance` am **Hauptlicht** stellst du mehrere Werte in einem Schritt ein. Die separate Aktion schaltet die Lampe nicht ein. In **Entwicklerwerkzeuge → Aktionen** kannst du z. B. dieses YAML aus `06_eigene_farbe.yaml` verwenden:

```yaml
# Save only if the string is off. When active: 30% on segment 1 and 50% on the rest.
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

Bei `set_appearance`, `start_gradient` und `set_segments` sind `first_mode`, `first_rgb` und die drei Helligkeiten optional. Ohne expliziten Modus wählt `first_rgb` automatisch `rgb`. `set_appearance` kann zusätzlich `white_1` und `white_2` als **WiZ-Rohwerte** setzen. Ohne Modus und ohne RGB-Angabe wählen diese Felder `white`. Bei gewünschter Mischung gib `first_mode: rgbww` ausdrücklich an. Im Optionsdialog gilt der sichtbar gewählte Modus. Die Werte bleiben je Eintrag gespeichert. Anders als **Mein Weiß** setzt `08_kalibriertes_weiss.yaml` auch alle drei Helligkeiten auf 100 % zurück.

### Verlauf und Standbilder

Zum Starten unter **Entwicklerwerkzeuge → Aktionen** wähle das **Hauptlicht** aus oder verwende `01_starten.yaml`:

```yaml
action: wiz_segments.start_gradient
target:
  entity_id: light.wiz_rgbic_abc123
data:
  speed: 10
  spacing: 15
  interval: 0.5
```

Mit den Standardwerten bleibt Segment 1 weiß. Rot beginnt bei Segment 2 und erreicht nach etwa 4,5 Sekunden Segment 8. Ein voller Umlauf dauert bei ungestörter Verbindung rund 18 Sekunden. Startest du im Modus **Im Verlauf**, beginnt Rot bei Segment 1.

| Bedienung | Wirkung |
|---|---|
| Hauptlicht einschalten oder Effekt `colorloop` wählen | Startet den Verlauf. Wenn er schon läuft, entsteht kein zweiter Task. |
| `wiz_segments.start_gradient` | Start wie oben. Optional lassen sich Tempo, Farbe und Helligkeit mitgeben. Ohne Felder gelten die aktuellen Werte. |
| Effekt `off` oder `wiz_segments.stop_gradient` | Nur die Bewegung anhalten. Der Schaltzustand bleibt erhalten. |
| `wiz_segments.set_segments` | Verlauf beenden, einschalten und die statischen Farben zeigen. |
| Hauptlicht ausschalten | Verlauf beenden, dann die Lampe ausschalten. |

Die drei Regler für die Bewegung bleiben erhalten:

| Regler | Feld | Vorgabe | Bereich und Wirkung |
|---|---|---|---|
| Geschwindigkeit | `speed` | 10 | 1 bis 60 Grad pro Bild. Der Wert wird abgezogen, die Vorgabe ergibt also −10° pro Bild. Größer bedeutet schneller. |
| Farbabstand | `spacing` | 15 | 1 bis 120 Grad zwischen benachbarten farbigen Segmenten. |
| Bildintervall | `interval` | 0,5 s | 0,25 bis 5 s in 0,05-s-Schritten. Kleiner bedeutet häufigere Pakete. In YAML Dezimalpunkt verwenden. |

### Dauerbetrieb und Wiederanlauf

Einmal **Start** drücken. Der Verlauf hat weder eine Zeitgrenze noch eine feste Anzahl von Umläufen. Bei fehlerfreier Verbindung bleibt der eingestellte Bildtakt erhalten. Die Position im Farbverlauf bleibt auch bei vorübergehenden Fehlern im selben Hintergrundprozess erhalten.

- **Statusabfrage fehlgeschlagen:** Ohne gültigen Schaltzustand wird kein Farbbild gesendet. Nach einem Ausfall prüft die Integration die Geräteidentität, den Schaltzustand und die gemeldete Szene erneut. Nach wiederholten Fehlern wartet sie zwischen den Versuchen bis zu acht Sekunden zuzüglich der Antwortzeit. Bei langsamer eingestelltem Bildtakt wird nicht schneller gesendet.
- **Sendebestätigung fehlt:** Keine Wiederholung des Einschaltbefehls. Meldet die Leuchte weiterhin eingeschaltet und Slot 256, folgen neue Farben statt einer Wiederholung des letzten Bildes. Während einer echten WLAN-Unterbrechung kann das letzte Bild sichtbar stehen bleiben. Nach Rückkehr der Verbindung läuft der Effekt weiter, sofern keine Stoppbedingung vorliegt.
- **Aus oder andere Szene gemeldet:** Ab der ersten Meldung gehen keine weiteren Farbbefehle heraus. Eine zusätzliche Abfrage nach etwa einer Viertelsekunde prüft, ob der Zustand bestehen bleibt. Bestätigt er sich, beendet die Integration die Bewegung. Bei abweichender MAC-Adresse wird sofort gestoppt.
- **Bewusster Stopp:** Anhalten, Ausschalten am Hauptlicht, ein Standbild und das Entladen der Integration brechen auch eine laufende Wiederverbindung ab. Ein Ausschaltbefehl an eine nicht erreichbare Lampe kann scheitern, die Animation wird trotzdem beendet. Home Assistant berechnet die Bilder. Nach einem Neustart von HA oder Neuladen der Integration muss der Verlauf erneut gestartet werden.

Unter **Entwicklerwerkzeuge → Zustände** das **Hauptlicht** dieser Integration auswählen. Zwei Attribute zeigen, ob der Verlauf aktiv ist und warum er ggf. wartet oder angehalten wurde:

| `colorloop_status` | `colorloop_reason` | Bedeutung |
|---|---|---|
| `running` | leer | Der Verlauf ist aktiv. Einzelne verlorene Antworten beenden ihn nicht. |
| `retrying` | `read_failed`, `write_timeout` oder `write_failed` | Nach drei fehlgeschlagenen Bildern in Folge: Statusabfrage fehlgeschlagen, Schreibbestätigung ausgeblieben oder Schreibfehler. HA versucht es weiter. Das Hauptlicht bleibt zum Anhalten bedienbar; sein Schaltzustand beruht bis zur Erholung auf dem letzten bekannten Wert. |
| `idle` | `paused`, `turned_off` oder `static` | Die letzte Schleife wurde angehalten, ein Ausschalten wurde angefordert oder es wurde ein Standbild gewählt. |
| `idle` | `external_off` oder `external_scene` | Die Leuchte hat ein externes Ausschalten oder eine andere Szene bestätigt. Prüfe ggf. Automationen, andere Apps und Fernbedienungen. |
| `idle` | `wrong_device`, `invalid_frame`, `start_failed` oder `unexpected_error` | Die Geräteprüfung, das Paketformat oder der Start ist fehlgeschlagen, oder es gab einen unerwarteten Fehler. Prüfe die HA-Protokolle. |
| `idle` | leer | Seit dem Laden wurde noch kein Verlauf gestartet. |

### Statische Farben

Die Liste `colors` richtet sich nach dem Modus. Jeder Eintrag enthält drei ganze Zahlen von 0 bis 255. Identische Nachbarn bleiben getrennt. Ungültige Listen stoppen keinen laufenden Verlauf.

- **Weiß, eigene Farbe oder RGB + Weiß:** genau sieben RGB-Tripel für die Segmente 2 bis 8. Das Beispiel unten setzt `first_mode` ausdrücklich, damit es unabhängig vom vorherigen Modus funktioniert.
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

- Die Integration kommuniziert lokal über UDP-Port 38899 ohne zusätzlichen Push-Listener und ohne WiZ-Cloud. `getSystemConfig` und `getPilot` liefern Geräteinformationen und Schaltzustand. Die manuelle Segmentzahl (2 bis 12) hat immer Vorrang. Ein fehlendes `swHead` ändert sie nicht.
- Die private Bibliothek erzeugt die Nachricht mit `SegmentStep(rgb=..., width=1, brightness=...)` und `PilotBuilder(segments=...).set_pilot_message(state=True)`. Der Adapter setzt `sceneId` auf **256**, ergänzt die MAC-Adresse und trägt im Weiß- oder Mischmodus die beiden Weißwerte nur bei positiver effektiver Helligkeit in den ersten Schritt ein. In der Grundeinstellung ist das `[0, 0, 0, 0, 255, 10, 0, 100, 0, 0, 0, 0, 1]`. Ein ausgeschaltetes Segment erhält `[0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1]`. Die letzte Eins ist die Segmentbreite. Jeder Vektor hat 13 Werte, die Helligkeit steht an Index 7. `modifier` ist 100, `support` ist 17. Unmittelbar vor `await light.send(...)` prüft der Adapter Slot, Vektoren und Sollhelligkeiten erneut. Nur das Ausschalten der ganzen Kette ist ein separater Befehl ohne Szenenwechsel.
- Der Host berechnet die Folgefarben. Nur ein bewusster Start, ein statischer Farbaufruf oder der Einzelstart aus AUS setzen `state: true`. Vor Folgeframes liest HA den Schaltzustand. Die Bilder enthalten keinen erneuten Einschaltbefehl. Bei einer bestätigten Aus-Meldung oder einer bestätigten fremden Szene endet die Animation. Ein fehlender Szenenwert und eine von Anfang an durchgängig gemeldete Null sind keine verlässliche Erkennung einer anderen Szene. Nach einer bestätigten Rückmeldung von Slot 256 gilt auch eine bestätigte Null als Szenenwechsel. Im Leerlauf fragt das Hauptlicht regulär alle 15 Sekunden ab. Die neue Lichtentität öffnet keine eigene Verbindung.
- Die Attribute `effective_first_pct` und `effective_rest_pct` am Hauptlicht sind berechnete Werte, keine Messungen. `segment_1_solo` kennzeichnet den Einzelbetrieb. Bei mitlaufendem Segment 1 zeigt HA eine lokale Farbstichprobe statt laufender Farbmeldungen pro Bild. Einstellungen werden nur bei Änderungen gespeichert. Das Grundbild bleibt im Arbeitsspeicher. Ein in der Lampe gespeicherter Colorloop wird nicht vorausgesetzt.
- WiZ-App und offizielle Integration steuern dieselbe Hardware. Halte den Verlauf vor anderen Farbbefehlen an. Eine Änderung im selben Slot oder ohne verwertbare Szenenrückmeldung ist nicht sicher erkennbar.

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
| Integration fehlt oder es gibt nur ein Licht | Prüfe den Pfad bis `wiz_segments/manifest.json` und die Version 1.2.3. HA vollständig neu starten und die Seite neu laden. Kein verschachtelter ZIP-Ordner. |
| Einrichtung scheitert | Prüfe IP, lokale Kommunikation in WiZ und Erreichbarkeit vom HA-System. |
| Kein Farbkreis | Prüfe, ob du das **Licht Segment 1** gewählt hast, nicht das Hauptlicht oder die Modusauswahl. Schalte es ein und öffne den Lichtdialog. |
| Kachel zeigt *Unbekannt* | Ist die Kette an, aber kein eigenes Grundbild bekannt? Einmal **Start** wählen oder ein eigenes Standbild setzen. |
| Karte meldet eine unbekannte Entität | Vergleiche alle Beispiel-IDs mit den tatsächlichen IDs auf der Geräteseite, auch bei den Zielen der Schaltflächen. |
| Weiß wirkt umgekehrt | Ändere unter **Konfigurieren** die Zuordnung der beiden Kanäle, nicht die Kalibrierung. Stelle die Temperatur erneut ein. |
| Segment 1 leuchtet trotz *Aus* | Prüfe am Hauptlicht `effective_first_pct` und `colorloop_status`. `first_rgb`, `white_1` und `white_2` sind gespeicherte Einstellungen. Bei `white` wird `first_rgb` nicht gesendet. Bei 0 % sendet 1.2.3 alle fünf Kanäle mit null. Prüfe die Ausgabe an der Kette, nicht nur die HA-Anzeige. Falls das Segment trotzdem leuchtet, notiere, ob es direkt nach dem Ausschalten oder erst später auftritt. |
| Die Farbe ändert sich nicht | Prüfe Gruppenregler, Gesamtdimmer und `effective_first_pct`. Sehr niedrige Werte können auf 0 % gerundet werden. Prüfe bei Schwarz, ob alle aktiven Farbanteile null sind. |
| Nur das erste Bild erscheint | Prüfe `colorloop_status`, `colorloop_reason` und unter **Einstellungen → System → Protokolle** die Einträge zu `wiz_segments`. Bei fehlender Bestätigung des ersten Bilds startet die Schleife nur, wenn dieselbe Leuchte danach **an** und **Slot 256** meldet. Die Folgeframes ohne `state` sind auf echter Hardware noch zu bestätigen. |
| Farben springen | Beende konkurrierende Skripte oder Automationen und prüfe die Segmentzahl. |
| Licht nicht verfügbar oder Bewegung stockt | Bei `retrying` sind die Wiederholungen aktiv. Prüfe WLAN, IP-Adresse, lokale WiZ-Kommunikation und ob die Firmware die Befehle akzeptiert. Außerhalb eines laufenden Verlaufs erfolgt kein selbstständiger Start. |
| Profil nicht ladbar | Kopiere den Profilordner unverändert neu. Prüfe die ausgewählte Commit-ID oder wähle das mitgelieferte Profil. |

**Deinstallation:** Verlauf anhalten, unter Geräte & Dienste den Eintrag von **WiZ Fairy Lights – 8-Segment Shifting Color Loop** entfernen, nur `custom_components/wiz_segments` löschen und HA neu starten. Die offizielle WiZ-Integration bleibt bestehen. Dies stellt eine frühere Belegung des Slots nicht wieder her.

## 6. Herkunft und Prüfumfang

- Quelle: [pywizlight, PR #220](https://github.com/sbidy/pywizlight/pull/220), `davkutalek/pywizlight`, Branch `rgbic-segments`, festgehaltener Commit `e28c34b2e2ee9b625c1d6384d45030c124c5a1f1`. Die wirksame Auswahl erfolgt über die Commit-ID, nicht über die Versionszeichenfolge `0.6.7`.
- Enthalten sind die 14 benötigten Python-Laufzeitmodule, die ursprüngliche MIT-Lizenz und `profile.json` mit Git-Blob-IDs der Originale und SHA-256-Werten der eingebetteten Dateien. Nicht enthalten ist das separate Kommandozeilenprogramm `cli.py`. Die private Kopie nutzt relative Paketimporte und die Slot-Konstante 256 mit angepasstem Kommentar. Die globale Installation von `pywizlight` wird weder ersetzt noch umgebogen. Siehe auch das [Manifest der offiziellen WiZ-Integration](https://raw.githubusercontent.com/home-assistant/core/dev/homeassistant/components/wiz/manifest.json).
- Die HA-Anbindung orientiert sich an den APIs für [Entitätsaktionen](https://contributors.home-assistant.io/blog/2025/09/25/entity-services-api-changes/) und [Optionsdialoge](https://contributors.home-assistant.io/core/integrations/options-flow/).
- Für das Dashboard: [HA-Kachel](https://www.home-assistant.io/dashboards/tile/) und [Kartenfunktionen](https://www.home-assistant.io/dashboards/features/).
- Offline geprüft: Ein voller Umlauf wurde mit dem ursprünglichen Referenzverlauf verglichen. Alle 36 Bilder mit je acht Segmentvektoren stimmen in der Grundeinstellung überein. Geprüft sind außerdem die vier Modi, beide Kanalreihenfolgen, Farbtemperatur, RGBWW, Helligkeit, getrenntes Schalten, Livewechsel, Standbilder und das Speichern der Optionen. Die Offline-Tests zu Nullhelligkeit, Wiederherstellung der Farben, Dauerbetrieb, Verbindungsabbrüchen und manuellen Stopps nutzen unter anderem die private PR-Bibliothek bis zur Serialisierung. UDP-Transport, Lampenantworten und HA-Schnittstellen werden nachgebildet. Ein Test mit einer echten Lampe, einem laufenden HA-Core und der Dashboard-Ansicht im Browser steht noch aus. Der Live-Download des Zusatzwerkzeugs wurde nicht getestet.

Die netzwerkfreien Tests lassen sich ab Python 3.11 **im entpackten Projektordner auf einem PC** wiederholen. Dabei wird keine echte Lampe angesprochen:

```bash
python3 -B -m unittest discover -s tests -v
```
