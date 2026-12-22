# Starts the relay at power-on and after each deep sleep.
# Logs go to the USB serial port:  mpremote connect auto repl  (Ctrl-] to leave)
#
# Always awake (config.SLEEP = False, the normal setting): asks the mailbox for work about once a
# minute, day and night, and restarts itself once a day so nothing can stay stuck for long.
#
# Daily cycle (config.SLEEP = True):
#   wake at WAKE_UTC -> relay until the work is done -> deep sleep until tomorrow.
# After plugging in or pressing RESET it stays awake for AWAKE_MINUTES (handy
# for testing: reset, then start the workflow by hand), then joins the cycle.
# While asleep the board is not on USB: press RESET to talk to it again.
# The board's own LED (blue on the ESP32-C3 SuperMini, GPIO 8) is on while it is
# awake and off while it sleeps; the red power LED is always on.
import gc
import time

import machine
import network

import config
import relay

print("bioscoopradar relay", relay.VERSION, "- press Ctrl-C within 5 s to stop")
time.sleep(5)

# Restarts the board if anything hangs for 2 minutes. (Also after 2 minutes at
# the >>> prompt; that's expected.)
wdt = machine.WDT(timeout=120000)
wlan = network.WLAN(network.STA_IF)
woke_by_timer = machine.reset_cause() == machine.DEEPSLEEP_RESET
sleep_enabled = getattr(config, "SLEEP", False)
hh, mm = getattr(config, "WAKE_UTC", "04:00").split(":")
WAKE_SOD = int(hh) * 3600 + int(mm) * 60
AWAKE_S = getattr(config, "AWAKE_MINUTES", 100) * 60

# LED_PIN = None in config.py turns this off; the SuperMini's LED lights when the pin is low.
led = None
if getattr(config, "LED_PIN", 8) is not None:
    led = machine.Pin(getattr(config, "LED_PIN", 8), machine.Pin.OUT, value=0)


def ensure_network():
    if wlan.isconnected():
        return
    wlan.active(True)
    if config.WIFI_TXPOWER is not None:
        try:
            wlan.config(txpower=config.WIFI_TXPOWER)
        except Exception as e:
            print("txpower not set:", e)
    print("connecting to Wi-Fi", config.WIFI_SSID)
    wlan.connect(config.WIFI_SSID, config.WIFI_PASSWORD)
    for _ in range(80):  # up to 40 s: some routers take a while to hand out an address
        if wlan.isconnected():
            print("Wi-Fi ok:", wlan.ifconfig()[0])
            return
        wdt.feed()
        time.sleep(0.5)
    raise OSError("Wi-Fi did not connect")


def seconds_into_window(r):
    sod = r.utc_sod()
    return None if sod is None else (sod - WAKE_SOD) % 86400


def outside_window(r):
    # Only when woken by the timer: the sleep clock drifts a little, so an early
    # wake-up just goes back to sleep until the real start.
    if not woke_by_timer:
        return False
    into = seconds_into_window(r)
    return into is not None and into > AWAKE_S


def sleep_until_window(r):
    into = seconds_into_window(r)
    secs = 3600 if into is None else (86400 - into)  # no clock yet: try again in an hour
    secs = max(60, secs)
    print("deep sleep for %d min" % (secs // 60))
    wlan.active(False)
    if led:
        led.value(1)
    time.sleep(1)
    machine.deepsleep(secs * 1000)


try:
    r = relay.Relay(config.MAILBOX_URL, config.DEVICE_KEY, spool_path="/spool.bin", feed=wdt.feed)
    gc.collect()
    if sleep_enabled:
        why = r.run(ensure_network=ensure_network, max_awake_s=AWAKE_S, linger_s=600, idle_poll_s=20,
                    leave_when_idle=lambda: outside_window(r))
        print("stopping:", why)
        sleep_until_window(r)
    else:
        print("always awake: checking for work every minute")
        r.run(ensure_network=ensure_network, max_awake_s=86400)
        print("daily restart")
        time.sleep(1)
        machine.reset()
except Exception as e:  # run() handles its own errors; this is a last resort
    print("fatal:", repr(e))
    time.sleep(10)
    machine.reset()
