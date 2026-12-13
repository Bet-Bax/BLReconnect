# ============================================================
# SHARED SETTINGS – used by main.py, cli.py, reconnect.py and bluetooth.py
# ============================================================
#
# Use it like this in other files:
#
#     import config
#     print(config.device_name)
#
# Settings are saved in config.json, so what you choose in the
# command line ("use", "auto on") is remembered next time.

import json
import os

# config.json is stored next to this file
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

# Used when config.json does not exist yet
DEFAULTS = {
    # Name of the speaker the program is looking for
    "device_name": "Fresh 'n Rebel 1ARB800",
    # Reconnect the speaker automatically after the PC wakes up
    "auto_reconnect": False,
    # How long to keep looking for the speaker after waking up (minutes)
    "search_minutes": 15,
}


def _load():
    settings = dict(DEFAULTS)
    try:
        with open(CONFIG_FILE, encoding="utf-8") as file:
            settings.update(json.load(file))
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return settings


def _save():
    with open(CONFIG_FILE, "w", encoding="utf-8") as file:
        json.dump(
            {
                "device_name": device_name,
                "auto_reconnect": auto_reconnect,
                "search_minutes": search_minutes,
            },
            file,
            indent=4,
            ensure_ascii=False,
        )


_settings = _load()

device_name = _settings["device_name"]
auto_reconnect = _settings["auto_reconnect"]
search_minutes = _settings["search_minutes"]


# Change the speaker name and save it to config.json
def set_device_name(name):
    global device_name
    device_name = name
    _save()


# Turn automatic reconnect after wake-up on/off and save it to config.json
def set_auto_reconnect(enabled):
    global auto_reconnect
    auto_reconnect = enabled
    _save()
