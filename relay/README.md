# Home relay for sites that block cloud servers

Pathé and Kinepolis refuse requests from cloud networks: GitHub's servers, and ordinary web
hosting too. A home internet connection gets through. The relay lets the daily
GitHub workflow fetch their data through a small device at home, an
**ESP32-C3** running MicroPython, without opening anything at home to the
internet:

```
GitHub workflow ──puts URLs──▶ mailbox (PHP, on payjeff.com) ◀──takes URLs, returns answers── ESP32-C3 at home ──▶ www.pathe.nl
GitHub workflow ◀──collects answers── mailbox
```

- **The device only connects outward.** It asks the mailbox for work, so no port forwarding is needed and nothing at home can be reached from outside.
- **It fetches only `https://www.pathe.nl/api/…` and Kinepolis's programme (`https://kinepolisweb-programmation.kinepolis.com/api/Programmation/…`).** This allowlist is hard-coded in `device/relay.py`. Whatever the mailbox asks, the device can't be used to fetch anything else, on the internet or on your home network. The mailbox checks the same list.
- **Two separate keys.** The workflow's key can only queue and collect; the device's key can only take and answer.
- **No GitHub credentials** live on the device or the website.
- **It is always awake** and asks the mailbox for work about once a minute. GitHub can start the nightly update hours late (planned for 04:19 UTC, started at 11:34 on 22 December 2026), so a fixed wake-up time would miss it.

If the device is offline, the workflow notices within a few minutes. It keeps the previous Pathé and Kinepolis showtimes and reports it in `data/status.json`.

Kinepolis sends the programme of all its Dutch cinemas in one answer of a few MB. The device accepts up to 4 MB from Kinepolis (2 MB from Pathé), but never more than its flash has free for the spool file.

Known limitation: the device doesn't check the TLS certificates of the mailbox
or of Pathé (MicroPython has no certificate store). Someone who could intercept
your home connection could read the device key and feed in fake showtimes.
They couldn't make the device fetch anything else.

## 1. Make two keys

On your Mac, run this twice and keep both results:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(24))"
```

The first is the **client key** (for GitHub), the second the **device key**.

## 2. Mailbox on the website

The website needs PHP 7.4 or newer (8.x is fine) with SQLite. Most hosts have it.

Many hosts have two folders in your home directory: a public one (often `www` or `public_html`) and a private one the web server doesn't serve (often `private`). The mailbox goes in the public one; its database goes in the private one. Over SSH:

```bash
mkdir -p ~/www/bioscoopradar-relay && cd ~/www/bioscoopradar-relay
```

```bash
python3 -c "import urllib.request as u; [u.urlretrieve('https://raw.githubusercontent.com/claude-payjeff/bioscoopradar/main/relay/mailbox/' + f, f) for f in ('index.php', '.htaccess', 'config.sample.php')]"
```

Get the full path of the private folder; you need it in a moment:

```bash
cd ~/private && pwd
```

Then make the config:

```bash
cd ~/www/bioscoopradar-relay && cp config.sample.php config.php && nano config.php
```

Fill in `client_key` and `device_key`. Set `db_path` to that private path plus `/bioscoopradar-relay.sqlite`, e.g. `/home/you/private/bioscoopradar-relay.sqlite`. In nano, save with Ctrl-O then Enter, and quit with Ctrl-X.

Check it from your Mac. The first command should print JSON with `"total":0`; an `error` here says what's wrong. The second should print `{"error":"bad key"}`:

```bash
curl -s -H "X-Relay-Key: CLIENT_KEY" "https://payjeff.com/bioscoopradar-relay/index.php?action=status&batch=test"
```

```bash
curl -s "https://payjeff.com/bioscoopradar-relay/index.php?action=status&batch=test"
```

And this should be refused (403), or at least show nothing (PHP runs it and prints nothing):

```bash
curl -s -w "\n%{http_code}\n" https://payjeff.com/bioscoopradar-relay/config.php
```

If `mkdir` is refused, or the first check returns your site's "page not found" instead of JSON, the domain is served from another folder. Some hosts give each subdomain its own folder inside `www` (`~/www/www` for www.example.com, `~/www/blog` for blog.example.com): look for the folder with your site's `index.html`, and use `~/www/www/bioscoopradar-relay` (or the equivalent) in the commands above.

## 3. GitHub secrets

In the repository: **Settings → Secrets and variables → Actions → New repository secret**, twice:

| Name | Value |
|---|---|
| `RELAY_URL` | the full mailbox address, e.g. `https://payjeff.com/bioscoopradar-relay/index.php` |
| `RELAY_CLIENT_KEY` | the client key |

## 4. The ESP32-C3

You need the board, a USB-C data cable (not a charge-only one) and your Mac. The board uses 2.4 GHz Wi-Fi only.

**Tools** (in the folder from the Pathé test):

