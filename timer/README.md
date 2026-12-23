# Nightly timer

GitHub's own timer started the nightly scan more than seven hours late on 22 December 2026, and not at all by noon the next day. So a cron job on the owner's hosting starts it: `start-scan.php`, every hour. The script looks at the clock itself (Dutch time, between 5:00 and 9:59), so the hosting's time zone doesn't matter, and starts the scan only if none was started since 3:00. If GitHub can't be reached, it tries again an hour later. A scan that failed is not repeated.

With one exception: if the home board was offline during the scan, so that Pathé was missed (`boardOffline` in `data/status.json`), the script asks every hour until 21:59 to read Pathé alone again (input `again`). GitHub first asks the mailbox whether the board is back and stops at once if it isn't. Two real retries a day at most, and none when Pathé itself refused.

`.github/workflows/nightly.yml` stays as the backup. If it fires after today's data is in, the scan stops at once (job `wanted` in `update-showtimes.yml`), or reads Pathé again in the case above.

## Setup

1. **Token.** On GitHub, signed in as the repository's owner: Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token. Repository access: *Only select repositories*, `bioscoopradar`. Repository permissions: *Actions: Read and write*, nothing else. (*Metadata: Read-only* is added by itself.)
2. **Files.** Over SSH, in a folder the web server doesn't serve:

   ```bash
   cd ~/private && python3 -c "import urllib.request as u; u.urlretrieve('https://raw.githubusercontent.com/claude-payjeff/bioscoopradar/main/timer/start-scan.php', 'start-scan.php')"
   ```

   ```bash
   cd ~/private && touch bioscoopradar-github-token.txt && chmod 600 bioscoopradar-github-token.txt && nano bioscoopradar-github-token.txt
   ```

   Paste the token as the only line.
3. **Test**, without starting anything:

   ```bash
   php ~/private/start-scan.php check
   ```
4. **Cron job**, every hour at minute 7: `7 * * * *`, with the full paths of PHP and the script, e.g. `/usr/bin/php /home/you/private/start-scan.php`.

The script prints something only when it goes wrong, for example when the token has expired. Most hostings email what a cron job prints.
