# ============================================================
# RECONNECT – brings the saved speaker back, and does it
# automatically every time the PC wakes up from sleep
# ============================================================
#
# reconnect_speaker()  – one reconnect attempt:
#     1. speaker already connected  -> done
#     2. speaker paired             -> try to connect it a few times
#     3. still not connected        -> remove the pairing, scan until the
#                                      speaker is turned on, pair it, connect it
#
# WakeWatcher          – runs in the background and waits for Windows
#                        power events. PC goes to sleep -> stop and wait.
#                        PC wakes up -> run reconnect_speaker().

import asyncio
import threading
import time

import pythoncom      # COM setup for the background thread (part of pywin32)
import pywintypes     # COM error type – NextEvent() raises it on timeout
import win32com.client  # Windows WMI – power events (sleep / wake up)

import winrt.windows.devices.enumeration as denum  # Windows API – finding devices
import winrt.windows.devices.bluetooth as bt       # Windows API – Bluetooth device info

import bluetooth  # Our Bluetooth module – scan, pair, connect, remove
import config     # Shared settings – config.device_name, config.search_minutes
import databaze   # Known devices and reconnect history (databaze.json)


# How many times to try connecting a paired speaker before removing it
CONNECT_ATTEMPTS = 3

# Seconds to wait after each connect attempt
CONNECT_WAIT = 5

# Seconds to wait after wake-up so Windows Bluetooth is ready
WAKE_DELAY = 5

# Windows power event types (Win32_PowerManagementEvent.EventType)
EVENT_SLEEP = 4
EVENT_WAKE = (7, 18)


# ============================================================
# 1. HELPERS
# ============================================================

# Convert the numeric MAC address to the XX:XX:XX:XX:XX:XX format
def format_mac(mac):
    mac = format(mac, "012X")
    return ":".join(mac[i:i+2] for i in range(0, 12, 2))


# Find the saved speaker among devices paired in Windows, return its Windows ID
async def findspeaker():
    selector = bt.BluetoothDevice.get_device_selector_from_pairing_state(True)
    devices = await denum.DeviceInformation.find_all_async_aqs_filter(selector)

    for device in devices:
        if device.name == config.device_name:
            return device.id

    return None


# Return ("connected" / "disconnected", MAC address), or None if it fails
async def checkconnection(device_id):

    if device_id is None:
        return None

    device = await bt.BluetoothDevice.from_id_async(device_id)

    if device is None:
        print("device object could not be created")
        return None

    if device.connection_status == bt.BluetoothConnectionStatus.CONNECTED:
        status = "connected"
    else:
        status = "disconnected"

    return status, format_mac(device.bluetooth_address)


# Try to connect a paired speaker, return True when it is connected
async def try_connect(mac, attempts, cancel=None):

    for attempt in range(1, attempts + 1):

        if cancel is not None and cancel.is_set():
            return False

        result = await checkconnection(await findspeaker())

        if result is not None and result[0] == "connected":
            return True

        print(f"Connect attempt {attempt}/{attempts}...")
        bluetooth.connect_speaker(mac)

        await asyncio.sleep(CONNECT_WAIT)

    result = await checkconnection(await findspeaker())
    return result is not None and result[0] == "connected"


# ============================================================
# 2. RECONNECT THE SPEAKER
# ============================================================

# cancel: threading.Event – when it is set (PC goes to sleep), stop trying
# Returns True when the speaker is connected. The result is saved to databaze.json.
async def reconnect_speaker(cancel=None):
    connected, result = await _reconnect(cancel)
    databaze.add_history(config.device_name, result)
    return connected


