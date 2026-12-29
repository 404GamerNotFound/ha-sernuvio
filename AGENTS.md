# AGENTS.md – ha-sernuvio

Home Assistant integration (`custom_components/sernuvio`). It communicates only with the panel's REST API (`/api/v1`, documented in the panel's `docs/api.md`) using a manually created API key.

| File | Responsibility |
|---|---|
| `api.py` | HTTP, error types, certificate fingerprint |
| `coordinator.py` | **Only** place that polls. Fetches lists every minute, spreading website details over polling cycles |
| `devices.py` | Devices and parent relationships; removes devices that no longer exist |
| `entity.py` | Shared base; `async_add_described` also creates entities later |
| `sensor.py` … | Descriptions only: `exists_fn` (does it exist here?) and `value_fn` |

## Rules

- **Never change `unique_id` or device identifiers**: `<entry_id>_<art>_<schlüssel>_<key>` (the existing identifier format).
- `None` instead of a list means “temporarily unavailable”, not “empty”. Do not delete anything in this case.
- Features unknown to an older panel, customer account or package must only affect the corresponding field.
- Send the API key only after the certificate is confirmed; never follow redirects.
- Times without a zone use the server's local time (`timezone` from `/me`).
- Add new strings in all four languages. Redact new fields containing names, addresses or user IDs in `diagnostics.py`; each key must be listed exactly (`id` does not cover `owner_id`). Tests check both.
- Never include real hostnames, addresses or API keys: the repository is public.

## Tests and releases

Run `pip install pytest-homeassistant-custom-component ruff`, then `ruff check . && pytest -q`. If tests fail because of `habluetooth`, use the version from `homeassistant/package_constraints.txt`. Tests use real HTTPS with a simulated panel.
Update the version in `manifest.json`, add a `CHANGELOG.md` entry, and publish a GitHub release `vX.Y.Z` after the validation workflow passes.
