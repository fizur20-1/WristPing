# CPU Watch Alert

Small Windows CPU monitor that sends short notifications to a `CMF Watch Pro 2`.

## What It Does

If CPU usage stays above `90%` for `5 minutes`, the script sends:

`WARN: Office-PC CPU 94% for 5m`

Working flow:

`Windows PC -> ntfy -> Android phone -> Gadgetbridge -> CMF Watch Pro 2`

## Why Two Android Apps

- `ntfy` receives the alert sent from the PC.
- `Gadgetbridge` forwards selected Android notifications to the watch over Bluetooth.

## Project Files

- `cpu_watch_alert.py` - CPU monitor and notification sender
- `cpu_watch_config.example.json` - sample configuration

## Requirements

- Windows with `Python 3`
- Android phone
- `CMF Watch Pro 2`
- `ntfy` app on Android
- `Gadgetbridge` app on Android

## Android Setup

### 1. Install `ntfy`

Install the `ntfy` Android app and subscribe to a private topic name such as:

`office-cpu-fahim-7284`

### 2. Install `Gadgetbridge`

Install `Gadgetbridge` on the Android phone and pair the watch inside `Gadgetbridge`.

If Google Play in your region shows `Bangle.js Gadgetbridge`, that is the Play Store build related to Gadgetbridge's ecosystem. For normal watch notification forwarding, install the regular `Gadgetbridge` build recommended on the official Gadgetbridge site if available for your region.

Official docs:
- [Gadgetbridge home](https://gadgetbridge.org/)
- [Gadgetbridge basics](https://gadgetbridge.org/basics/)

### 3. Grant Android Permissions

For `Gadgetbridge`, allow:

- Bluetooth / Nearby devices
- Notification access
- No battery optimization / unrestricted background activity

### 4. Allow `ntfy` Notifications To Reach The Watch

Inside `Gadgetbridge`, enable notification forwarding and allow notifications from the `ntfy` app.

## PC Setup

Copy the example config:

```powershell
Copy-Item .\cpu_watch_config.example.json .\cpu_watch_config.json
```

Then edit `cpu_watch_config.json` and set at least:

```json
{
  "ntfy_topic": "office-cpu-fahim-7284",
  "host_label": "Office-PC"
}
```

Default production values:

- CPU threshold: `90`
- Alert window: `300` seconds
- Poll interval: `15` seconds

## Run

### Test Run

Use one manual test first:

```powershell
python .\cpu_watch_alert.py --test-alert
```

Expected result:

- `ntfy` receives the notification on the phone
- `Gadgetbridge` forwards it
- the watch shows the alert

### Final Run

Start the real CPU monitor:

```powershell
python .\cpu_watch_alert.py
```

Keep that PowerShell window open while monitoring is active.

## Sample Config

```json
{
  "cpu_threshold_percent": 90,
  "alert_window_seconds": 300,
  "poll_interval_seconds": 15,
  "sample_seconds": 1.0,
  "ntfy_topic": "replace-with-your-topic",
  "ntfy_server": "https://ntfy.sh",
  "notification_title": "CPU Watch",
  "host_label": "Office-PC",
  "state_file": "cpu_watch_state.json",
  "send_recovery": true
}
```

## Notes

- The script uses only the Python standard library.
- One alert is sent per high-CPU incident.
- A recovery message is sent when CPU returns below the threshold.
- For always-on use, run it later through Windows Task Scheduler or a service wrapper.
