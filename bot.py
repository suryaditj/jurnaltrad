import os, json, csv, time, subprocess, urllib.request, urllib.parse
from datetime import datetime, timedelta, timezone

TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = str(os.environ["CHAT_ID"])
API = f"https://api.telegram.org/bot{TOKEN}"
WIB = timezone(timedelta(hours=7))
CSV_PATH, STATE_PATH = "data/trades.csv", "data/state.json"
RUN_SECONDS = int(os.environ.get("RUN_SECONDS", "280"))
HEAD = ["update_id", "waktu", "pair", "akun", "aksi",
        "trade_id", "lot", "tp_pips", "sl_pips", "profit", "cur"]

PAIRS = {"XAU": ("🟡", "XAUUSD"), "BTC": ("₿", "BTCUSD")}
AKUN = {"REAL": "🟢", "DEMO": "🔵"}
HASIL = {"T": ("🎯", "TP"), "S": ("🛑", "SL"), "B": ("➖", "BE")}
CURS = ["USD", "IDR", "CENT"]
LOTS = ["0.01", "0.02", "0.05", "0.10"]
MENU_TXT = "📒 Jurnal Trading\nPilih pair & akun:"

S = {"offset": 0, "cur": {"REAL": "USD", "DEMO": "USD"}, "pending": None}


# ---------- util ----------
def api(method, **params):
    body = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v)
            for k, v in params.items()}
    data = urllib.parse.urlencode(body).encode()
    t = int(params.get("timeout", 0)) + 15
    try:
        req = urllib.request.Request(f"{API}/{method}", data)
        with urllib.request.urlopen(req, timeout=t) as r:
            return json.load(r)
    except Exception as e:
        print("API error:", method, e)
        return {"ok": False}


def send(text, kb=None):
    p = {"chat_id": CHAT_ID, "text": text}
    if kb:
        p["reply_markup"] = kb
    api("sendMessage", **p)


def num(s):
    try:
        v = float(str(s).replace(",", "."))
    except ValueError:
        return None
    return v if v == v and abs(v) < 1e12 else None


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def fs(v):
    return f"{v:.10g}"


def money(v, c):
    return f"{v:,.0f}" if c == "IDR" else f"{v:,.2f}"


def avg(l):
    return round(sum(l) / len(l), 1) if l else 0


def label(pk, a):
    return f"{PAIRS[pk][0]} {PAIRS[pk][1]} {AKUN[a]} {a}"


# ---------- data ----------
def read_rows():
    if not os.path.exists(CSV_PATH):
        return []
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_rows(rows):
    os.makedirs("data", exist_ok=True)
    with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=HEAD, restval="")
        w.writeheader()
        w.writerows(rows)


def save_trade(uid, P, pips=None, profit=None):
    rows = read_rows()
    if any(r.get("trade_id") == uid for r in rows):
        return
    now = datetime.now(WIB).isoformat(timespec="seconds")
    base = {"waktu": now, "pair": PAIRS[P["pk"]][1], "akun": P["a"],
            "trade_id": uid, "cur": S["cur"][P["a"]]}
    h = HASIL[P["h"]][1]
    ent = {**base, "update_id": uid + "e", "aksi": "ENTRY",
           "lot": fs(P["lot"])}
    res = {**base, "update_id": uid + "r", "aksi": h}
    if pips and h in ("TP", "SL"):
        res["tp_pips" if h == "TP" else "sl_pips"] = fs(abs(pips))
    if profit is not None:
        if h == "SL":
            profit = -abs(profit)
        elif h == "TP":
            profit = abs(profit)
        res["profit"] = fs(profit)
    write_rows(rows + [ent, res])


def start_of(per):
    n = datetime.now(WIB).replace(hour=0, minute=0, second=0, microsecond=0)
    if per == "W":
        return n - timedelta(days=n.weekday()), "Minggu ini"
    if per == "M":
        return n.replace(day=1), "Bulan ini"
    return n, "Hari ini"


def period_rows(per):
    st, judul = start_of(per)
    rows = [r for r in read_rows()
            if datetime.fromisoformat(r["waktu"]) >= st]
    return rows, judul


