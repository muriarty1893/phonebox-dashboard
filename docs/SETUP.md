# Setup guide

This is the long version of the quick start. It assumes a working PhoneBox
installation: the app is paired with the agent, and the panel shows PhoneBox's
built-in widgets. Nothing here requires root.

## 1. Check the prerequisites

On the computer:

```bash
adb devices          # your phone must be listed as "device"
python3 --version
command -v pactl     # only needed for the speaker bridge
```

On the phone:

- PhoneBox is installed and connected to the agent.
- USB debugging is enabled and authorized.
- Termux is installed if you want the speaker bridge.

The dashboard works over USB. Wireless adb works too, but the hook and the
reverse tunnels are written around a USB connection.

## 2. Install the files

From the repository root:

```bash
install -Dm644 widgets/*.html ~/.local/share/phonebox-widgets/

install -Dm755 server/phone_audio_server.py ~/.local/share/phone-audio/
install -Dm644 server/widget.html ~/.local/share/phone-audio/

install -Dm755 scripts/phone-usb-hook ~/.local/bin/
install -Dm644 systemd/phone-audio.service ~/.config/systemd/user/
install -Dm644 systemd/phone-usb-hook.service ~/.config/systemd/user/
```

What each path is for:

| Path | Purpose |
| --- | --- |
| `~/.local/share/phonebox-widgets/` | Editable copies of the widget sources |
| `~/.local/share/phone-audio/` | The local server and the speaker card source |
| `~/.local/bin/phone-usb-hook` | USB wake/open/reverse automation |
| `~/.config/systemd/user/` | User services for the server and the hook |

The widgets are not loaded from `~/.local/share/phonebox-widgets` at runtime.
PhoneBox stores its own copy of each HTML widget, so keep these files as the
source of truth and paste them into PhoneBox (step 4).

## 3. Configure the device

```bash
mkdir -p ~/.config/phonebox-dashboard
cp config.example ~/.config/phonebox-dashboard/config
${EDITOR:-nano} ~/.config/phonebox-dashboard/config
```

Set the serial from `adb devices`:

```ini
PHONEBOX_SERIAL=your-device-serial
```

If `adb` is not on the service's `PATH`, point to it explicitly:

```ini
PHONEBOX_ADB=/home/you/Android/Sdk/platform-tools/adb
```

If you use the optional Watch Later hub, add its port:

```ini
EXTRA_REVERSE="8792"
```

The same file is used by the USB hook (it is sourced by bash) and by
`phone-audio.service` (systemd `EnvironmentFile`), so keep it to simple
`KEY=value` lines.

Enable the services:

```bash
systemctl --user daemon-reload
systemctl --user enable --now phone-audio.service phone-usb-hook.service
```

Check them:

```bash
systemctl --user status phone-audio.service phone-usb-hook.service
journalctl --user -u phone-audio -u phone-usb-hook -n 30 --no-pager
```

`phone-usb-hook` blocks while no phone is connected. That is expected.

## 4. Add the widgets to PhoneBox

Open the PhoneBox page editor. Create a page called **Genel** (or any name) and
add an **HTML** widget for each card. Paste the full contents of the file, then
replace the placeholders before saving.

### The four resource cards

Use `widgets/smooth.html` four times:

| Card | `__KIND__` | `__DELAY__` |
| --- | --- | --- |
| RAM | `ram` | `0` |
| CPU temperature | `cputemp` | `170` |
| CPU load | `cpu` | `340` |
| Network | `net` | `510` |

The delay is in milliseconds and only changes when each card starts accepting a
new sample. It keeps the four cards from animating in lockstep.

### Top CPU and the processes page

Add `widgets/topcpu.html` to the overview page. A tap calls
`phonebox.goto('procs')`, so:

1. Create a second page with the ID **`procs`**.
2. Add two copies of `widgets/procs.html`:
   - left column: `__KIND__` = `ram`
   - right column: `__KIND__` = `cpu`
3. Lay them out as 6 × 6 each, side by side.

If the page ID is different, edit the `phonebox.goto(...)` argument in
`topcpu.html` to match.

### Clock, speaker, and layout

- Add `widgets/clock.html` and set `__CITY__` to the label you want next to the
  weather description (for example `Berlin`). The card reads PhoneBox's weather
  state, so configure a location in PhoneBox as well.
