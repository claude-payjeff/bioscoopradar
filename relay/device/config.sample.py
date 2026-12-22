# Copy to config.py, fill in, and copy both to the board (see relay/README.md).

WIFI_SSID = "your-wifi-name"
WIFI_PASSWORD = "your-wifi-password"

# The full address of the mailbox's index.php on your website.
MAILBOX_URL = "https://payjeff.com/bioscoopradar-relay/index.php"

# The device key from the mailbox's config.php (not the client key).
DEVICE_KEY = ""

# Many small ESP32-C3 boards ("Super Mini") drop Wi-Fi at full power.
# If it keeps reconnecting, try 8.5 (dBm). None = the board's default.
WIFI_TXPOWER = None

# False: always awake, so it doesn't matter when GitHub starts the nightly update (it was once
# 7 hours late). Costs about 0.5 W.
# True: deep sleep between the daily runs. The board wakes at WAKE_UTC (UTC), goes back to sleep
# 10 minutes after the work stops, and after AWAKE_MINUTES at the latest; an update that GitHub
# starts outside that window gets no Pathé.
SLEEP = False
WAKE_UTC = "03:50"
AWAKE_MINUTES = 110

# The board's own LED is on while it is awake and off while it sleeps.
# 8 is the blue LED on the ESP32-C3 SuperMini; None = leave the LED alone.
LED_PIN = 8
