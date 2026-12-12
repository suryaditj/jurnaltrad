import os, uuid, urllib.request
from datetime import datetime, timedelta, timezone

TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
PATH = "data/trades.csv"

if not os.path.exists(PATH):
    raise SystemExit("Belum ada data")

wib = timezone(timedelta(hours=7))
nama = f"jurnal_{datetime.now(wib):%Y-%m-%d}.csv"
b = uuid.uuid4().hex


def field(n, v):
    return (f'--{b}\r\nContent-Disposition: form-data; '
            f'name="{n}"\r\n\r\n{v}\r\n').encode()


body = field("chat_id", CHAT_ID) + field("caption", "💾 Backup jurnal trading")
body += (f'--{b}\r\nContent-Disposition: form-data; name="document"; '
         f'filename="{nama}"\r\nContent-Type: text/csv\r\n\r\n').encode()
body += open(PATH, "rb").read() + f"\r\n--{b}--\r\n".encode()

req = urllib.request.Request(
    f"https://api.telegram.org/bot{TOKEN}/sendDocument", body,
    {"Content-Type": f"multipart/form-data; boundary={b}"})
print(urllib.request.urlopen(req, timeout=30).status)
