"""Build assets/site.css from assets/tailwind.in.css with the Tailwind CLI.

The site loads no scripts or fonts from other servers (see the Content-Security-Policy
in index.html), so the CSS is built here instead of by the Tailwind CDN script.
Needs Node (npx). Run after changing classes in index.html, app.js, privacy/ or
tools/build_pages.py; the daily workflow also runs it.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAILWIND = "tailwindcss@3.4.17"


def main():
    cmd = ["npx", "--yes", TAILWIND, "-c", "tailwind.config.js",
           "-i", "assets/tailwind.in.css", "-o", "assets/site.css", "--minify"]
    return subprocess.run(cmd, cwd=ROOT).returncode


if __name__ == "__main__":
    sys.exit(main())
