"""Constants for the Sernuvio integration."""

from datetime import timedelta

DOMAIN = "sernuvio"

CONF_FINGERPRINT = "fingerprint"

DEFAULT_PORT = 8443

# One poll fetches the lists. The details of each website need requests of their
# own, so they are spread over the polls.
UPDATE_INTERVAL = timedelta(seconds=60)
DETAIL_INTERVALS = {
    "stats": 300,
    "certificate": 1800,
    "backups": 900,
    "maintenance": 900,
    "cache": 300,
    "git": 300,
    "malware": 300,
    "cron": 300,
}
MAX_DETAILS_PER_POLL = 60
DETAIL_CONCURRENCY = 4
DETAIL_TIMEOUT = 25

# Kinds of devices
PANEL = "panel"
SERVER = "server"
WEBSITE = "website"
CONTAINER = "container"
VM = "vm"
GAME = "game"
CRON = "cron"
MAIL = "mail"

LOCAL_SERVER = "local"
