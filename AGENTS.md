# AGENTS.md – ha-sernuvio

Integration für Home Assistant (`custom_components/sernuvio`). Spricht nur die REST-API des Panels (`/api/v1`, dort `docs/api.md`) mit einem von Hand angelegten Schlüssel.

| Datei | Aufgabe |
|---|---|
| `api.py` | HTTP, Fehlerarten, Fingerabdruck des Zertifikats |
| `coordinator.py` | **Einziger** Ort, der abfragt. Jede Minute die Listen, die Einzelheiten je Webseite verteilt über die Abfragen |
| `devices.py` | Geräte und wer unter wem hängt; entfernt, was es nicht mehr gibt |
| `entity.py` | Gemeinsame Basis; `async_add_described` legt Entitäten auch später noch an |
| `sensor.py` … | Nur Beschreibungen: `exists_fn` (gibt es das hier?) und `value_fn` |

## Regeln

- **`unique_id` und Geräte-Kennungen nie ändern**: `<entry_id>_<art>_<schlüssel>_<key>`.
- `None` statt einer Liste heißt „gerade nicht zu erfahren“, nicht „keine“. Dann wird nichts gelöscht.
- Was ein altes Panel, ein Kunde oder ein Paket nicht kennt, darf nur die eine Angabe kosten.
- Der Schlüssel geht erst hinaus, wenn das Zertifikat bestätigt ist, und folgt keiner Umleitung.
- Zeiten ohne Zone sind Ortszeit des Servers (`timezone` aus `/me`).
- Neue Texte in allen vier Sprachen, neue Felder mit Namen oder Adressen in `diagnostics.py` schwärzen (Tests prüfen beides).
- Keine echten Hostnamen, Adressen oder Schlüssel: Das Repository ist öffentlich.

## Tests und Release

`pip install pytest-homeassistant-custom-component ruff`, dann `ruff check . && pytest -q`. Scheitert alles an `habluetooth`, dessen Version aus `homeassistant/package_constraints.txt` nehmen. Die Tests sprechen über echtes HTTPS mit einem nachgebauten Panel.
Version in `manifest.json`, Eintrag in `CHANGELOG.md`, dann GitHub-Release `vX.Y.Z`.
