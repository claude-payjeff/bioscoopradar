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
    films = {"al": {"kijkwijzer": "AL"}, "six": {"kijkwijzer": "6"}, "twelve": {"kijkwijzer": "12"},
             "kids": {"kijkwijzer": None, "isKids": True}, "arthouse": {"kijkwijzer": None, "isKids": False}}
    script = code + f"const films = {json.dumps(films)};\n" + """
const out = {};
for (const age of ['AL', '6', '12', '16', '?'])
  out[age] = Object.keys(films).filter(k => suitsAge(films[k], age));
console.log(JSON.stringify(out));"""
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
    assert out == {"AL": ["al", "kids"], "6": ["al", "six", "kids"], "12": ["al", "six", "twelve", "kids"],
                   "16": ["al", "six", "twelve", "kids"], "?": ["kids", "arthouse"]}
