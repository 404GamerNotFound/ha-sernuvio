# Sernuvio for Home Assistant

<img src="custom_components/sernuvio/brand/icon.png" alt="" width="96" align="right">

Watch and control your [Sernuvio](https://sernuvio.de) hosting panel from Home Assistant: servers, websites, Docker containers, virtual machines and game servers.

🇩🇪 [Deutsche Anleitung](README.de.md)

> **Early version.** Tested against a local copy of the panel, not yet against a server in daily use. Please report problems in the [issues](https://github.com/404GamerNotFound/ha-sernuvio/issues).

## Requirements

- Home Assistant 2026.10 or newer.
- A reachable Sernuvio panel (version 0.26.0 or newer; see feature-specific requirements below).
- An API key created in the panel.

<!-- ha-marketplace:exclude-start -->
## Installation

[![Open in Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=404GamerNotFound&repository=ha-sernuvio&category=integration)

1. Open the link above to install Sernuvio through Home Assistant Marketplace (2026.11 or newer) or HACS (2026.10). If it is not in the default catalog yet, add `404GamerNotFound/ha-sernuvio` as a custom repository of type **Integration**.
2. Install **Sernuvio**, then restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Configuration

1. In the Sernuvio panel, open **My account → API keys** and create a key. *Read only* is enough for monitoring. *Read and change* enables switches and buttons.
2. In Home Assistant, open **Settings → Devices & services → Add integration → Sernuvio** and enter the panel URL and API key.
3. If the panel uses its own self-signed certificate, Home Assistant shows its fingerprint. Compare it with the output of `sudo sernuvio-panel-cert --fingerprint` on the server before confirming. Afterwards only this certificate is accepted.

## Devices

```
Sernuvio panel
├── Server (this one and those of the cluster)
│   ├── Website
│   │   ├── its Docker container
│   │   └── scheduled tasks (cron)
│   ├── other containers, for example game servers
│   ├── Virtual machine
│   └── Game server (SteamCMD)
└── Mail domains
```

Each website, container, virtual machine, game server, scheduled task and mail domain is a device of its own, so you can put it in an area, use it in automations or disable it. New ones appear by themselves, deleted ones disappear.

| Device | Shown | With a key that may change things |
|---|---|---|
| Panel | alerts, website count, API key expiry, panel version, security audit counts and status | |
| Server | CPU, memory, disk, services, pending updates, restart required, version; local network rates and protection (blocked IPs, Fail2ban, automatic security updates), system update status; load, free space and running time are disabled at first | check for system updates, install system updates (disabled by default) |
| Website | online, problem, response time, availability, traffic, SSL status and days left, backup count and approximate size, missing backups, PHP, WordPress updates and security findings, malware scan, security status, cache and Git status, cron count, preview | maintenance mode, back up now, availability monitoring, renew certificate, WordPress smart updates and security scan, malware scan, purge cache, deploy from Git |
| Container | running, state, CPU, memory usage and limit | start, stop, restart; update administrator-managed containers |
| Virtual machine | running, state, memory, disk | start, shut down, restart |
| Game server | running, state, problem, memory, disk, address to join, installation/update progress, installed, restarts, last update | start, stop, restart, update game |
| Cron task | enabled, last status, problem, last run | run now |
| Mail domain | mailbox count and aggregate storage used | |

What you see depends on the account the key belongs to. Administrators see everything, customers only resources that their account is permitted to access, and no servers.

**Containers and the usage of virtual machines need a panel from 0.28.0 on, game servers from 0.29.0 on.** Game servers are those installed with SteamCMD; those of Pterodactyl appear as containers. The additional entities in 1.2.0 depend on the corresponding REST endpoints and account permissions; unavailable features are omitted or become unavailable without deleting other devices.

## Good to know

- The panel is asked once a minute. Statistics follow every 5 minutes, backups and maintenance mode every 15, certificates every 30. Cache, Git, malware, cron and security audit updates follow every 5 minutes. Website details are spread across polls for larger panels.
- Turning off a container, a virtual machine or a game server really stops it. Visitors of the website then see an error, players lose the connection.
- System update installation is disabled by default; enable the button in the entity registry only if you intend to use it. WordPress updates use the panel's smart update mode. Updates and deployments can interrupt service.
- Backup sizes are estimates based on the panel's rounded size strings. Mail storage is unavailable if any mailbox measurement is missing. Network rates are provided only for the local server.
- While a game is being installed or updated, its switch and buttons are unavailable.
- If the panel gets a new certificate or the key expires, Home Assistant asks you to check the connection.
- If administrators may only sign in from certain networks, the address of Home Assistant has to be one of them.
- The API key is stored in Home Assistant and is part of its backups. You can delete it in the panel at any time.

## Example

A message when a website goes down:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.shop_online
    to: "off"
    for: "00:05:00"
actions:
  - action: notify.send_message
    target:
      entity_id: notify.my_phone
    data:
      message: "shop.example.com is down"
```

## License

[MIT](LICENSE). The Sernuvio panel itself is licensed under the AGPL-3.0.
