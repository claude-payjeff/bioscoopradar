<?php
// Copy to config.php and fill in. Make two different random keys, e.g. with:
//   python3 -c "import secrets; print(secrets.token_urlsafe(24))"
return [
    // Used by the GitHub workflow (GitHub secret RELAY_CLIENT_KEY).
    'client_key' => '',
    // Used by the relay device (DEVICE_KEY in the device's config.py).
    'device_key' => '',
    // Where the queue lives: a full path to a file in a folder the web server
    // doesn't serve, e.g. your hosting's "private" folder. Find the full path
    // with:  cd ~/private && pwd
    'db_path' => '/full/path/to/private/bioscoopradar-relay.sqlite',
    // The only URLs the relay will fetch.
    'allowed_prefixes' => [
        'https://www.pathe.nl/api/',
        'https://kinepolisweb-programmation.kinepolis.com/api/Programmation/',
    ],
];
