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
AKSI = {"E": ("➕", "ENTRY"), "T": ("🎯", "TP"),
        "S": ("🛑", "SL"), "B": ("➖", "BE")}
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


def add_row(uid, pk, a, aksi, **x):
    rows = read_rows()
    if any(r.get("update_id") == uid for r in rows):
        return
    row = {"update_id": uid,
           "waktu": datetime.now(WIB).isoformat(timespec="seconds"),
           "pair": PAIRS[pk][1], "akun": a, "aksi": aksi,
           "cur": S["cur"].get(a, "USD")}
    row.update(x)
    rows.append(row)
    write_rows(rows)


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
    ents = [r for r in s if r["aksi"] == "ENTRY"]
    lot = sum(x for x in (fnum(r.get("lot")) for r in ents) if x)
    tps = [x for x in (fnum(r.get("tp_pips")) for r in ents) if x]
    sls = [x for x in (fnum(r.get("sl_pips")) for r in ents) if x]
    prof = {}
    for r in s:
        p = fnum(r.get("profit"))
        if p is not None:
            k = r.get("cur") or "USD"
            prof[k] = prof.get(k, 0) + p
    return {"e": c("ENTRY"), "tp": c("TP"), "sl": c("SL"), "be": c("BE"),
            "lot": lot, "tp_p": avg(tps), "sl_p": avg(sls), "prof": prof}


def open_trades(pk, a):
    rows = read_rows()
    closed = {r.get("trade_id") for r in rows
              if r["aksi"] != "ENTRY" and r.get("trade_id")}
    return [r for r in rows
            if r["aksi"] == "ENTRY" and r.get("trade_id")
            and r["trade_id"] not in closed
            and r["pair"] == PAIRS[pk][1] and r["akun"] == a]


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
            for c, v in s["prof"].items():
                L.append(f"💰 Profit: {money(v, c)} {c}")
            out.append("\n".join(L))
    out.append(f"\n📦 TOTAL\n➕ {T['e']} | 🎯 {T['tp']} | "
               f"🛑 {T['sl']} | ➖ {T['be']}")
    return "\n".join(out)


def confirm(pk, a, ak, extra=""):
    e = stats(period_rows("D")[0], PAIRS[pk][1], a)
    sym, nama = AKSI[ak]
    now = datetime.now(WIB).strftime("%H:%M:%S")
    return (f"✅ {label(pk, a)} → {sym} {nama}\n{extra}⏱ {now}\n"
            f"Hari ini: ➕{e['e']} 🎯{e['tp']} 🛑{e['sl']} ➖{e['be']}")


# ---------- tombol ----------
def kb_main():
    rows = []
    for pk, (ps, pn) in PAIRS.items():
        rows.append([{"text": f"{ps} {pn} {AKUN[a]} {a}",
                      "callback_data": f"p:{pk}:{a}"} for a in AKUN])
    rows.append([{"text": "📅 Hari", "callback_data": "r:D"},
                 {"text": "🗓 Minggu", "callback_data": "r:W"},
                 {"text": "📆 Bulan", "callback_data": "r:M"}])
    rows.append([{"text": "↩️ Undo", "callback_data": "u"},
                 {"text": "⚙️ Mata uang", "callback_data": "c"}])
    return {"inline_keyboard": rows}


def kb_aksi(pk, a):
    row = [{"text": f"{s} {n}", "callback_data": f"a:{pk}:{a}:{k}"}
           for k, (s, n) in AKSI.items()]
    return {"inline_keyboard": [row[:2], row[2:],
            [{"text": "⬅️ Kembali", "callback_data": "m"}]]}


def kb_cancel(extra=None):
    row = ([extra] if extra else []) + \
          [{"text": "⬅️ Batal", "callback_data": "x"}]
    return {"inline_keyboard": [row]}


def kb_lot():
    row = [{"text": x, "callback_data": f"l:{x}"} for x in LOTS]
    return {"inline_keyboard": [row,
            [{"text": "⬅️ Batal", "callback_data": "x"}]]}


def kb_pick(ot):
    rows = [[{"text": f"{r['waktu'][11:16]} | lot {r.get('lot', '')} | "
                      f"TP{r.get('tp_pips', '')}/SL{r.get('sl_pips', '')}",
              "callback_data": f"t:{r['trade_id']}"}] for r in ot[-6:]]
    rows.append([{"text": "⬅️ Batal", "callback_data": "x"}])
    return {"inline_keyboard": rows}


def kb_cur():
    rows = []
    for a, sym in AKUN.items():
        rows.append([{"text": f"{sym} {a}", "callback_data": "c"}] +
                    [{"text": ("✓ " if S["cur"][a] == c else "") + c,
                      "callback_data": f"c:{a}:{c}"} for c in CURS])
    rows.append([{"text": "⬅️ Kembali", "callback_data": "m"}])
    return {"inline_keyboard": rows}


def cur_text():
    return ("💱 Mata uang profit\n"
            f"🟢 REAL: {S['cur']['REAL']}\n🔵 DEMO: {S['cur']['DEMO']}\n"
            "Berlaku untuk catatan berikutnya.")