def stats(rows, pn, a):
    s = [r for r in rows if r["pair"] == pn and r["akun"] == a]
    c = lambda k: sum(r["aksi"] == k for r in s)
    lot = sum(x for x in (fnum(r.get("lot")) for r in s
                          if r["aksi"] == "ENTRY") if x)
    tps = [x for x in (fnum(r.get("tp_pips")) for r in s
                       if r["aksi"] == "TP") if x]
    sls = [x for x in (fnum(r.get("sl_pips")) for r in s
                       if r["aksi"] == "SL") if x]
    prof = {}
    for r in s:
        p = fnum(r.get("profit"))
        if p is not None:
            k = r.get("cur") or "USD"
            prof[k] = prof.get(k, 0) + p
    return {"e": c("ENTRY"), "tp": c("TP"), "sl": c("SL"), "be": c("BE"),
            "lot": lot, "tp_p": avg(tps), "sl_p": avg(sls), "prof": prof}


def rekap(per):
    rows, judul = period_rows(per)
    out = [f"📊 Rekap {judul}"]
    T = {"e": 0, "tp": 0, "sl": 0, "be": 0}
    for pk, (ps, pn) in PAIRS.items():
        for a, asym in AKUN.items():
            s = stats(rows, pn, a)
            for k in T:
                T[k] += s[k]
            wr = f"{s['tp'] * 100 / (s['tp'] + s['sl']):.0f}%" \
                if s["tp"] + s["sl"] else "-"
            L = [f"\n{ps} {pn} {asym} {a}",
                 f"➕ {s['e']} | 🎯 {s['tp']} | 🛑 {s['sl']} | ➖ {s['be']}",
                 f"🏆 Winrate: {wr}"]
            if s["lot"]:
                L.append(f"⚖️ Lot: {s['lot']:g}")
            if s["tp_p"] and s["sl_p"]:
                L.append(f"📏 Rata TP {s['tp_p']:g} | SL {s['sl_p']:g} pips"
                         f" | RR 1:{s['tp_p'] / s['sl_p']:.1f}")
            elif s["tp_p"] or s["sl_p"]:
                L.append(f"📏 Rata TP {s['tp_p']:g} | SL {s['sl_p']:g} pips")
            for c, v in s["prof"].items():
                L.append(f"💰 Profit: {money(v, c)} {c}")
            out.append("\n".join(L))
    wr = f"{T['tp'] * 100 / (T['tp'] + T['sl']):.0f}%" \
        if T["tp"] + T["sl"] else "-"
    out.append(f"\n📦 TOTAL\n➕ {T['e']} | 🎯 {T['tp']} | 🛑 {T['sl']} | "
               f"➖ {T['be']}\n🏆 Winrate: {wr}")
    return "\n".join(out)


def confirm(P, extra=""):
    e = stats(period_rows("D")[0], PAIRS[P["pk"]][1], P["a"])
    sym, nama = HASIL[P["h"]]
    now = datetime.now(WIB).strftime("%H:%M:%S")
    return (f"✅ {label(P['pk'], P['a'])}\n"
            f"⚖️ Lot {P['lot']:g} → {sym} {nama}\n{extra}⏱ {now}\n"
            f"Hari ini: ➕{e['e']} 🎯{e['tp']} 🛑{e['sl']} ➖{e['be']}")


# ---------- edit / hapus: data ----------
def groups(rows):
    g = {}
    for r in rows:
        g.setdefault(r.get("trade_id") or r.get("update_id"), []).append(r)
    return list(g.items())


def parts(grp):
    ent = next((r for r in grp if r["aksi"] == "ENTRY"), None)
    res = next((r for r in grp if r["aksi"] != "ENTRY"), None)
    return ent, res


def summary(grp):
    ent, res = parts(grp)
    b = res or ent
    s = f"{b['waktu'][5:16].replace('T', ' ')} {b['pair'][:3]} {b['akun'][0]}"
    if ent and ent.get("lot"):
        s += f" {ent['lot']}L"
    s += f" {res['aksi']}" if res else " (entry)"
    if res and res.get("profit"):
        s += f" {res['profit']}"
    return s


def detail_text(key):
    grp = dict(groups(read_rows())).get(key)
    if not grp:
        return None
    ent, res = parts(grp)
    b = ent or res
    L = [f"📝 {b['pair']} {AKUN.get(b['akun'], '')} {b['akun']}",
         f"⏱ {b['waktu'][:16].replace('T', ' ')}"]
    if ent and ent.get("lot"):
        L.append(f"⚖️ Lot: {ent['lot']}")
    if res:
        sym = {"TP": "🎯", "SL": "🛑", "BE": "➖"}.get(res["aksi"], "")
        L.append(f"Hasil: {sym} {res['aksi']}")
        pips = res.get("tp_pips") or res.get("sl_pips")
        if pips:
            L.append(f"📏 Pips: {pips}")
        if res.get("profit"):
            L.append(f"💰 Profit: {res['profit']} {res.get('cur') or 'USD'}")
    return "\n".join(L)


