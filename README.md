<div align="center">

# PhoneBox Dashboard

**An always-on desk dashboard for an old Android phone.**

Custom HTML widgets and small Linux services that turn
[PhoneBox](https://github.com/ersinkoc/phonebox) into a live system monitor,
process viewer, and USB speaker for your computer.

[![License: MIT](https://img.shields.io/github/license/muriarty1893/phonebox-dashboard?style=flat-square)](LICENSE)
[![Platform: Linux](https://img.shields.io/badge/platform-Linux%20%7C%20Android-2ea44f?style=flat-square)](#requirements)
[![PhoneBox 0.11+](https://img.shields.io/badge/PhoneBox-0.11%2B-f472b6?style=flat-square)](https://github.com/ersinkoc/phonebox)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-8b5cf6?style=flat-square)](#contributing)

[![The dashboard running on a phone](docs/screenshots/overview.jpg)](docs/screenshots/overview.jpg)

</div>

## Overview

[PhoneBox](https://github.com/ersinkoc/phonebox) turns an Android phone into a
configurable panel for your computer: it runs a small agent on the PC, and an
app on the phone renders the data. This repository is the setup behind the
screenshot above.

It adds:

- four smooth, animated resource cards (RAM, CPU temperature, CPU load, network);
- a Top CPU card that opens a live process page with one tap;
- a clock and weather card;
- a speaker switch that plays the laptop's audio on the phone over USB;
- a USB hook that wakes the phone, opens the panel, and keeps the tunnels alive.

Everything is local: the widgets talk to a server on `127.0.0.1` through an
`adb reverse` tunnel, and audio goes the other way through `adb forward`.
No root, no cloud, no accounts.

PhoneBox itself is **not** included. Install the app on the phone and the agent
on the computer first; this project depends on them.

## Features

- **Smooth by design** — the numbers glide to each new value and the charts
  scroll continuously instead of jumping when PhoneBox pushes a state update.
- **Process visibility** — see the applications using the most CPU at a glance,
  then open a two-column RAM/CPU page with animated reordering.
- **Speaker over USB** — turn the laptop's output into a PulseAudio tunnel sink
  on the phone, with volume synced between the PhoneBox card and the laptop.
  A watchdog returns audio to the laptop when the phone goes away.
- **Self-healing USB** — the port race after boot is handled twice: the hook
  retries the reverse tunnels, and the server re-adds its own every 10 seconds.
  The hook also keeps re-asserting them while the phone stays connected, because
  the PhoneBox agent wipes `adb reverse` when it restarts or auto-updates. When
  a tunnel had to be repaired, PhoneBox is relaunched so URL widgets reload.
- **Optional Watch Later page** — plug in a second hub to browse a YouTube
  "Watch Later" list (separate project, see below).
- **No external assets** — the widgets are single HTML files with inline CSS
  and JavaScript. The only font is the system's.

## Screenshots

| Overview | Processes |
| :---: | :---: |
| [![Overview](docs/screenshots/overview.jpg)](docs/screenshots/overview.jpg) | [![Processes](docs/screenshots/processes.jpg)](docs/screenshots/processes.jpg) |

The **Claude** card on the overview is a built-in PhoneBox widget and is not
part of this repository. The UI labels in the widgets are Turkish; see
[Notes](#notes-and-limitations).

## How it works

```text
            Laptop                                        Phone
┌────────────────────────────────┐           ┌──────────────────────────────┐
│ PhoneBox agent          :8765  │◀─ reverse ─│ PhoneBox app                 │
│ phone_audio_server      :8791  │◀─ reverse ─│   HTML widgets               │
│   /procs /status /volume       │            │   RAM, CPU, clock, speaker   │
│                                │            │                              │
│ PipeWire ─── tunnel sink ──────┼─ forward ─▶│ Termux PulseAudio :4713      │
└────────────────────────────────┘           └──────────────────────────────┘
```

- The PhoneBox agent serves the phone's built-in data over the network it
  already manages. The app renders the embedded HTML widgets.
- `server/phone_audio_server.py` samples the laptop's processes and serves
  `/procs` on `127.0.0.1:8791`. The phone reaches it through
  `adb reverse tcp:8791 tcp:8791`.
- For audio, the server creates a PipeWire/PulseAudio tunnel sink to
  `127.0.0.1:14713`, which is forwarded to the phone's PulseAudio in Termux.
- `scripts/phone-usb-hook` wakes the phone, opens the panel, starts Termux if
  needed, and maintains the reverse tunnels. It runs as a user service.

## Requirements

| Where | Needed for |
| --- | --- |
| **Phone** | Android phone with [PhoneBox](https://github.com/ersinkoc/phonebox) installed |
| **Computer** | Linux with the PhoneBox agent, `adb`, and Python 3 |
| **Audio (optional)** | PipeWire or PulseAudio with `pactl`; a PulseAudio server in Termux on the phone |
| **Watch Later (optional)** | The [Watch Later hub](https://github.com/muriarty1893/youtubewatchlistmanager) |

Tested with PhoneBox 0.11 on CachyOS (PipeWire) and a Redmi Note 10 5G running
Android 12. The widgets use the PhoneBox `phonebox.on('state')` and
`phonebox.goto()` APIs.

## Quick start

For the full walkthrough, see [`docs/SETUP.md`](docs/SETUP.md). The short
version:

```bash
git clone https://github.com/muriarty1893/phonebox-dashboard.git
cd phonebox-dashboard

# the editable widget sources
install -Dm644 widgets/*.html ~/.local/share/phonebox-widgets/

# helper server and speaker card
install -Dm755 server/phone_audio_server.py ~/.local/share/phone-audio/
install -Dm644 server/widget.html ~/.local/share/phone-audio/

# USB automation and user services
install -Dm755 scripts/phone-usb-hook ~/.local/bin/
install -Dm644 systemd/*.service ~/.config/systemd/user/
```

Configure the device serial:

```bash
mkdir -p ~/.config/phonebox-dashboard
cp config.example ~/.config/phonebox-dashboard/config
$EDITOR ~/.config/phonebox-dashboard/config
```

```ini
PHONEBOX_SERIAL=your-device-serial
# PHONEBOX_ADB=/usr/bin/adb
# EXTRA_REVERSE="8792"
```

Then start the user services:

```bash
systemctl --user daemon-reload
systemctl --user enable --now phone-audio.service phone-usb-hook.service
systemctl --user status phone-audio.service phone-usb-hook.service
```

PhoneBox's own agent is started separately by PhoneBox. Once the phone is
plugged in, the hook opens the panel and sets up `tcp:8791` automatically.

## Adding the widgets

The PhoneBox **HTML** widget stores a copy of its content, so the HTML files in
this repository are sources: paste them into PhoneBox and replace the
placeholders. If you edit a file later, paste it again.

1. In PhoneBox's page editor, add an **HTML** widget and paste the file content.
2. Replace the placeholders listed below **before** saving.
3. Give the processes page the ID `procs` (the Top CPU card calls
   `phonebox.goto('procs')`).
4. Set the page layout to a 12-column grid and use the positions in
   [Layout](#layout).

| Widget | File | Placeholders |
| --- | --- | --- |
| RAM / CPU temp / CPU / network card | `widgets/smooth.html` | `__KIND__` = `ram`, `cputemp`, `cpu` or `net`; `__DELAY__` = milliseconds |
| Top CPU card | `widgets/topcpu.html` | none |
| Processes page (RAM + CPU columns) | `widgets/procs.html` | `__KIND__` = `ram` or `cpu` |
| Clock + weather card | `widgets/clock.html` | `__CITY__` = the city label to show |
| Speaker card | `server/widget.html` | none |
| Watch Later page (optional) | URL widget | `http://127.0.0.1:8792/?v=1` |

The `__DELAY__` value spreads the four cards out so they do not all animate at
the same moment. The values used in the screenshots are `0`, `170`, `340`, and
`510`.

## Layout

The overview page is a 12 × 6 grid:

| Card | x | y | w | h |
| --- | --- | --- | --- | --- |
| RAM (`smooth`, `ram`) | 0 | 0 | 3 | 2 |
| CPU temperature (`smooth`, `cputemp`) | 3 | 0 | 3 | 2 |
| CPU (`smooth`, `cpu`) | 6 | 0 | 3 | 2 |
| Network (`smooth`, `net`) | 9 | 0 | 3 | 2 |
| Speaker (`server/widget.html`) | 4 | 2 | 5 | 2 |
| Clock (`clock.html`) | 4 | 4 | 5 | 2 |
| Top CPU (`topcpu.html`) | 9 | 2 | 3 | 4 |
| Claude quotas (built-in PhoneBox widget) | 0 | 2 | 4 | 4 |

The processes page has two 6 × 6 widgets:

| Widget | x | y | w | h |
| --- | --- | --- | --- | --- |
| RAM column (`procs.html`, `ram`) | 0 | 0 | 6 | 6 |
| CPU column (`procs.html`, `cpu`) | 6 | 0 | 6 | 6 |

The speaker card and the clock are on the overview page. The clock shows the
weather coming from PhoneBox's weather widget; `__CITY__` is the fallback label.

## Configuration

`~/.config/phonebox-dashboard/config` is read by both the USB hook (sourced by
bash) and `phone-audio.service` (systemd `EnvironmentFile`).

| Variable | Required | Meaning |
| --- | --- | --- |
| `PHONEBOX_SERIAL` | yes | Phone's adb serial (`adb devices`) |
| `PHONEBOX_ADB` | no | Path to `adb`; defaults to `adb` on `PATH` |
| `EXTRA_REVERSE` | no | Space-separated extra reverse ports, e.g. `"8792"` |

The server binds to `127.0.0.1:8791` only and exposes:
`/status`, `/on`, `/off`, `/volume`, `/procs`. See the docstring in
`server/phone_audio_server.py` for the response shapes.

### Audio bridge

The speaker feature expects a PulseAudio server inside Termux listening on
TCP port `4713`. The server creates the `adb forward` and the laptop's tunnel
sink on demand. The Android/Termux PulseAudio setup itself is not included in
this repository; the bridge assumes it exists, just like the screenshot setup.

If audio and video drift, adjust `TUNNEL_LATENCY_MS` at the top of
`phone_audio_server.py` (default `600` ms; the phone buffer is roughly a third
of it).

## Watch Later (optional)

The second page in the screenshots is the separate
[Watch Later hub](https://github.com/muriarty1893/youtubewatchlistmanager).
It serves a panel on `127.0.0.1:8792`; add `EXTRA_REVERSE="8792"` to the config
so the hook also reverses that port.

[![Watch Later page](docs/screenshots/watch-later.jpg)](docs/screenshots/watch-later.jpg)

Add a **URL** widget with `http://127.0.0.1:8792/?v=1`. PhoneBox does not reload
URL widgets when you switch pages, so after changing the hub bump the `v`
parameter (`?v=2`, ...) and update the widget.

## Troubleshooting

**The cards stay at `--` or `Top CPU` is empty.**
The phone cannot reach the server. On the laptop, check
`curl http://127.0.0.1:8791/procs`, then `adb reverse --list` for
`tcp:8791 tcp:8791`. Add it manually if missing:

```bash
adb -s "$(adb devices | awk 'NR==2 {print $1}')" reverse tcp:8791 tcp:8791
```

The server's reverse keeper re-adds it every 10 seconds while the phone is
connected; the hook also retries after plugging in.

**The Watch Later page is blank or stuck after a PhoneBox update.**
The PhoneBox agent on the phone wipes every `adb reverse` tunnel when it
restarts or auto-updates, and PhoneBox keeps the failed URL widget cached. The
hook re-adds the `EXTRA_REVERSE` tunnels within 10 seconds and relaunches
PhoneBox when it had to repair one, so the page reloads by itself. Check
`adb reverse --list` for `tcp:8792 tcp:8792`; if the agent is about to update,
expect a brief flicker while the page comes back.

**`adb` says `no permissions` or `insufficient permissions for device`.**
The USB ACL usually settles a moment after plugging in. Restart the server and
replug:

```bash
adb kill-server
adb devices
```

**The speaker switch does nothing.**
Check that Termux's PulseAudio is running (`pulse` service on port `4713`) and
that `adb forward --list` and `pactl list short sinks` show the tunnel. The
server logs the reason to the journal:

```bash
journalctl --user -u phone-audio -f
```

**Watch Later shows `ERR_CONNECTION_REFUSED`.**
Start the hub (`systemctl --user status` for its service) and make sure
`tcp:8792` is reversed. If the page was already open, bump the `?v=` URL.

**The panel does not open after boot.**
The hook waits for the phone to be unlocked so Termux can start. Unlock it once
and the hook retries.

## Notes and limitations

- The widgets' visible labels are Turkish (`Kapalı`, `HOPARLÖR`, `Kullanılan`,
  ...). The code and this README are English. Localization PRs are welcome.
- The audio bridge depends on the phone-side PulseAudio setup described above;
  without it, every other widget still works.
- The USB hook starts the PhoneBox app by package name
  (`net.oxog.phonebox.deskpanel`). If PhoneBox changes its activity name, adjust
  the `am start` line.
- An old phone left plugged in is a great dashboard, but check whether it has a
  charge limit. Keeping the battery at 100% permanently is not ideal.

## Contributing

Issues and pull requests are welcome. Keep changes small and focused, and test
them against a current PhoneBox release. If you are changing a widget, include
a screenshot of the result in the PR.

## Credits

- [PhoneBox](https://github.com/ersinkoc/phonebox) by
  [@ersinkoc](https://github.com/ersinkoc) — the app and agent this dashboard
  plugs into.
- [Watch Later hub](https://github.com/muriarty1893/youtubewatchlistmanager) —
  the optional second page.

## License

[MIT](LICENSE) © Murat Eker
