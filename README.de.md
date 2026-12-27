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
└── Server (dieser und die des Verbunds)
    ├── Webseite
    │   └── ihr Docker-Container
    ├── andere Container, etwa Spieleserver
    ├── Virtuelle Maschine
    └── Spieleserver (SteamCMD)
```

Jede Webseite, jeder Container, jede virtuelle Maschine und jeder Spieleserver ist ein eigenes Gerät. So lassen sie sich einem Bereich zuordnen, in Automationen benutzen oder abschalten. Neue erscheinen von selbst, gelöschte verschwinden.

| Gerät | Zu sehen | Mit einem Schlüssel, der ändern darf |
|---|---|---|
| Panel | Hinweise, Zahl der Webseiten, Ablauf des API-Schlüssels | |
| Server | CPU, Arbeitsspeicher, Festplatte, gestoppte Dienste, anstehende Updates, Neustart nötig; Last, freier Platz und Laufzeit sind anfangs abgeschaltet | |
| Webseite | erreichbar, Problem, Antwortzeit, Verfügbarkeit über 30 Tage, Zugriffe heute, Traffic im Monat, Ablauf des Zertifikats, letzte Sicherung, PHP-Version, WordPress-Updates, Vorschaubild | Wartungsmodus, jetzt sichern, Erreichbarkeit überwachen |
| Container | läuft, Zustand, CPU, Arbeitsspeicher | starten, stoppen, neu starten |
| Virtuelle Maschine | läuft, Zustand, Arbeitsspeicher, Festplatte | starten, herunterfahren, neu starten |
| Spieleserver | läuft, Zustand (auch „Abgestürzt“ und „Wird installiert oder aktualisiert“), Problem, Arbeitsspeicher, Festplatte, Adresse für Mitspieler | starten, stoppen, neu starten, Spiel aktualisieren |

Was erscheint, hängt vom Konto des Schlüssels ab. Administratoren sehen alles, Kunden nur ihre eigenen Webseiten, Container und virtuellen Maschinen und keine Server.

**Container und der Verbrauch virtueller Maschinen brauchen ein Panel ab 0.28.0, Spieleserver eins ab 0.29.0.** Gemeint sind Spieleserver, die mit SteamCMD installiert sind; die von Pterodactyl erscheinen als Container. Alles andere geht ab 0.26.0.

## Gut zu wissen

- Das Panel wird einmal in der Minute gefragt. Statistiken folgen alle 5 Minuten, Sicherungen und Wartungsmodus alle 15, Zertifikate alle 30.
- Wer einen Container, eine virtuelle Maschine oder einen Spieleserver ausschaltet, hält sie wirklich an. Besucher der Webseite sehen dann einen Fehler, Mitspieler verlieren die Verbindung.
- Während ein Spiel installiert oder aktualisiert wird, sind Schalter und Knöpfe dazu nicht verfügbar.
- Bekommt das Panel ein neues Zertifikat oder läuft der Schlüssel ab, bittet Home Assistant darum, die Verbindung zu prüfen.
- Dürfen sich Administratoren nur aus bestimmten Netzen anmelden, muss die Adresse von Home Assistant dazugehören.
- Der API-Schlüssel liegt in Home Assistant und damit auch in dessen Sicherungen. Im Panel lässt er sich jederzeit löschen.

## Lizenz

[MIT](LICENSE). Das Sernuvio-Panel selbst steht unter der AGPL-3.0.