# Does the work, returns (connected True/False, result text for the history)
async def _reconnect(cancel):

    def cancelled():
        if cancel is not None and cancel.is_set():
            print("PC is going to sleep, reconnect stopped.")
            return True
        return False

    device_name = config.device_name
    print(f"Reconnecting {device_name}...")

    # --------------------------------------------------------
    # 2A. THE SPEAKER IS PAIRED – CHECK AND TRY TO CONNECT
    # --------------------------------------------------------

    result = await checkconnection(await findspeaker())

    if result is not None:

        status, mac = result
        databaze.add_device(device_name, mac)

        if status == "connected":
            print("Speaker is already connected.")
            return True, "already connected"

        if await try_connect(mac, CONNECT_ATTEMPTS, cancel):
            print("Speaker connected.")
            return True, "connected"

        if cancelled():
            return False, "stopped, PC went to sleep"

        # Connecting did not help – remove the old pairing and pair again
        print("Could not connect. Removing the old pairing...")
        bluetooth.remove_speaker(mac)

    # --------------------------------------------------------
    # 2B. SCAN UNTIL THE SPEAKER IS TURNED ON, THEN PAIR IT
    # --------------------------------------------------------

    search_seconds = config.search_minutes * 60
    start_time = time.monotonic()

    print(f"Turn the speaker on. Searching for {config.search_minutes} minutes...")

    while time.monotonic() - start_time < search_seconds:

        if cancelled():
            return False, "stopped, PC went to sleep"

        devices = bluetooth.discover_bluetooth_devices(4)

        speaker = next(
            (
                (mac, name)
                for mac, name in devices
                if name.strip() == device_name
            ),
            None
        )

        if speaker is not None:

            mac, found_name = speaker
            print(f"Found speaker: {found_name} [{mac}]")

            if await bluetooth.autentification(mac_address=mac):

                databaze.add_device(found_name, mac)

                # Windows installs the audio driver after pairing, give it a moment
                await asyncio.sleep(3)

                if await try_connect(mac, CONNECT_ATTEMPTS, cancel):
                    print("Speaker paired and connected.")
                    return True, "re-paired and connected"

                print("Speaker is paired but not connected yet.")
                return False, "re-paired, not connected"

            print("Pairing failed, trying again...")

        await asyncio.sleep(2)

    print(f"Speaker was not found within {config.search_minutes} minutes.")
    return False, "speaker not found"


# ============================================================
# 3. WAKE WATCHER – RECONNECT AFTER THE PC WAKES UP
# ============================================================

class WakeWatcher:

    def __init__(self):
        self._stop = threading.Event()    # set -> stop watching
        self._cancel = threading.Event()  # set -> stop the running reconnect
        self._thread = None               # thread waiting for power events
        self._worker = None               # thread running reconnect_speaker()
        self._last_wake = 0

    def is_running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if self.is_running():
            return

        self._stop.clear()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._cancel.set()

        if self._thread is not None:
            self._thread.join()
            self._thread = None

    # Runs in the background thread
    def _watch(self):

        # Every thread that uses COM/WMI must initialize it first
        pythoncom.CoInitialize()

        try:
            power_events = win32com.client.Dispatch("WbemScripting.SWbemLocator") \
                .ConnectServer(".", "root\\cimv2") \
                .ExecNotificationQuery(
                    "Select * from Win32_PowerManagementEvent"
                )

            while not self._stop.is_set():

                # Wait at most 1 second, so stop() is noticed quickly
                try:
                    event = power_events.NextEvent(1000)
                except pywintypes.com_error:
                    continue

                if event.EventType == EVENT_SLEEP:
                    print("\n[auto] PC is going to sleep, waiting for wake-up...")
                    self._cancel.set()

                elif event.EventType in EVENT_WAKE:
                    self._on_wake()

        finally:
            pythoncom.CoUninitialize()

    def _on_wake(self):

        # Windows sends two wake events (7 and 18) – handle only the first one
        if time.monotonic() - self._last_wake < 60:
            return

        self._last_wake = time.monotonic()

        print("\n[auto] PC woke up.")

        # A reconnect from before the sleep may still be running – let it stop first
        if self._worker is not None and self._worker.is_alive():
            self._cancel.set()
            self._worker.join()

        self._cancel.clear()
        self._worker = threading.Thread(target=self._reconnect, daemon=True)
        self._worker.start()

    # Runs in the worker thread
    def _reconnect(self):
        time.sleep(WAKE_DELAY)

        if self._cancel.is_set():
            return

        try:
            asyncio.run(reconnect_speaker(self._cancel))
        except Exception as error:
            print("[auto] Reconnect error:", error)

        print("> ", end="", flush=True)
