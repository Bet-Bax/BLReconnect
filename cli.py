# ============================================================
# COMMAND LINE – scan, pair, remove and connect Bluetooth devices
# ============================================================
#
# Start it with:   python main.py   (or python cli.py)
#
# Commands:
#   scan [seconds]       scan for nearby devices that are in pairing mode
#   paired               list devices Windows already knows (paired)
#   pair <name|number>   pair a device from the last scan
#   remove <name|number> remove a paired device from Windows
#   connect [name]       turn on the audio (A2DP) service of a paired speaker
#   use <name|number>    save this device as "your speaker" (config.json)
#   devices              list devices saved in databaze.json
#   history [count]      show the last reconnects (default 10)
#   fix                  reconnect your speaker now (connect, or remove + pair again)
#   auto on|off          reconnect your speaker every time the PC wakes up
#   status               show the saved speaker and auto reconnect state
#   help                 show this list
#   exit                 quit
#
# <name> can be the full name, a part of it, or the number shown in the list.

import asyncio

import bluetooth
import config
import databaze
import reconnect


# Waits for PC sleep / wake-up in the background ("auto on")
watcher = reconnect.WakeWatcher()

# Devices from the last "scan" or "paired" command, as (MAC, name)
last_list = []


def print_devices(devices):
    if not devices:
        print("No devices found.")
        return

    for number, (mac, name) in enumerate(devices, start=1):
        print(f"  {number}. {name or '(unknown)'}  [{mac}]")


# Find one device in a list by its number, exact name or part of the name.
def find_device(text, devices):
    if text.isdigit():
        index = int(text) - 1
        if 0 <= index < len(devices):
            return devices[index]
        print(f"There is no device number {text}.")
        return None

    text_lower = text.lower()

    for mac, name in devices:
        if name.strip().lower() == text_lower:
            return mac, name

    matches = [(mac, name) for mac, name in devices if text_lower in name.lower()]

    if len(matches) == 1:
        return matches[0]

    if len(matches) > 1:
        print(f"'{text}' matches more than one device, be more specific:")
        print_devices(matches)
        return None

    return None


def cmd_scan(args):
    global last_list

    # discover_bluetooth_devices() takes a multiplier of 1.28 seconds
    seconds = int(args) if args.isdigit() else 6
    multiplier = max(1, min(48, round(seconds / 1.28)))

    last_list = bluetooth.discover_bluetooth_devices(multiplier)
    print()
    print_devices(last_list)


def cmd_paired(args):
    global last_list

    last_list = bluetooth.get_paired_devices()
    print_devices(last_list)


def cmd_pair(args):
    if not args:
        print("Usage: pair <name|number>   (run 'scan' first)")
        return

    device = find_device(args, last_list)

    # Not in the last list – scan once and try again
    if device is None and not args.isdigit():
        print(f"'{args}' is not in the last scan, scanning...")
        cmd_scan("")
        device = find_device(args, last_list)

    if device is None:
        print("Device not found. Is it turned on and in pairing mode?")
        return

    mac, name = device
    print(f"Pairing {name} [{mac}]...")

    if asyncio.run(bluetooth.autentification(mac_address=mac)):
        databaze.add_device(name, mac)
        print(f"{name} is paired.")
        print(f"Tip: 'use {name}' saves it as your speaker.")
    else:
        print(f"Could not pair {name}.")


def cmd_remove(args):
    if not args:
        print("Usage: remove <name|number>")
        return

    device = find_device(args, bluetooth.get_paired_devices())

    if device is None:
        print("No paired device with that name. Use 'paired' to see the list.")
        return

    mac, name = device
    print(f"Removing {name} [{mac}]...")
    bluetooth.remove_speaker(mac)


def cmd_connect(args):
    name = args or config.device_name
    device = find_device(name, bluetooth.get_paired_devices())

    if device is None:
        print(f"'{name}' is not paired. Pair it first with 'pair {name}'.")
        return

    mac, found_name = device
    print(f"Connecting {found_name} [{mac}]...")
    bluetooth.connect_speaker(mac)


def cmd_use(args):
    if not args:
        print("Usage: use <name|number>")
        return

    # Use the exact name from the last list or known devices, otherwise the text as written
    device = find_device(args, last_list) or find_device(args, databaze.get_devices())
    name = device[1] if device else args

    config.set_device_name(name)
    print(f"Saved speaker: {name}")


def cmd_fix(args):
    asyncio.run(reconnect.reconnect_speaker())


def cmd_auto(args):
    if args.lower() == "on":
        config.set_auto_reconnect(True)
        watcher.start()
        print(f"Auto reconnect ON for {config.device_name}.")
        print("After the PC wakes up it will connect the speaker,")
        print("or remove it, wait until you turn it on, pair it and connect it.")
        print("Keep this window open (it can be minimized).")

    elif args.lower() == "off":
        config.set_auto_reconnect(False)
        watcher.stop()
        print("Auto reconnect OFF.")

    else:
        print("Usage: auto on | auto off")


def cmd_devices(args):
    global last_list

    last_list = databaze.get_devices()
    print_devices(last_list)


def cmd_history(args):
    records = databaze.get_history(int(args) if args.isdigit() else 10)

    if not records:
        print("No reconnects yet.")
        return

    for record in records:
        print(f"  {record['time']}  {record['device']}  ->  {record['result']}")


def cmd_status(args):
    print(f"Saved speaker: {config.device_name}")
    print(f"Auto reconnect: {'ON' if watcher.is_running() else 'OFF'}")


def cmd_help(args):
    print("""Commands:
  scan [seconds]       scan for nearby devices that are in pairing mode
  paired               list devices Windows already knows (paired)
  pair <name|number>   pair a device from the last scan
  remove <name|number> remove a paired device from Windows
  connect [name]       turn on the audio (A2DP) service of a paired speaker
  use <name|number>    save this device as "your speaker"
  devices              list devices saved in databaze.json
  history [count]      show the last reconnects (default 10)
  fix                  reconnect your speaker now (connect, or remove + pair again)
  auto on|off          reconnect your speaker every time the PC wakes up
  status               show the saved speaker and auto reconnect state
  help                 show this list
  exit                 quit""")


COMMANDS = {
    "scan": cmd_scan,
    "paired": cmd_paired,
    "pair": cmd_pair,
    "remove": cmd_remove,
    "connect": cmd_connect,
    "use": cmd_use,
    "devices": cmd_devices,
    "history": cmd_history,
    "fix": cmd_fix,
    "auto": cmd_auto,
    "status": cmd_status,
    "help": cmd_help,
}


def run():
    print("BLReconnect - type 'help' for commands.")

    # Auto reconnect stays on between program starts (saved in config.json)
    if config.auto_reconnect:
        watcher.start()

    cmd_status("")

    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not line:
            continue

        # First word is the command, the rest is the argument (device names can have spaces)
        command, _, args = line.partition(" ")
        command = command.lower()
        args = args.strip()

        if command in ("exit", "quit"):
            break

        if command not in COMMANDS:
            print(f"Unknown command '{command}'. Type 'help'.")
            continue

        try:
            COMMANDS[command](args)
        except Exception as error:
            print("Error:", error)

    watcher.stop()


if __name__ == "__main__":
    run()
