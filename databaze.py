# ============================================================
# DATABAZE – known devices and reconnect history in databaze.json
# ============================================================
#
# databaze.json looks like this:
#
#   {
#       "devices": {"Fresh 'n Rebel 1ARB800": "41:42:4F:97:57:96"},
#       "history": [{"time": "2026-11-23 08:15", "device": "...", "result": "connected"}]
#   }

import json
import os
from datetime import datetime

DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "databaze.json")

# Keep only the newest history records
MAX_HISTORY = 50


def _load():
    try:
        with open(DB_FILE, encoding="utf-8") as file:
            data = json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        data = {}

    data.setdefault("devices", {})
    data.setdefault("history", [])
    return data


def _save(data):
    with open(DB_FILE, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)


# Remember a device (name -> MAC address)
def add_device(name, mac):
    data = _load()
    data["devices"][name] = mac
    _save(data)


# Return known devices as a list of (MAC, name), same format as the scan results
def get_devices():
    return [(mac, name) for name, mac in _load()["devices"].items()]


# Save one reconnect result, e.g. "connected", "re-paired", "failed"
def add_history(device, result):
    data = _load()
    data["history"].append({
        "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "device": device,
        "result": result,
    })
    data["history"] = data["history"][-MAX_HISTORY:]
    _save(data)


def get_history(count=10):
    return _load()["history"][-count:]