def apply_edit(key, field, v=None, h=None):
    rows = read_rows()
    grp = dict(groups(rows)).get(key)
    if not grp:
        return "Data tidak ditemukan"
    ent, res = parts(grp)
    if field == "lot":
        if not ent:
            return "Data ini tidak punya lot"
        ent["lot"] = fs(v)
    elif field == "pips":
        if not res or res["aksi"] not in ("TP", "SL"):
            return "BE atau data tanpa hasil tidak punya pips"
        res["tp_pips" if res["aksi"] == "TP" else "sl_pips"] = fs(abs(v))
    elif field == "profit":
        if not res:
            return "Belum ada hasil"
        a = res["aksi"]
        res["profit"] = fs(-abs(v) if a == "SL" else abs(v) if a == "TP" else v)
    elif field == "hasil":
        if not res:
            return "Belum ada hasil"
        new = HASIL[h][1]
        pips = res.get("tp_pips") or res.get("sl_pips")
        res["tp_pips"] = res["sl_pips"] = ""
        if pips and new in ("TP", "SL"):
            res["tp_pips" if new == "TP" else "sl_pips"] = pips
        res["aksi"] = new
        p = fnum(res.get("profit"))
        if p is not None:
            res["profit"] = fs(-abs(p) if new == "SL"
                               else abs(p) if new == "TP" else p)
    write_rows(rows)
    return None


def after_edit(key, err):
    t = detail_text(key) or ""
    return (f"⚠️ {err}\n\n{t}" if err else f"✅ Diubah\n\n{t}"), kb_detail(key)


def list_text():
    if not read_rows():
        return "Belum ada data."
    return "✏️ Edit / 🗑 Hapus\nPilih trade (8 terbaru):"


# ---------- tombol ----------
def b(t, d):
    return {"text": t, "callback_data": d}


def kb_main():
    rows = []
    for pk, (ps, pn) in PAIRS.items():
        rows.append([b(f"{ps} {pn} {AKUN[a]} {a}", f"p:{pk}:{a}")
                     for a in AKUN])
    rows.append([b("📅 Hari", "r:D"), b("🗓 Minggu", "r:W"),
                 b("📆 Bulan", "r:M")])
    rows.append([b("↩️ Undo", "u"), b("⚙️ Mata uang", "c")])
    rows.append([b("✏️ Edit / 🗑 Hapus", "e")])
    return {"inline_keyboard": rows}


def kb_cancel(extra=None):
    row = ([extra] if extra else []) + [b("⬅️ Batal", "x")]
    return {"inline_keyboard": [row]}


def kb_skip():
    return kb_cancel(b("⏭ Lewati", "s"))


def kb_lot():
    return {"inline_keyboard": [[b(x, f"l:{x}") for x in LOTS],
                                [b("⬅️ Batal", "x")]]}


def kb_hasil():
    return {"inline_keyboard": [
        [b(f"{s} {n}", f"h:{k}") for k, (s, n) in HASIL.items()],
        [b("⬅️ Batal", "x")]]}


def kb_cur():
    rows = []
    for a, sym in AKUN.items():
        rows.append([b(f"{sym} {a}", "c")] +
                    [b(("✓ " if S["cur"][a] == c else "") + c, f"c:{a}:{c}")
                     for c in CURS])
    rows.append([b("⬅️ Kembali", "m")])
    return {"inline_keyboard": rows}


def kb_list():
    gs = groups(read_rows())[-8:][::-1]
    rows = [[b(summary(g), f"v:{k}")] for k, g in gs]
    rows.append([b("⬅️ Kembali", "m")])
    return {"inline_keyboard": rows}


def kb_detail(key):
    return {"inline_keyboard": [
        [b("✏️ Lot", f"f:{key}:lot"), b("✏️ Pips", f"f:{key}:pips"),
         b("✏️ Profit", f"f:{key}:profit")],
        [b("🔁 Ganti hasil", f"f:{key}:hasil")],
        [b("🗑 Hapus", f"d:{key}")],
        [b("⬅️ Kembali", "e")]]}


def kb_ganti(key):
    return {"inline_keyboard": [
        [b(f"{s} {n}", f"g:{key}:{k}") for k, (s, n) in HASIL.items()],
        [b("⬅️ Kembali", f"v:{key}")]]}


def kb_hapus(key):
    return {"inline_keyboard": [[b("🗑 Ya, hapus", f"dd:{key}"),
                                 b("⬅️ Batal", f"v:{key}")]]}


