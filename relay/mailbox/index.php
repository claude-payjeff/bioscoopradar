<?php
/*
 * Bioscoopradar relay mailbox.
 *
 * A tiny job queue between the daily GitHub workflow and a relay device on a
 * home connection (sites like Pathé refuse requests from cloud servers):
 *
 *   GitHub  --enqueue URLs-->  mailbox  <--take URLs / put answers--  device
 *   GitHub  <--status / results / clear--  mailbox
 *
 * Neither side ever connects to the other, and the device only connects
 * outward. Only URLs under ALLOWED prefixes (see config.php) are accepted.
 *
 * Auth: header "X-Relay-Key". The client key (GitHub) and the device key are
 * different, so each can only do its own half of the job.
 */
declare(strict_types=1);

$config = require __DIR__ . '/config.php';
const LEASE_SECONDS = 300;      // a job taken but not answered is handed out again after this
const KEEP_SECONDS = 2 * 86400; // jobs older than this are deleted
const MAX_URLS = 20000;
const MAX_TAKE = 50;

function reply(int $code, array $data): void {
    http_response_code($code);
    header('Content-Type: application/json');
    header('Cache-Control: no-store');
    echo json_encode($data, JSON_UNESCAPED_SLASHES), "\n";
    exit;
}

function db(array $config): PDO {
    $pdo = new PDO('sqlite:' . $config['db_path']);
    $pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
    $pdo->exec('PRAGMA busy_timeout = 10000');
    $pdo->exec('CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, batch TEXT NOT NULL, url TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT \'pending\', leased_at INTEGER, status INTEGER,
        created INTEGER NOT NULL, done_at INTEGER)');
    $pdo->exec('CREATE INDEX IF NOT EXISTS jobs_batch ON jobs (batch, id)');
    $pdo->exec('CREATE INDEX IF NOT EXISTS jobs_state ON jobs (state, id)');
    $pdo->exec('CREATE TABLE IF NOT EXISTS parts (job_id INTEGER NOT NULL, part INTEGER NOT NULL,
        data BLOB NOT NULL, PRIMARY KEY (job_id, part))');
    $pdo->exec('CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)');
    return $pdo;
}

function allowed_url(string $url, array $prefixes): bool {
    if (strlen($url) > 500 || strpos($url, '..') !== false || strpos($url, '@') !== false) return false;
    if (!preg_match('#^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?/[A-Za-z0-9/_\-.%?=&,:+]*$#', $url)) return false;
    foreach ($prefixes as $p) {
        if (strncmp($url, $p, strlen($p)) === 0) return true;
    }
    return false;
}

function valid_batch($batch): string {
    if (!is_string($batch) || !preg_match('/^[A-Za-z0-9_-]{1,64}$/', $batch)) reply(400, ['error' => 'bad batch']);
    return $batch;
}

$action = $_GET['action'] ?? '';
$key = $_SERVER['HTTP_X_RELAY_KEY'] ?? '';
$deviceActions = ['take', 'put'];
$clientActions = ['enqueue', 'status', 'results', 'clear'];
if (in_array($action, $deviceActions, true)) {
    $ok = $config['device_key'] !== '' && hash_equals($config['device_key'], $key);
} elseif (in_array($action, $clientActions, true)) {
    $ok = $config['client_key'] !== '' && hash_equals($config['client_key'], $key);
} else {
    reply(404, ['error' => 'unknown action']);
}
if (!$ok) reply(403, ['error' => 'bad key']);
if (strlen($config['device_key']) < 20 || strlen($config['client_key']) < 20 || $config['device_key'] === $config['client_key']) {
    reply(500, ['error' => 'set two different keys of 20+ characters in config.php']);
}

try {
    $pdo = db($config);
} catch (Throwable $e) {
    // Usually: db_path's folder doesn't exist or isn't writable, or PHP lacks pdo_sqlite.
    reply(500, ['error' => 'database: ' . $e->getMessage()]);
}
$now = time();

