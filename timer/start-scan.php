<?php
// Starts the nightly showtimes scan on GitHub. Run every hour by a cron job on the owner's
// hosting, because GitHub's own timer can be many hours late. See README.md in this folder.
//
//   php start-scan.php         start the scan if it is due; prints only when something is wrong
//   php start-scan.php check   test the token without starting anything
//
// The GitHub token is the only line in bioscoopradar-github-token.txt, next to this file. Keep
// both in a folder the web server doesn't serve.

if (isset($_SERVER['REMOTE_ADDR'])) {   // opened through a website: do nothing
    http_response_code(404);
    exit;
}

const WORKFLOW = '/repos/claude-payjeff/bioscoopradar/actions/workflows/update-showtimes.yml';
const FIRST_HOUR = 5;    // Dutch time, whatever clock the hosting uses
const LAST_HOUR = 9;     // after this, a missed night is left to GitHub's own timer

function stop(string $message): void
{
    echo "Bioscoopradar timer: $message\n";
    exit(1);
}

function github(string $method, string $path, string $token, ?array $body = null): array
{
    $curl = curl_init((getenv('BIOSCOOPRADAR_TEST_API') ?: 'https://api.github.com') . $path);
    curl_setopt_array($curl, [
        CURLOPT_CUSTOMREQUEST => $method,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_TIMEOUT => 30,
        CURLOPT_HTTPHEADER => ["Authorization: Bearer $token", 'Accept: application/vnd.github+json',
            'X-GitHub-Api-Version: 2022-11-28', 'User-Agent: bioscoopradar-timer', 'Content-Type: application/json'],
    ]);
    if ($body !== null) {
        curl_setopt($curl, CURLOPT_POSTFIELDS, json_encode($body));
    }
    $answer = curl_exec($curl);
    if ($answer === false) {
        stop('could not reach GitHub (' . curl_error($curl) . ').');
    }
    return [curl_getinfo($curl, CURLINFO_RESPONSE_CODE), json_decode($answer, true) ?: []];
}

function explain(int $code): string
{
    if ($code === 401) {
        return 'GitHub does not accept the token (wrong or expired). Make a new one.';
    }
    if ($code === 403 || $code === 404) {
        return 'the token may not start the scan. It needs "Actions: Read and write" for bioscoopradar.';
    }
    return "GitHub answered with error $code.";
}

if (!function_exists('curl_init')) {
    stop('this PHP has no curl extension; ask the hosting to turn it on.');
}
$token = trim((string) @file_get_contents(__DIR__ . '/bioscoopradar-github-token.txt'));
if ($token === '') {
    stop('no token found in bioscoopradar-github-token.txt, next to this script.');
}

if (($argv[1] ?? '') === 'check') {
    // A branch that doesn't exist: GitHub checks the token first and then refuses (422), so nothing starts.
    [$code] = github('POST', WORKFLOW . '/dispatches', $token, ['ref' => 'timer-check-no-such-branch']);
    if ($code !== 422) {
        stop(explain($code));
    }
    echo "All good: the token works and may start the scan. Nothing was started.\n";
    exit(0);
}

$now = new DateTimeImmutable(getenv('BIOSCOOPRADAR_TEST_NOW') ?: 'now');
$now = $now->setTimezone(new DateTimeZone('Europe/Amsterdam'));
$hour = (int) $now->format('G');
if ($hour < FIRST_HOUR || $hour > LAST_HOUR) {
    exit(0);
}

// One scan a night, however it was started. A failed one isn't repeated: that would ask the cinemas'
// sites for everything again. Only a scan that never started is tried again next hour.
$since = $now->setTime(3, 0)->setTimezone(new DateTimeZone('UTC'))->format('Y-m-d\TH:i:s\Z');
[$code, $runs] = github('GET', WORKFLOW . '/runs?per_page=20&created=' . rawurlencode(">=$since"), $token);
if ($code !== 200 || !isset($runs['workflow_runs'])) {
    stop(explain($code));
}
foreach ($runs['workflow_runs'] as $run) {
    if (!in_array($run['conclusion'] ?? null, ['cancelled', 'startup_failure'], true)) {
        exit(0);
    }
}
[$code] = github('POST', WORKFLOW . '/dispatches', $token, ['ref' => 'main']);
if ($code !== 204 && $code !== 200) {
    stop(explain($code));
}
