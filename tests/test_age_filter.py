"""The "Leeftijd" filter in app.js (suitsAge), run in node."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent / "app.js"


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_suits_age():
    js = APP.read_text(encoding="utf-8")
    code = re.search(r"const AGES = .*?\nfunction suitsAge\(movie, age\) \{.*?\n\}\n", js, re.S).group(0)
    films = {"al": {"kijkwijzer": "AL"}, "six": {"kijkwijzer": "6"}, "nine": {"kijkwijzer": "9"},
             "twelve": {"kijkwijzer": "12"}, "fourteen": {"kijkwijzer": "14"}, "unrated": {"kijkwijzer": None}}
    script = code + f"const films = {json.dumps(films)};\n" + """
const out = {};
for (const age of ['', 'AL', '6', '9', '12'])
  out[age || 'none'] = Object.keys(films).filter(k => suitsAge(films[k], age));
console.log(JSON.stringify(out));"""
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
    # No age picked: up to 9, so a "family film" rated 12 or 14 is not a kids film. Unrated kids films always count.
    assert out == {"none": ["al", "six", "nine", "unrated"], "AL": ["al", "unrated"], "6": ["al", "six", "unrated"],
                   "9": ["al", "six", "nine", "unrated"], "12": ["al", "six", "nine", "twelve", "unrated"]}