def cur_text():
    return ("💱 Mata uang profit\n"
            f"🟢 REAL: {S['cur']['REAL']}\n🔵 DEMO: {S['cur']['DEMO']}\n"
            "Berlaku untuk catatan berikutnya.")


# ---------- langkah input ----------
def prompt_lot(P):
    return (f"{label(P['pk'], P['a'])}\nPilih lot atau ketik angka:"), kb_lot()


def prompt_hasil(P):
    return (f"{label(P['pk'], P['a'])}\n⚖️ Lot: {P['lot']:g}\n"
            "Hasil trade?"), kb_hasil()


def prompt_pips(P):
    sym, nama = HASIL[P["h"]]
    return (f"{label(P['pk'], P['a'])}\n⚖️ Lot {P['lot']:g} → {sym} {nama}\n"
            f"{nama} berapa pips? Ketik angka, contoh: 30"), kb_skip()


def prompt_profit(P):
    sym, nama = HASIL[P["h"]]
    cur = S["cur"][P["a"]]
    p = f"📏 {P['pips']:g} pips\n" if P.get("pips") else ""
    note = "\nSL otomatis minus." if P["h"] == "S" else ""
    return (f"{label(P['pk'], P['a'])}\n⚖️ Lot {P['lot']:g} → {sym} {nama}\n"
            f"{p}Profit berapa {cur}? Ketik angka, contoh: 12.5{note}"), \
        kb_skip()


def prompt_edit(fld):
    if fld == "lot":
        return "Ketik lot baru atau pilih:", kb_lot()
    if fld == "pips":
        return "Ketik pips baru, contoh: 30", kb_cancel()
    return ("Ketik profit baru, contoh: 12.5\n"
            "TP otomatis plus, SL otomatis minus."), kb_cancel()


def finish(uid, P):
    save_trade(uid, P, P.get("pips"), P.get("profit"))
    S["pending"] = None
    x = ""
    if P.get("pips"):
        x += f"📏 {P['pips']:g} pips\n"
    v = P.get("profit")
    if v is not None:
        v = -abs(v) if P["h"] == "S" else abs(v) if P["h"] == "T" else v
        c = S["cur"][P["a"]]
        x += f"💰 {money(v, c)} {c}\n"
    return confirm(P, x)


# ---------- pesan teks ----------
def on_text(uid, t):
    P = S.get("pending")
    if t.startswith("/"):
        S["pending"] = None
        send(MENU_TXT, kb_main())
        return
    v = num(t)
    st = P["step"] if P else ""
    if st == "lot":
        if v and v > 0:
            P["lot"], P["step"] = v, "hasil"
            send(*prompt_hasil(P))
        else:
            send("Ketik angka lot, contoh: 0.05", kb_cancel())
    elif st == "pips":
        if v is not None:
            P["pips"], P["step"] = abs(v), "profit"
            send(*prompt_profit(P))
        else:
            send("Ketik angka pips, contoh: 30", kb_skip())
    elif st == "profit":
        if v is not None:
            P["profit"] = v
            send(finish(uid, P), kb_main())
        else:
            send("Ketik angka profit, contoh: 12.5", kb_skip())
    elif st in ("elot", "epips", "eprofit"):
        if v is not None and (v > 0 or st != "elot"):
            err = apply_edit(P["key"], st[1:], v)
            S["pending"] = None
            send(*after_edit(P["key"], err))
        else:
            send("Ketik angka yang benar.", kb_cancel())
    elif P:
        send("Ikuti langkah di atas, atau tekan Batal.", kb_cancel())
    else:
        send(MENU_TXT, kb_main())


