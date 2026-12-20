"""Создает локальный .env со случайными ключами. Повторный запуск не меняет секреты."""
from pathlib import Path
import secrets

ROOT=Path(__file__).resolve().parent
if (ROOT/".env").exists():
    raise SystemExit(".env уже существует; оставлен без изменений.")
template=(ROOT/".env.example").read_text(encoding="utf-8-sig")
keys={"POSTGRES_PASSWORD","CANARY_SECRET","PROBE_API_TOKEN","CALLBACK_SECRET"}
lines=[]
for line in template.splitlines():
    key,sep,value=line.partition("=")
    if sep and key in keys:line=key+"="+secrets.token_urlsafe(32)
    lines.append(line)
with (ROOT/".env").open("x",encoding="utf-8") as dest:dest.write("\n".join(lines)+"\n")
try:(ROOT/".env").chmod(0o600)
except OSError:pass
print(".env создан. Секреты не выводятся. Настройте Telegram при необходимости.")
