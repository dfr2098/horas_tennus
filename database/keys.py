"""Completa exclusivamente las claves locales vacías al instalar Hora."""
from pathlib import Path
from secrets import token_hex
import os

path = Path(__file__).resolve().parents[1] / ".env"
if not path.exists():
    path.touch(mode=0o600)
    path.write_bytes((path.parent / ".env.example").read_bytes())
lines = path.read_text().splitlines()
for key in ("POSTGRES_PASSWORD", "PROBE_PASSWORD", "APP_PASSWORD", "DATA_KEY", "INDEX_KEY"):
    matches = [i for i,line in enumerate(lines) if line.partition("=")[0].strip() == key]
    if not matches:
        if key in ("DATA_KEY", "INDEX_KEY", "APP_PASSWORD"):
            lines.append(key + "=" + token_hex(32))
    elif lines[matches[0]].strip() == key + "=":
        lines[matches[0]] = key + "=" + token_hex(32)
tmp = path.with_name(".env.new")
with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as target:
    target.write("\n".join(lines) + "\n")
tmp.replace(path)