def head(P):
    return f"{AKSI[P['ak']][0]} {AKSI[P['ak']][1]} {label(P['pk'], P['a'])}"


def ask_profit(P, ent):
    info = ""
    if ent:
        info = (f"Trade: lot {ent.get('lot', '')} | TP {ent.get('tp_pips', '')}"
                f" | SL {ent.get('sl_pips', '')} pips\n")
    cur = S["cur"][P["a"]]
    text = (f"{head(P)}\n{info}Ketik profit dalam {cur} (contoh 12.5).\n"
            "TP otomatis plus, SL otomatis minus.")
    skip = {"text": "⏭ Lewati", "callback_data": "s"}
    return text, kb_cancel(skip)


# ---------- simpan ----------
def save_entry(uid, P, tp, sl):
    add_row(uid, P["pk"], P["a"], "ENTRY", trade_id=uid, lot=fs(P["lot"]),
            tp_pips=fs(tp), sl_pips=fs(sl))
    S["pending"] = None
    send(confirm(P["pk"], P["a"], "E",
                 f"Lot {P['lot']:g} | TP {tp:g} | SL {sl:g} pips\n"), kb_main())


def save_result(uid, P, v):
    if P["ak"] == "S":
        v = -abs(v)
    elif P["ak"] == "T":
        v = abs(v)
    add_row(uid, P["pk"], P["a"], AKSI[P["ak"]][1],
            trade_id=P.get("trade", ""), profit=fs(v))
    S["pending"] = None
    c = S["cur"][P["a"]]
    send(confirm(P["pk"], P["a"], P["ak"],
                 f"Profit: {money(v, c)} {c}\n"), kb_main())


# ---------- pesan teks ----------
def on_text(uid, t):
    P = S.get("pending")
    if t.startswith("/"):
        S["pending"] = None
        send(MENU_TXT, kb_main())
        return
    v = num(t)
    if P and P["step"] == "lot" and v and v > 0:
        P["lot"], P["step"] = v, "pips"
        send(f"{head(P)}\nLot: {v:g}\nKetik pips TP dan SL, contoh: 30 15",
             kb_cancel())
    elif P and P["step"] == "pips":
        a_ = [num(x) for x in t.split()]
        if len(a_) == 2 and all(x and x > 0 for x in a_):
            save_entry(uid, P, a_[0], a_[1])
        else:
            send("Format salah. Contoh: 30 15 (TP 30 pips, SL 15 pips)",
                 kb_cancel())
    elif P and P["step"] == "profit" and v is not None:
        save_result(uid, P, v)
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
        S["pending"] = None
        text, kb = f"{label(d[1], d[2])}\nPilih aksi:", kb_aksi(d[1], d[2])

    elif k == "a":
        _, pk, a, ak = d
        if ak == "E":
            S["pending"] = {"step": "lot", "pk": pk, "a": a, "ak": "E"}
            text = f"➕ Entry {label(pk, a)}\nPilih lot atau ketik angka:"
            kb = kb_lot()
        else:
            ot = open_trades(pk, a)
            base = {"pk": pk, "a": a, "ak": ak}
            if len(ot) > 1:
                S["pending"] = {**base, "step": "pick"}
                text = f"{AKSI[ak][0]} {AKSI[ak][1]} {label(pk, a)}\nPilih trade:"
                kb = kb_pick(ot)
            else:
                S["pending"] = {**base, "step": "profit",
                                "trade": ot[0]["trade_id"] if ot else ""}
                text, kb = ask_profit(S["pending"], ot[0] if ot else None)

    elif k == "l" and P and P["step"] == "lot":
        P["lot"], P["step"] = float(d[1]), "pips"
        text = f"{head(P)}\nLot: {d[1]}\nKetik pips TP dan SL, contoh: 30 15"
        kb = kb_cancel()

    elif k == "t" and P and P["step"] == "pick":
        P["trade"], P["step"] = d[1], "profit"
        ent = [r for r in read_rows()
               if r.get("trade_id") == d[1] and r["aksi"] == "ENTRY"]
        text, kb = ask_profit(P, ent[0] if ent else None)

    elif k == "s" and P and P["step"] == "profit":
        add_row(uid, P["pk"], P["a"], AKSI[P["ak"]][1],
                trade_id=P.get("trade", ""))
        text = confirm(P["pk"], P["a"], P["ak"])
        S["pending"], notif = None, "Tercatat"

    elif k in ("l", "t", "s"):
        notif = "Sesi habis, ulangi dari menu"

    elif k == "r":
        text, notif = rekap(d[1]), "📊"

    elif k == "u":
        rows = read_rows()
        if rows:
            r = rows.pop()
            write_rows(rows)
            text = f"↩️ Dihapus: {r['pair']} {r['akun']} {r['aksi']}\n\n{MENU_TXT}"
            notif = "↩️ Dihapus"
        else:
            notif = "Data kosong"

    elif k == "c":
        if len(d) == 3:
            S["cur"][d[1]] = d[2]
            notif = f"✅ {d[1]}: {d[2]}"
        text, kb = cur_text(), kb_cur()

    elif k == "x":
        S["pending"], notif = None, "Dibatalkan"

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