- Add `server/widget.html` as the speaker card.
- Lay the overview out on a 12 × 6 grid:

| Card | x | y | w | h |
| --- | --- | --- | --- | --- |
| RAM | 0 | 0 | 3 | 2 |
| CPU temperature | 3 | 0 | 3 | 2 |
| CPU | 6 | 0 | 3 | 2 |
| Network | 9 | 0 | 3 | 2 |
| Claude quotas (built-in, optional) | 0 | 2 | 4 | 4 |
| Speaker | 4 | 2 | 5 | 2 |
| Clock | 4 | 4 | 5 | 2 |
| Top CPU | 9 | 2 | 3 | 4 |

The Claude quotas card is a PhoneBox built-in type (`quotas`); it is not part of
this repository. Leave it out if you do not use it.

PhoneBox keeps a copy of the HTML you paste. After editing a source file,
re-open the widget and paste the new content.

## 5. Verify

With the phone connected:

```bash
# server is up and sampling this laptop
curl -s http://127.0.0.1:8791/procs | head -c 200; echo

# the phone is allowed to reach it
adb reverse --list | grep 8791
```

On the phone, open the overview page. The RAM/CPU/network cards should move
within a couple of seconds, and the Top CPU card should list processes. If the
cards stay at `--`, see the troubleshooting section in the README.

The server also re-adds `tcp:8791` every 10 seconds while the phone is
connected, so a tunnel lost during a USB hiccup recovers without replugging.
The USB hook re-checks every tunnel from `EXTRA_REVERSE` on the same interval
and relaunches PhoneBox when it had to repair one (the PhoneBox agent wipes
`adb reverse` whenever it restarts or auto-updates), so the Watch Later page
reloads instead of staying on its failed view.

## 6. Speaker bridge (optional)

The speaker card toggles a PulseAudio tunnel sink. The path is:

```text
laptop PipeWire/PulseAudio
  └─ module-tunnel-sink  →  127.0.0.1:14713
       └─ adb forward    →  phone 127.0.0.1:4713 (PulseAudio in Termux)
```

The phone side must run a PulseAudio server that accepts TCP connections on
port `4713`. That Termux setup is independent of this repository; once it is
running:

```bash
curl -s -X POST http://127.0.0.1:8791/on
pactl list short sinks | grep phone_out
adb forward --list
```

Turn it off with `POST /off`. The server remembers the previous default sink and
restores it. A watchdog does the same automatically if the phone's audio server
disappears while the tunnel is active.

The USB hook does not create the audio forward; the server creates it when the
tunnel is turned on and the phone answers.

## 7. Watch Later page (optional)

Install the separate
[Watch Later hub](https://github.com/muriarty1893/youtubewatchlistmanager) and
make sure it listens on `127.0.0.1:8792`. Add `EXTRA_REVERSE="8792"` to the
config, restart the hook, and add a **URL** widget pointing at:

```text
http://127.0.0.1:8792/?v=1
```

PhoneBox keeps URL widgets loaded and does not refresh them on page switches.
When the hub changes, bump `v` (`?v=2`) in the widget. The `v` parameter is only
a cache-buster; the hub ignores it.

## 8. Updating

```bash
git pull
install -Dm644 widgets/*.html ~/.local/share/phonebox-widgets/
install -Dm755 server/phone_audio_server.py ~/.local/share/phone-audio/
install -Dm644 server/widget.html ~/.local/share/phone-audio/
install -Dm755 scripts/phone-usb-hook ~/.local/bin/
install -Dm644 systemd/*.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user restart phone-audio.service phone-usb-hook.service
```

Then re-paste any widget whose HTML changed into PhoneBox. The app does not
read the files from disk.

## 9. Uninstall

```bash
systemctl --user disable --now phone-audio.service phone-usb-hook.service
rm -f ~/.local/bin/phone-usb-hook
rm -f ~/.config/systemd/user/{phone-audio,phone-usb-hook}.service
rm -f ~/.local/share/phone-audio/{phone_audio_server.py,widget.html}
rm -f ~/.local/share/phonebox-widgets/{clock,smooth,topcpu,procs}.html
rm -rf ~/.config/phonebox-dashboard
systemctl --user daemon-reload
```

Remove the custom widgets and pages in PhoneBox separately.
