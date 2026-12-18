#!/usr/bin/env python3
"""Phone speaker control: the laptop's "Telefon" output plays on the phone.

The sound itself goes laptop PipeWire --(module-tunnel-sink)--> 127.0.0.1:14713 --(adb forward)-->
the phone's PulseAudio in Termux (runit service `pulse`, port 4713) --> Android AAudio.
This server only switches that on and off, and sets the phone's own volume. It listens on
127.0.0.1:8791; the PhoneBox widget reaches it through `adb reverse tcp:8791 tcp:8791`.

  GET  /status  {"on": bool, "phone": bool, "default": "<sink name>"}
  POST /on      create the "Telefon" output and make it the default (remembers the previous one)
  POST /off     switch back to the previous output and remove "Telefon"
  GET  /volume  {"level": n, "max": m, "source": "laptop" | "phone"}
  POST /volume?level=N | ?step=+1/-1 | ?mute=toggle
  GET  /procs   the laptop's apps right now, for the PhoneBox Top CPU box and the İşlemler page:
                {"total": %, "apps": [top 10 by CPU: {"name", "count", "cpu" (% of all cores), "memMb"}],
                 "all": [the 60 biggest by CPU or memory, same shape], "cores", "load": [1, 5, 15 min],
                 "procs", "mhz", "mem": {"usedGb", "totalGb", "availGb", "cacheGb", "swapUsedGb", "swapTotalGb"}}

Volume: while "Telefon" is on, the phone's own volume is held at maximum and the laptop's "Telefon"
volume (keyboard keys, the sound menu) is the only control; /volume then reads and sets that, so the
PhoneBox bar, the laptop and the phone all agree. When it is turned off, the phone's volume goes back.

A watchdog switches back to the laptop if the phone's sound server goes away (unplugged, Termux closed).

Environment:
  PHONEBOX_SERIAL  adb serial of the phone; needed for speaker/volume control and the
                   reverse-tunnel keeper (/procs works without it)
  PHONEBOX_ADB     path to the adb binary (default: the first adb on PATH)
"""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

HOST, PORT = "127.0.0.1", 8791
SINK = "phone_out"
ADB = os.environ.get("PHONEBOX_ADB") or shutil.which("adb") or os.path.expanduser("~/Android/Sdk/platform-tools/adb")
SERIAL = os.environ.get("PHONEBOX_SERIAL", "")
LOCAL_PULSE_PORT, PHONE_PULSE_PORT = 14713, 4713
PHONE_PULSE = f"tcp:127.0.0.1:{LOCAL_PULSE_PORT}"
TUNNEL_LATENCY_MS = 600  # the phone-side buffer ends up about a third of this (~200 ms)
MUSIC_STREAM = "3"

lock = threading.Lock()
state = {"previous": None, "phone_before": None}
volume_state = {"before_mute": None}


def run(cmd: list, timeout: float = 8) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def pactl(*args: str) -> str:
    return run(["pactl", *args]).stdout.strip()


def adb(*args: str, timeout: float = 8) -> subprocess.CompletedProcess:
    cmd = [ADB, *(["-s", SERIAL] if SERIAL else []), *args]
    return run(cmd, timeout=timeout)


def default_sink() -> str:
    return pactl("get-default-sink")


def sink_names() -> list:
    return [line.split("\t")[1] for line in pactl("list", "short", "sinks").splitlines() if "\t" in line]


def tunnel_modules() -> list:
    return [line.split("\t")[0] for line in pactl("list", "short", "modules").splitlines()
            if "module-tunnel-sink" in line and f"sink_name={SINK}" in line]


def phone_reachable() -> bool:
    """Is the phone's PulseAudio answering through the USB forward?"""
    try:
        adb("forward", f"tcp:{LOCAL_PULSE_PORT}", f"tcp:{PHONE_PULSE_PORT}", timeout=5)
        return run(["pactl", "-s", PHONE_PULSE, "info"], timeout=4).returncode == 0
    except subprocess.TimeoutExpired:
        return False


def turn_on() -> dict:
    with lock:
        if not phone_reachable():
            return {"error": "phone sound server not reachable (is the phone plugged in and Termux running?)"}
        if SINK not in sink_names():
            pactl("load-module", "module-tunnel-sink", f"server={PHONE_PULSE}", "sink=android",
                  f"sink_name={SINK}", f"latency_msec={TUNNEL_LATENCY_MS}",
                  "sink_properties=device.description=Telefon")
            for _ in range(20):  # the sink appears once the tunnel has connected
                if SINK in sink_names():
                    break
                time.sleep(0.1)
        current = default_sink()
        if current != SINK:
            state["previous"] = current
        pactl("set-default-sink", SINK)
        # the laptop's volume is the control now: the phone plays at full volume
        phone = get_phone_volume()
        if "error" not in phone:
            if state["phone_before"] is None:
                state["phone_before"] = phone["level"]
            phone_volume_cmd("--set", str(phone["max"]))
    return status()


