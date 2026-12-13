"""Tải nến 5m BTCUSDT từ data.binance.vision (2021-01 → tháng trước) + API cho phần còn lại → Data/BTCUSDT_M5_binance.csv
Cột giống file Exness: time,open,high,low,close,volume,spread (spread ước lượng = 0.02% giá, như CFD BTC). Dùng: python btc_dl.py <thư mục Data>"""
import sys, os, io, zipfile, json, time, socket, urllib.request, datetime as dt
socket.setdefaulttimeout(60); sys.stdout.reconfigure(encoding='utf-8')
D = sys.argv[1]; SYM = sys.argv[2] if len(sys.argv) > 2 else 'BTCUSDT'; SPP = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0002; Z = os.path.join(D, '_' + SYM.lower() + '_zip'); os.makedirs(Z, exist_ok=True)
rows = {}
def add(t, o, h, l, c, v):
    t = int(t); t = t // 1000 if t > 1e14 else t; t //= 1000
    rows[t] = (float(o), float(h), float(l), float(c), float(v))
today = dt.date.today(); y, m = 2021, 1
while (y, m) < (today.year, today.month):
    name = f'{SYM}-5m-{y}-{m:02d}.zip'; fp = os.path.join(Z, name)
    if not os.path.exists(fp):
        for k in range(3):
            try: urllib.request.urlretrieve(f'https://data.binance.vision/data/spot/monthly/klines/{SYM}/5m/{name}', fp); break
            except Exception as e: print('lỗi', name, e, flush=True); time.sleep(3)
    if os.path.exists(fp):
        with zipfile.ZipFile(fp) as z:
            for line in z.read(z.namelist()[0]).decode().splitlines():
                p = line.split(',')
                if p[0].isdigit(): add(*p[:6])
    print(name, len(rows), flush=True)
    m += 1
    if m > 12: y += 1; m = 1
end = int(time.time() * 1000); start = int(dt.datetime(today.year, today.month, 1, tzinfo=dt.timezone.utc).timestamp() * 1000)
while start < end:
    q = json.loads(urllib.request.urlopen(f'https://api.binance.com/api/v3/klines?symbol={SYM}&interval=5m&limit=1000&startTime={start}').read())
    if not q: break
    for k in q: add(*k[:6])
    start = q[-1][0] + 300000
with open(os.path.join(D, SYM + '_M5_binance.csv'), 'w') as f:
    f.write('time,open,high,low,close,volume,spread\n')
    for t in sorted(rows):
        o, h, l, c, v = rows[t]; f.write(f'{t},{o},{h},{l},{c},{v},{round(c * SPP, 3)}\n')
print('DONE', len(rows))
