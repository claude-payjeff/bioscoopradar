<?php
// Copy to config.php and fill in. Make two different random keys, e.g. with:
//   python3 -c "import secrets; print(secrets.token_urlsafe(24))"
return [
    // Used by the GitHub workflow (GitHub secret RELAY_CLIENT_KEY).
    'client_key' => '',
    // Used by the relay device (DEVICE_KEY in the device's config.py).
    'device_key' => '',
    // Where the queue lives. Best outside your public web folder.
    'db_path' => __DIR__ . '/../../bioscoopradar-relay.sqlite',
    // The only URLs the relay will fetch.
    'allowed_prefixes' => [
        'https://www.pathe.nl/api/',
    ],
];