def turn_off() -> dict:
    with lock:
        if default_sink() == SINK:
            prev = state["previous"]
            if not prev or prev == SINK or prev not in sink_names():
                prev = next((s for s in sink_names() if s != SINK), None)
            if prev:
                pactl("set-default-sink", prev)
        for mod in tunnel_modules():
            pactl("unload-module", mod)
        if state["phone_before"] is not None:
            try:
                phone_volume_cmd("--set", str(state["phone_before"]))
            except subprocess.TimeoutExpired:
                pass
            state["phone_before"] = None
    return status()


def status() -> dict:
    d = default_sink()
    return {"on": d == SINK, "phone": SINK in sink_names(), "default": d}


def watchdog() -> None:
    """If "Telefon" is on but the phone stopped answering, go back to the laptop's output."""
    while True:
        time.sleep(5)
        try:
            if tunnel_modules() and not phone_reachable():
                print("phone sound server gone: switching back to the laptop", flush=True)
                turn_off()
        except Exception as e:  # keep watching whatever happens
            print(f"watchdog: {e}", flush=True)


def reverse_keeper() -> None:
    """Keep the phone's reverse to this server alive across USB reconnects and boot races."""
    while True:
        try:
            if f"tcp:{PORT} " not in adb("reverse", "--list", timeout=5).stdout:
                adb("reverse", f"tcp:{PORT}", f"tcp:{PORT}", timeout=5)
        except Exception as e:  # phone unplugged or adb busy: retry next round
            print(f"reverse keeper: {e}", flush=True)
        time.sleep(10)


# ---- the phone's own media volume ----
def phone_volume_cmd(*args: str) -> str:
    r = adb("shell", "cmd", "media_session", "volume", "--stream", MUSIC_STREAM, *args)
    return r.stdout + r.stderr


def get_phone_volume() -> dict:
    m = re.search(r"volume is (\d+) in range \[(\d+)\.\.(\d+)\]", phone_volume_cmd("--get"))
    if not m:
        return {"error": "phone not reachable over USB"}
    return {"level": int(m.group(1)), "max": int(m.group(3)), "source": "phone"}


def get_laptop_volume() -> dict:
    m = re.search(r"(\d+)%", pactl("get-sink-volume", SINK))
    muted = "yes" in pactl("get-sink-mute", SINK)
    pct = min(100, int(m.group(1))) if m else 0
    return {"level": 0 if muted else pct, "max": 100, "source": "laptop", "muted": muted}


def get_volume() -> dict:
    return get_laptop_volume() if default_sink() == SINK else get_phone_volume()


def set_volume(query: dict) -> dict:
    if default_sink() == SINK:
        if query.get("mute") == "toggle":
            pactl("set-sink-mute", SINK, "toggle")
        else:
            if get_laptop_volume()["muted"]:
                pactl("set-sink-mute", SINK, "0")
            if "level" in query:
                pactl("set-sink-volume", SINK, f"{max(0, min(100, int(query['level'])))}%")
            elif "step" in query:
                step = 5 * int(query["step"])
                cur = int(re.search(r"(\d+)%", pactl("get-sink-volume", SINK)).group(1))
                pactl("set-sink-volume", SINK, f"{max(0, min(100, cur + step))}%")
        time.sleep(0.15)  # PipeWire applies the change a moment later
        return get_laptop_volume()
    return set_phone_volume(query)