```bash
cd ~/bioscoopradar && git pull && .venv/bin/pip install -q esptool mpremote
```

**MicroPython:** download the newest `.bin` under *Firmware (Releases)* from
https://micropython.org/download/ESP32_GENERIC_C3/ into `~/Downloads`. Then plug in the board and find its port:

```bash
ls /dev/cu.usb*
```

If nothing shows up, hold **BOOT**, press and release **RESET**, then release **BOOT**, and try again. Then flash (use your port and file name):

```bash
.venv/bin/python -m esptool --chip esp32c3 --port /dev/cu.usbmodem1101 erase_flash
```

```bash
.venv/bin/python -m esptool --chip esp32c3 --port /dev/cu.usbmodem1101 --baud 460800 write_flash 0 ~/Downloads/ESP32_GENERIC_C3-xxxx.bin
```

Press **RESET** afterwards.

**The relay:** make your config (Wi-Fi name and password, mailbox address, **device** key):

```bash
cp relay/device/config.sample.py relay/device/config.py && open -e relay/device/config.py
```

`config.py` is in `.gitignore`, so your Wi-Fi password never ends up in the repository. Copy the files to the board and restart it:

```bash
.venv/bin/mpremote connect auto fs cp relay/device/relay.py :relay.py + fs cp relay/device/config.py :config.py + fs cp relay/device/main.py :main.py + reset
```

**Watch it work:**

```bash
.venv/bin/mpremote connect auto repl
```

You should see `Wi-Fi ok` and then `idle; 0 jobs, 0 errors so far; next check in 60s`. Leave with Ctrl-].

## 5. First run

Start **Actions → Update showtimes → Run workflow** on GitHub. The board's log shows the rounds; the workflow's summary should list `pathe` with screenings, and `data/status.json` shows `"via": "relay"`.

## Updating to relay 1.3 (Kinepolis)

Relay 1.3 adds Kinepolis. Two small changes, on the website and on the board:

**1. Mailbox:** allow the Kinepolis address in `config.php` on the website. Over SSH:

```bash
nano ~/www/bioscoopradar-relay/config.php
```

Add this line under `'https://www.pathe.nl/api/',` (same indentation), then save with Ctrl-O, Enter, Ctrl-X:

```
        'https://kinepolisweb-programmation.kinepolis.com/api/Programmation/',
```

`index.php` itself hasn't changed.

**2. Board:** get the new `relay.py` and copy it over. Plug the board into the Mac and press **RESET** (it doesn't show up on USB while it sleeps), then within a minute:

```bash
cd ~/bioscoopradar && git pull
```

```bash
.venv/bin/mpremote connect auto fs cp relay/device/relay.py :relay.py + reset
```

`config.py` and `main.py` stay as they are. The board prints `bioscoopradar relay 1.3` when it starts (watch with `.venv/bin/mpremote connect auto repl`, leave with Ctrl-]). The next run (or **Actions → Update showtimes → Run workflow** while the board is awake) fetches Kinepolis; `data/status.json` then lists `kinepolis` with `"via": "relay"`.

## Switching a sleeping board to always awake

Plug the board into the Mac and press **RESET** (a sleeping board doesn't show up on USB). Get the new files:

```bash
cd ~/bioscoopradar && git pull
```

Change `SLEEP = True` to `SLEEP = False` in your own settings:

```bash
sed -i '' 's/^SLEEP = True/SLEEP = False/' relay/device/config.py && grep SLEEP relay/device/config.py
```

Copy both files to the board and restart it:

```bash
.venv/bin/mpremote connect auto fs cp relay/device/config.py :config.py + fs cp relay/device/main.py :main.py + reset
```

**Actions → Relay status → Run workflow** should say "It is awake now", at any time of day.

## Daily life

- **Power:** any USB charger.
- **Sleep (off by default):** see `SLEEP`, `WAKE_UTC` and `AWAKE_MINUTES` in `config.py`. `WAKE_UTC` is in UTC: 03:50 UTC is 04:50 in winter and 05:50 in summer. Keep it about half an hour before the nightly update (04:19 UTC, in `.github/workflows/nightly.yml`), because the sleep timer can drift a few minutes. The board corrects its clock from the mailbox every time it checks in; it has no clock of its own while asleep.
- **While asleep it doesn't appear on USB.** Press RESET to talk to it. To stop the relay (to copy new files), press Ctrl-C in the first 5 seconds after a reset; `mpremote fs cp` does this for you.
- **The watchdog** restarts the board after 2 minutes without progress, also when you sit at the `>>>` prompt. That's expected.
- **Wi-Fi drops on a small "Super Mini" board?** Set `WIFI_TXPOWER = 8.5` in `config.py`.
- **Testing without hardware:** `MICROPYTHON=/path/to/micropython python -m pytest tests/test_relay.py` runs the device code under MicroPython's Unix port against a local mailbox and a fake Pathé.
