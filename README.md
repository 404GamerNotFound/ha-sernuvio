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
└── Server (this one and those of the cluster)
    ├── Website
    │   └── its Docker container
    ├── other containers, for example game servers
    ├── Virtual machine
    └── Game server (SteamCMD)
```

Each website, container, virtual machine and game server is a device of its own, so you can put it in an area, use it in automations or disable it. New ones appear by themselves, deleted ones disappear.

| Device | Shown | With a key that may change things |
|---|---|---|
| Panel | alerts, number of websites, expiry of the API key | |
| Server | CPU, memory, disk, stopped services, pending updates, restart required; load, free space and running time are disabled at first | |
| Website | online, problem, response time, availability over 30 days, requests today, traffic this month, certificate expiry, last backup, PHP version, WordPress updates, preview picture | maintenance mode, back up now, availability monitoring |
| Container | running, state, CPU, memory | start, stop, restart |
| Virtual machine | running, state, memory, disk | start, shut down, restart |
| Game server | running, state (also “crashed” and “installing or updating”), problem, memory, disk, address to join | start, stop, restart, update game |

What you see depends on the account the key belongs to. Administrators see everything, customers only their own websites, containers and virtual machines, and no servers.

**Containers and the usage of virtual machines need a panel from 0.28.0 on, game servers from 0.29.0 on.** Game servers are those installed with SteamCMD; those of Pterodactyl appear as containers. Everything else works with 0.26.0 and later.

## Good to know

- The panel is asked once a minute. Statistics follow every 5 minutes, backups and maintenance mode every 15, certificates every 30.
- Turning off a container, a virtual machine or a game server really stops it. Visitors of the website then see an error, players lose the connection.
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
