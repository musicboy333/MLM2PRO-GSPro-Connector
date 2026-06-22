# R10 Stability Fixes — V1.04.22 Beta

A personal fork of the MLM2PRO-GSPro-Connector focused on fixing two problems
Garmin R10 users have been hitting with GSPro: **random crashes** and **having to
reset the connector mid-round**. Not official — but it's running rock-solid for me.

## What's fixed

- **🟢 Random "MLM2Pro-GSPro-Connector.exe has stopped working" crashes.** Tracked
  these down to the app updating its on-screen status display from the wrong
  thread while the R10 was sending Bluetooth data, which was corrupting memory and
  killing the app at random. Now fixed. *(Went from 3 crashes in 25 minutes to a
  full 2.5-hour round with zero crashes.)*
- **🟢 The "have to reset the connector" connection drops.** The connection to
  GSPro was being shared by several parts of the app at once with no coordination,
  so they'd step on each other and drop the link. That's now serialized properly —
  the root cause of the constant resets.
- **🟢 Connector no longer gets stuck on "Connecting…"** forever, and recovers
  cleanly instead of pinning your CPU if GSPro closes the connection.
- **🟢 R10 reconnect** after a Bluetooth drop now recovers on its own without a
  restart.

## Install

1. Download `MLM2Pro-GSPro-Connector.exe` from the release.
2. Drop it into your existing connector folder (next to your current one). Your
   settings carry over — nothing else to do.
3. Run the new `MLM2Pro-GSPro-Connector.exe`. *(If you use a desktop/taskbar
   shortcut, make sure it points at this new file.)*

> ⚠️ **Windows SmartScreen** will warn that it's from an unknown publisher (the exe
> is unsigned — I'm not a registered software vendor). Click **More info → Run
> anyway**. Some antivirus may flag it for the same reason; it's a false positive
> common to Python-built apps.

## Heads-up

This is field-tested on **my** R10 + Windows setup. It's working great, but treat
it as "try it and let me know" rather than an official release. Bug reports welcome.

## Technical details (for the curious)

Forces Qt `QueuedConnection` on the R10 device→GUI signals so widget updates
marshal to the main thread (the crash fix), plus a socket lock in `GSProConnect`
serializing the shared GSPro TCP connection (the resets fix), the PySide6
6.7.3→6.11.1 upgrade, and assorted connect/reconnect robustness fixes. Full list
in [CHANGELOG.md](CHANGELOG.md).