switch ($action) {
case 'enqueue':
    $in = json_decode(file_get_contents('php://input') ?: '', true);
    $batch = valid_batch($in['batch'] ?? null);
    $urls = $in['urls'] ?? null;
    if (!is_array($urls) || count($urls) === 0 || count($urls) > MAX_URLS) reply(400, ['error' => 'bad urls']);
    foreach ($urls as $u) {
        if (!is_string($u) || !allowed_url($u, $config['allowed_prefixes'])) reply(400, ['error' => 'url not allowed', 'url' => $u]);
    }
    $pdo->exec('BEGIN IMMEDIATE');
    $old = $pdo->prepare('DELETE FROM parts WHERE job_id IN (SELECT id FROM jobs WHERE created < ?)');
    $old->execute([$now - KEEP_SECONDS]);
    $pdo->prepare('DELETE FROM jobs WHERE created < ?')->execute([$now - KEEP_SECONDS]);
    $ins = $pdo->prepare('INSERT INTO jobs (batch, url, created) VALUES (?, ?, ?)');
    foreach ($urls as $u) $ins->execute([$batch, $u, $now]);
    $pdo->exec('COMMIT');
    reply(200, ['queued' => count($urls)]);

case 'take':
    $n = max(1, min(MAX_TAKE, (int)($_GET['n'] ?? 10)));
    $pdo->exec('BEGIN IMMEDIATE');
    $pdo->prepare('INSERT OR REPLACE INTO meta (k, v) VALUES (\'device_seen\', ?)')->execute([(string)$now]);
    $sel = $pdo->prepare('SELECT id, url FROM jobs WHERE state = \'pending\' OR (state = \'leased\' AND leased_at < ?)
                          ORDER BY id LIMIT ' . $n);
    $sel->execute([$now - LEASE_SECONDS]);
    $jobs = $sel->fetchAll(PDO::FETCH_ASSOC);
    $upd = $pdo->prepare('UPDATE jobs SET state = \'leased\', leased_at = ? WHERE id = ?');
    foreach ($jobs as &$j) { $j['id'] = (int)$j['id']; $upd->execute([$now, $j['id']]); }
    $pdo->exec('COMMIT');
    // utc_sod (seconds since midnight UTC) lets the device time its deep sleep.
    $utc = gmdate('H:i:s', $now);
    [$hh, $mm, $ss] = array_map('intval', explode(':', $utc));
    reply(200, ['jobs' => $jobs, 'wait' => $jobs ? 0 : 60, 'utc_sod' => $hh * 3600 + $mm * 60 + $ss]);

case 'put':
    // Body: records of one JSON header line {"id","part","last","status","len"} followed by len raw bytes.
    $body = file_get_contents('php://input') ?: '';
    $pos = 0; $saved = 0; $len = strlen($body);
    $pdo->exec('BEGIN IMMEDIATE');
    $exists = $pdo->prepare('SELECT state FROM jobs WHERE id = ?');
    $clear = $pdo->prepare('DELETE FROM parts WHERE job_id = ?');
    $insPart = $pdo->prepare('INSERT OR REPLACE INTO parts (job_id, part, data) VALUES (?, ?, ?)');
    $done = $pdo->prepare('UPDATE jobs SET state = \'done\', status = ?, done_at = ? WHERE id = ?');
    while ($pos < $len) {
        $nl = strpos($body, "\n", $pos);
        if ($nl === false) break;
        $h = json_decode(substr($body, $pos, $nl - $pos), true);
        if (!is_array($h) || !isset($h['id'], $h['part'], $h['len'])) { $pdo->exec('ROLLBACK'); reply(400, ['error' => 'bad record header']); }
        $data = substr($body, $nl + 1, (int)$h['len']);
        if (strlen($data) !== (int)$h['len']) { $pdo->exec('ROLLBACK'); reply(400, ['error' => 'short record']); }
        $pos = $nl + 1 + (int)$h['len'];
        $exists->execute([(int)$h['id']]);
        if ($exists->fetchColumn() === false) continue;   // job was cleared meanwhile
        if ((int)$h['part'] === 0) $clear->execute([(int)$h['id']]);
        $insPart->bindValue(1, (int)$h['id'], PDO::PARAM_INT);
        $insPart->bindValue(2, (int)$h['part'], PDO::PARAM_INT);
        $insPart->bindValue(3, $data, PDO::PARAM_LOB);
        $insPart->execute();
        if (!empty($h['last'])) $done->execute([(int)($h['status'] ?? 0), $now, (int)$h['id']]);
        $saved++;
    }
    $pdo->exec('COMMIT');
    reply(200, ['saved' => $saved]);

case 'status':
    $batch = valid_batch($_GET['batch'] ?? null);
    $q = $pdo->prepare('SELECT state, COUNT(*) FROM jobs WHERE batch = ? GROUP BY state');
    $q->execute([$batch]);
    $counts = ['pending' => 0, 'leased' => 0, 'done' => 0];
    foreach ($q->fetchAll(PDO::FETCH_NUM) as [$s, $c]) $counts[$s] = (int)$c;
    $seen = $pdo->query('SELECT v FROM meta WHERE k = \'device_seen\'')->fetchColumn();
    reply(200, $counts + ['total' => array_sum($counts), 'device_seen' => $seen === false ? null : (int)$seen, 'now' => $now]);

case 'results':
    // NDJSON, one finished job per line, ordered by id; page with ?after=<last id>.
    $batch = valid_batch($_GET['batch'] ?? null);
    $after = (int)($_GET['after'] ?? 0);
    $budget = 4 * 1024 * 1024;
    $q = $pdo->prepare('SELECT id, url, status FROM jobs WHERE batch = ? AND state = \'done\' AND id > ? ORDER BY id LIMIT 2000');
    $q->execute([$batch, $after]);
    $parts = $pdo->prepare('SELECT data FROM parts WHERE job_id = ? ORDER BY part');
    header('Content-Type: application/x-ndjson');
    header('Cache-Control: no-store');
    $sent = 0;
    foreach ($q->fetchAll(PDO::FETCH_ASSOC) as $row) {
        $parts->execute([(int)$row['id']]);
        $body = implode('', $parts->fetchAll(PDO::FETCH_COLUMN));
        $line = json_encode(['id' => (int)$row['id'], 'url' => $row['url'], 'status' => (int)$row['status'], 'body' => $body],
                            JSON_UNESCAPED_SLASHES | JSON_INVALID_UTF8_SUBSTITUTE);
        echo $line, "\n";
        $sent += strlen($line);
        if ($sent > $budget) break;
    }
    exit;

case 'clear':
    $batch = valid_batch($_GET['batch'] ?? null);
    $pdo->exec('BEGIN IMMEDIATE');
    $pdo->prepare('DELETE FROM parts WHERE job_id IN (SELECT id FROM jobs WHERE batch = ?)')->execute([$batch]);
    $pdo->prepare('DELETE FROM jobs WHERE batch = ?')->execute([$batch]);
    $pdo->exec('COMMIT');
    reply(200, ['cleared' => $batch]);
}