# ---------- tombol ----------
def on_button(uid, cb):
    mid = cb["message"]["message_id"]
    d = cb["data"].split(":")
    k = d[0]
    P = S.get("pending")
    notif, text, kb = "", MENU_TXT, kb_main()

    if k == "p":
        S["pending"] = P = {"step": "lot", "pk": d[1], "a": d[2]}
        text, kb = prompt_lot(P)

    elif k == "l" and P and P["step"] == "lot":
        P["lot"], P["step"] = float(d[1]), "hasil"
        text, kb = prompt_hasil(P)

    elif k == "l" and P and P["step"] == "elot":
        key = P["key"]
        err = apply_edit(key, "lot", float(d[1]))
        S["pending"] = None
        text, kb = after_edit(key, err)

    elif k == "h" and P and P["step"] == "hasil":
        P["h"] = d[1]
        if d[1] == "B":
            P["step"] = "profit"
            text, kb = prompt_profit(P)
        else:
            P["step"] = "pips"
            text, kb = prompt_pips(P)

    elif k == "s" and P and P["step"] == "pips":
        P["pips"], P["step"] = None, "profit"
        text, kb = prompt_profit(P)

    elif k == "s" and P and P["step"] == "profit":
        P["profit"] = None
        text, kb, notif = finish(uid, P), kb_main(), "Tercatat"

    elif k in ("l", "h", "s"):
        notif = "Sesi habis, ulangi dari menu"

    elif k == "r":
        text, notif = rekap(d[1]), "📊"

    elif k == "u":
        rows = read_rows()
        if rows:
            tid = rows[-1].get("trade_id")
            if tid:
                rem = [r for r in rows if r.get("trade_id") == tid]
                rows = [r for r in rows if r.get("trade_id") != tid]
            else:
                rem = [rows.pop()]
            write_rows(rows)
            r = rem[-1]
            text = (f"↩️ Dihapus: {r['pair']} {r['akun']} {r['aksi']}"
                    f"\n\n{MENU_TXT}")
            notif = "↩️ Dihapus"
        else:
            notif = "Data kosong"

    elif k == "c":
        if len(d) == 3:
            S["cur"][d[1]] = d[2]
            notif = f"✅ {d[1]}: {d[2]}"
        text, kb = cur_text(), kb_cur()

    elif k == "e":
        S["pending"] = None
        text, kb = list_text(), kb_list()

    elif k == "v":
        S["pending"] = None
        t = detail_text(d[1])
        if t:
            text, kb = t, kb_detail(d[1])
        else:
            text, kb, notif = list_text(), kb_list(), "Data tidak ditemukan"

    elif k == "f":
        key, fld = d[1], d[2]
        if fld == "hasil":
            text, kb = "Pilih hasil baru:", kb_ganti(key)
        else:
            S["pending"] = {"step": "e" + fld, "key": key}
            text, kb = prompt_edit(fld)

    elif k == "g":
        err = apply_edit(d[1], "hasil", h=d[2])
        text, kb = after_edit(d[1], err)
        notif = err or "✅ Diubah"

    elif k == "d":
        t = detail_text(d[1]) or ""
        text, kb = f"🗑 Hapus trade ini?\n\n{t}", kb_hapus(d[1])

    elif k == "dd":
        rows = [r for r in read_rows()
                if (r.get("trade_id") or r.get("update_id")) != d[1]]
        write_rows(rows)
        text, kb, notif = list_text(), kb_list(), "🗑 Terhapus"

    elif k in ("x", "m"):
        S["pending"] = None
        notif = "Dibatalkan" if k == "x" else ""

    api("answerCallbackQuery", callback_query_id=cb["id"], text=notif)
    api("editMessageText", chat_id=CHAT_ID, message_id=mid,
        text=text, reply_markup=kb)


def handle(u):
    uid = str(u["update_id"])
    msg, cb = u.get("message"), u.get("callback_query")
    if msg:
        cid = msg["chat"]["id"]
        if str(cid) != CHAT_ID:
            api("sendMessage", chat_id=cid, text=f"Chat ID kamu: {cid}")
            return
        on_text(uid, (msg.get("text") or "").strip())
    elif cb and str(cb["message"]["chat"]["id"]) == CHAT_ID:
        on_button(uid, cb)


# ---------- git ----------
def sh(*c):
    return subprocess.run(c, capture_output=True, text=True)


def commit():
    sh("git", "add", "data")
    if sh("git", "diff", "--cached", "--quiet").returncode == 0:
        return
    sh("git", "commit", "-m", "jurnal: update")
    for _ in range(2):
        if sh("git", "push").returncode == 0:
            return
        sh("git", "pull", "--rebase")
    print("Push gagal")


# ---------- main ----------
def main():
    os.makedirs("data", exist_ok=True)
    if os.path.exists(STATE_PATH):
        S.update(json.load(open(STATE_PATH)))
    S.setdefault("cur", {"REAL": "USD", "DEMO": "USD"})
    S.setdefault("pending", None)
    end = time.time() + RUN_SECONDS

    while time.time() < end:
        wait = max(1, min(25, int(end - time.time())))
        r = api("getUpdates", offset=S["offset"], timeout=wait,
                allowed_updates=["message", "callback_query"])
        if not r.get("ok"):
            time.sleep(3)
            continue
        ups = r.get("result", [])
        if not ups:
            continue
        for u in ups:
            try:
                handle(u)
            except Exception as e:
                print("Error:", e)
            S["offset"] = u["update_id"] + 1
        json.dump(S, open(STATE_PATH, "w"))
        commit()


if __name__ == "__main__":
    main()