def set_phone_volume(query: dict) -> dict:
    cur = get_phone_volume()
    if "error" in cur:
        return cur
    level, top = cur["level"], cur["max"]
    if "level" in query:
        level = int(query["level"])
    elif "step" in query:
        level += int(query["step"])
    elif query.get("mute") == "toggle":
        if level > 0:
            volume_state["before_mute"], level = level, 0
        else:
            level = volume_state["before_mute"] or max(1, top // 2)
    level = max(0, min(top, level))
    phone_volume_cmd("--set", str(level))
    return get_phone_volume()


# ---- the laptop's busiest apps (sampled from /proc every 2 s) ----
CLK_TCK = os.sysconf("SC_CLK_TCK")
NCPU = os.cpu_count() or 1
procs_state = {"total": 0.0, "apps": []}
PRETTY = {"brave": "Brave", "Hyprland": "Hyprland", "ghostty": "Ghostty", "qs": "Quickshell", "claude": "Claude Code", "node": "Node", "python3": "Python",
          "pipewire": "PipeWire", "pipewire-pulse": "PipeWire Pulse", "wireplumber": "WirePlumber", "PhoneBoxAgent": "PhoneBox", "chromium": "Chromium"}


def _ticks() -> dict:
    out = {}
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/stat") as f:
                raw = f.read()
            comm = raw[raw.index("(") + 1:raw.rindex(")")]
            fields = raw[raw.rindex(")") + 2:].split()
            out[pid] = (comm, int(fields[11]) + int(fields[12]), int(fields[21]))  # name, CPU ticks, resident pages
        except (OSError, ValueError, IndexError):
            pass
    return out


def _cpu_total() -> tuple:
    with open("/proc/stat") as f:
        parts = [int(x) for x in f.readline().split()[1:]]
    idle = parts[3] + parts[4]
    return sum(parts), idle


PAGE = os.sysconf("SC_PAGE_SIZE")


def _system() -> dict:
    """memory, load and clock speed, for the İşlemler page"""
    out = {"cores": NCPU}
    try:
        mi = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                mi[k] = int(v.split()[0]) / 1048576  # kB → GB
        out["mem"] = {
            "totalGb": round(mi["MemTotal"], 2),
            "availGb": round(mi["MemAvailable"], 2),
            "usedGb": round(mi["MemTotal"] - mi["MemAvailable"], 2),
            "cacheGb": round(mi.get("Cached", 0) + mi.get("Buffers", 0) + mi.get("SReclaimable", 0), 2),
            "swapTotalGb": round(mi.get("SwapTotal", 0), 2),
            "swapUsedGb": round(mi.get("SwapTotal", 0) - mi.get("SwapFree", 0), 2),
        }
        with open("/proc/loadavg") as f:
            out["load"] = [float(x) for x in f.read().split()[:3]]
        with open("/proc/cpuinfo") as f:
            mhz = [float(l.split(":")[1]) for l in f if l.startswith("cpu MHz")]
        if mhz:
            out["mhz"] = round(sum(mhz) / len(mhz))
    except (OSError, ValueError, KeyError):
        pass
    return out


def proc_sampler() -> None:
    before, (tot0, idle0) = _ticks(), _cpu_total()
    while True:
        time.sleep(2)
        now, (tot1, idle1) = _ticks(), _cpu_total()
        span = max(1, tot1 - tot0)  # all cores' ticks in the interval
        apps = {}
        for pid, (comm, t, rss) in now.items():
            name = PRETTY.get(comm.split("/")[0], comm.split("/")[0])
            if name.startswith("kworker"):
                continue
            a = apps.setdefault(name, {"name": name, "count": 0, "cpu": 0.0, "memMb": 0.0})
            a["count"] += 1
            a["memMb"] += rss * PAGE / 1048576
            prev = before.get(pid)
            if prev is not None and prev[0] == comm:
                a["cpu"] += 100.0 * (t - prev[1]) / span
        for a in apps.values():
            a["cpu"] = round(a["cpu"], 1)
            a["memMb"] = round(a["memMb"])
        by_cpu = sorted(apps.values(), key=lambda a: -a["cpu"])
        by_mem = sorted(apps.values(), key=lambda a: -a["memMb"])
        keep = {a["name"]: a for a in by_cpu[:30] + by_mem[:30]}
        procs_state["total"] = round(100.0 * (1 - (idle1 - idle0) / span), 1)
        procs_state["apps"] = by_cpu[:10]
        procs_state["all"] = list(keep.values())
        procs_state["procs"] = len(now)
        procs_state.update(_system())
        before, tot0, idle0 = now, tot1, idle1


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def json(self, obj, code=200) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.end_headers()

    def do_GET(self):
        path = urlsplit(self.path).path
        try:
            if path == "/status":
                return self.json(status())
            if path == "/volume":
                return self.json(get_volume())
            if path == "/procs":
                return self.json(procs_state)
        except subprocess.TimeoutExpired:
            return self.json({"error": "timeout"}, 504)
        self.json({"error": "not found"}, 404)

    def do_POST(self):
        parts = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        try:
            if parts.path == "/on":
                return self.json(turn_on())
            if parts.path == "/off":
                return self.json(turn_off())
            if parts.path == "/volume":
                return self.json(set_volume(query))
        except (ValueError, subprocess.TimeoutExpired):
            return self.json({"error": "bad request or timeout"}, 400)
        self.json({"error": "not found"}, 404)


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    threading.Thread(target=watchdog, daemon=True).start()
    threading.Thread(target=reverse_keeper, daemon=True).start()
    threading.Thread(target=proc_sampler, daemon=True).start()

    def stop(*_):
        # leave "Telefon" as it is: the tunnel works without this server, and a restart shouldn't cut the sound
        sys.exit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    print(f"phone speaker control on http://{HOST}:{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
