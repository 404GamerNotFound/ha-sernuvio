# Changelog

## 1.2.0

- Security audit, Fail2ban blocked IPs, malware detection and scan controls.
- Server network rates, versions, service counts and system update controls (installation disabled by default).
- Website certificate state and renewal, WordPress smart updates and scans, cache purge and Git deployment.
- Backup counts, approximate stored size and missing-file status; mail domain devices with mailbox counts and storage.
- Individual cron task devices with status, last run and run-now buttons; Docker memory limits/utilization and updates for administrator-managed containers; game installation progress and update/restart information.
- New optional data stays isolated when endpoints are unavailable; existing identifiers are unchanged. All new entities are translated in English, German, French and Spanish.

## 1.1.2

- Diagnostics no longer contain the user IDs of website owners (`owner_id`). Alert keys, which can carry a mailbox address, database names, container images and error texts are redacted as well.

## 1.1.1

- Updated English installation and configuration documentation for Home Assistant Marketplace and legacy HACS.
- Kept the optional German guide aligned and translated contributor instructions into English.
- No changes to integration behavior, device identifiers or existing translations.

## 1.1.0

- Game servers installed with SteamCMD: running, state, problem, memory and disk; start, stop, restart and update. Needs panel 0.29.0.

## 1.0.0

First version.

- Devices for the panel, its servers, websites, Docker containers and virtual machines.
- Switches for maintenance mode, containers and virtual machines; buttons to restart and to back up.
- Confirms the self-signed certificate of the panel by its fingerprint and accepts only that one.
- English, German, Spanish and French.
