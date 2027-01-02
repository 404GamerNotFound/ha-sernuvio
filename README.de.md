# Sernuvio für Home Assistant

<img src="custom_components/sernuvio/brand/icon.png" alt="" width="96" align="right">

Dein Hosting-Panel [Sernuvio](https://sernuvio.de) in Home Assistant: Server, Webseiten, Docker-Container, virtuelle Maschinen und Spieleserver ansehen und schalten.

🇬🇧 [English](README.md)

> **Frühe Version.** Getestet gegen eine lokale Kopie des Panels, noch nicht gegen einen Server im Alltag. Fehler bitte unter [Issues](https://github.com/404GamerNotFound/ha-sernuvio/issues) melden.

## Voraussetzungen

- Home Assistant 2026.10 oder neuer.
- Ein erreichbares Sernuvio-Panel ab Version 0.26.0 (je nach Funktion neuer).
- Ein API-Schlüssel des Panels.

<!-- ha-marketplace:exclude-start -->
## Installation

[![In Home Assistant öffnen](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=404GamerNotFound&repository=ha-sernuvio&category=integration)

1. Den Link öffnen, um Sernuvio über den Home Assistant Marketplace (ab 2026.11) oder HACS (2026.10) zu installieren. Wenn die Integration noch nicht im Standardkatalog enthalten ist, `404GamerNotFound/ha-sernuvio` als eigenes Repository vom Typ **Integration** hinzufügen.
2. **Sernuvio** installieren und Home Assistant neu starten.
<!-- ha-marketplace:exclude-end -->

## Konfiguration

1. Im Panel unter **Mein Konto → API-Schlüssel** einen Schlüssel anlegen. *Nur lesen* genügt zum Ansehen, *Lesen und ändern* bringt Schalter und Knöpfe dazu.
2. In Home Assistant **Einstellungen → Geräte & Dienste → Integration hinzufügen → Sernuvio** öffnen, Adresse des Panels und Schlüssel eintragen.
3. Benutzt das Panel sein selbst ausgestelltes Zertifikat, zeigt Home Assistant dessen Fingerabdruck. Vergleiche ihn vor der Bestätigung mit der Ausgabe von `sudo sernuvio-panel-cert --fingerprint` auf dem Server. Danach wird nur noch dieses Zertifikat angenommen.

## Geräte

```
Sernuvio-Panel
├── Server (dieser und die des Verbunds)
│   ├── Webseite
│   │   ├── ihr Docker-Container
│   │   └── geplante Aufgaben (Cron)
│   ├── andere Container, etwa Spieleserver
│   ├── Virtuelle Maschine
│   └── Spieleserver (SteamCMD)
└── Mail-Domains
```

Jede Webseite, jeder Container, jede virtuelle Maschine, jeder Spieleserver, jede geplante Aufgabe und jede Mail-Domain ist ein eigenes Gerät. So lassen sie sich einem Bereich zuordnen, in Automationen benutzen oder abschalten. Neue erscheinen von selbst, gelöschte verschwinden.

| Gerät | Zu sehen | Mit einem Schlüssel, der ändern darf |
|---|---|---|
| Panel | Hinweise, Zahl der Webseiten, Ablauf des API-Schlüssels, Panel-Version, Anzahl und Status der Sicherheitsbefunde | |
| Server | CPU, Arbeitsspeicher, Festplatte, Dienste, Updates, nötiger Neustart, Version; lokale Netzwerkraten und Schutzstatus (gesperrte IP-Adressen, Fail2ban, automatische Sicherheitsupdates), Systemupdate-Status; Last, freier Platz und Laufzeit sind anfangs abgeschaltet | Systemupdates suchen und installieren (Installation zunächst deaktiviert) |
| Webseite | Erreichbarkeit, Problem, Antwortzeit, Verfügbarkeit, Traffic, Zertifikatsstatus und Restlaufzeit, Sicherungsanzahl und ungefähre Größe, fehlende Sicherungen, PHP, WordPress-Updates und Sicherheitsbefunde, Schadcode-Suche, Sicherheitsstatus, Cache- und Git-Status, Anzahl der Cronjobs, Vorschau | Wartungsmodus, jetzt sichern, Erreichbarkeit überwachen, Zertifikat erneuern, WordPress-Smart-Updates und Sicherheitsprüfung, Schadcode-Suche, Cache leeren, Git-Deployment |
| Container | läuft, Zustand, CPU, Arbeitsspeicherverbrauch und Limit | starten, stoppen, neu starten; vom Administrator verwaltete Container aktualisieren |
| Virtuelle Maschine | läuft, Zustand, Arbeitsspeicher, Festplatte | starten, herunterfahren, neu starten |
| Spieleserver | läuft, Zustand, Problem, Arbeitsspeicher, Festplatte, Adresse für Mitspieler, Installations- und Update-Fortschritt, installiert, Neustarts, letztes Update | starten, stoppen, neu starten, Spiel aktualisieren |
| Cronjob | aktiviert, letzter Status, Problem, letzte Ausführung | jetzt ausführen |
| Mail-Domain | Anzahl der Postfächer und belegter Gesamtspeicher | |

Was erscheint, hängt vom Konto des Schlüssels ab. Administratoren sehen alles, Kunden nur die Ressourcen, auf die ihr Konto Zugriff hat, und keine Server.

**Container und der Verbrauch virtueller Maschinen brauchen ein Panel ab 0.28.0, Spieleserver eins ab 0.29.0.** Gemeint sind Spieleserver, die mit SteamCMD installiert sind; die von Pterodactyl erscheinen als Container. Die zusätzlichen Entitäten in 1.2.0 sind von den jeweiligen REST-Endpunkten und Kontoberechtigungen abhängig. Fehlende Funktionen werden nicht angezeigt oder als nicht verfügbar markiert, ohne andere Geräte zu löschen.

## Gut zu wissen

- Das Panel wird einmal in der Minute gefragt. Statistiken folgen alle 5 Minuten, Sicherungen und Wartungsmodus alle 15, Zertifikate alle 30. Cache, Git, Schadcode-Suche, Cron und Sicherheitsprüfung werden alle 5 Minuten abgefragt. Bei größeren Installationen verteilen sich die Webseitendetails auf mehrere Abfragen.
- Wer einen Container, eine virtuelle Maschine oder einen Spieleserver ausschaltet, hält sie wirklich an. Besucher der Webseite sehen dann einen Fehler, Mitspieler verlieren die Verbindung.
- Die Installation von Systemupdates ist standardmäßig deaktiviert. Aktiviere den Knopf in der Entitätsverwaltung nur bei Bedarf. WordPress-Updates nutzen den Smart-Update-Modus des Panels. Updates und Deployments können den Dienst unterbrechen.
- Sicherungsgrößen sind Schätzungen anhand der gerundeten Größenangaben des Panels. Der Mail-Speicher ist nicht verfügbar, wenn ein Messwert fehlt. Netzwerkraten gibt es nur für den lokalen Server.
- Während ein Spiel installiert oder aktualisiert wird, sind Schalter und Knöpfe dazu nicht verfügbar.
- Bekommt das Panel ein neues Zertifikat oder läuft der Schlüssel ab, bittet Home Assistant darum, die Verbindung zu prüfen.
- Dürfen sich Administratoren nur aus bestimmten Netzen anmelden, muss die Adresse von Home Assistant dazugehören.
- Der API-Schlüssel liegt in Home Assistant und damit auch in dessen Sicherungen. Im Panel lässt er sich jederzeit löschen.

## Lizenz

[MIT](LICENSE). Das Sernuvio-Panel selbst steht unter der AGPL-3.0.
