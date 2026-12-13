"""3 setup ở MỌI GIỜ + bộ lọc chất lượng thay cho lọc giờ — vàng (Exness XAUUSDm M5, spread thật) và BTC (Binance BTCUSDT 5m, spread 0.02%).
Luật port nguyên từ day.js: A = Day.compute (Sneaky Pivot M5 tại swing H1), B/C = Day.computeBC (CRT H4 + CISD M15, FVG H4 + IFVG M15 → limit).
Mỗi tín hiệu ghi kèm đặc trưng (giờ, xu hướng H1/D1, premium/discount, có quét râu, R:R còn chỗ, chi phí/R, độ sôi động, phía EMA50) để chấm điểm.
Dùng: python allhours.py gold|btc <csv M5> <json ra> [ngày bắt đầu xem lại tín hiệu gần đây, vd 2026-12-06]
"""
import sys, os, json, itertools, time, types
try: import pandas as pd
except ImportError:
    for _m in [m for m in sys.modules if m.startswith('pandas')]: del sys.modules[_m]
    sys.modules['pandas._libs.testing'] = types.ModuleType('pandas._libs.testing'); import pandas as pd
import numpy as np
from numba import njit
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding='utf-8')
T0 = time.time(); MK, SRC, OUT = sys.argv[1], sys.argv[2], sys.argv[3]; REVIEW = sys.argv[4] if len(sys.argv) > 4 else None
START = pd.Timestamp('2021-01-01', tz='UTC').timestamp(); YEARS = list(range(2021, 2027))

# ------------------------------------------------ dữ liệu M5
if MK == 'gold':
    from eng import load
    df = load(SRC, '2020-06-01')
else:
    df = pd.read_csv(SRC); df = df[df.time >= pd.Timestamp('2020-06-01', tz='UTC').timestamp()].reset_index(drop=True)
t = df['time'].values.astype(np.int64); o, h, l, c = (df[k].values.astype(np.float64) for k in ('open', 'high', 'low', 'close'))
sp = df['spread'].fillna(df['spread'].median()).values.astype(np.float64)
slip = np.full(len(c), 0.05) if MK == 'gold' else c * 0.00005
del df
utc = pd.to_datetime(t, unit='s', utc=True)
nyo = ((utc.tz_convert('America/New_York').hour.values - utc.hour.values + 36) % 24) - 12
shift = (nyo + 7) * 3600 if MK == 'gold' else np.zeros(len(t), np.int64)       # vàng: ngày/H4 bắt đầu 17:00 New York (như MT5); BTC: theo UTC (như TradingView)
hrVN = ((t + 300) // 3600 + 7) % 24                                              # giờ VN lúc nến M5 đóng
print(f'{MK}: {len(t):,} nến M5 {utc[0].date()} → {utc[-1].date()}  {time.time()-T0:.0f}s', flush=True)

def agg(ids):
    b = np.r_[0, np.flatnonzero(np.diff(ids)) + 1]; e = np.r_[b[1:], len(ids)]
    return dict(id=ids[b], o=o[b], h=np.maximum.reduceat(h, b), l=np.minimum.reduceat(l, b), c=c[e - 1], end=t[e - 1] + 300, i0=b, i1=e - 1,
                sp=np.add.reduceat(sp, b) / (e - b), slip=slip[e - 1])
@njit(cache=True)
def atrW(h, l, c):
    a = np.empty(len(c)); a[0] = h[0] - l[0]
    for i in range(1, len(c)):
        x = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])); a[i] = (a[i - 1] * 13 + x) / 14
    return a
ema = lambda x, n: pd.Series(x).ewm(span=n, adjust=False).mean().values
H1 = agg(t // 3600); H4 = agg((t + shift) // 14400); D1 = agg((t + shift) // 86400); M15 = agg(t // 900)
for X in (H1, H4, D1, M15): X['atr'] = atrW(X['h'], X['l'], X['c'])
H1['e21'] = ema(H1['c'], 21); D1['e50'] = ema(D1['c'], 50)
a5 = atrW(h, l, c); e50_5 = ema(c, 50); e50_15 = ema(M15['c'], 50)
def trend_at(T, X, ek, n, need):     # xu hướng của nến khung lớn ĐÃ ĐÓNG gần nhất trước T
    i = np.searchsorted(X['end'], T, side='right') - 1; ii = np.clip(i, 0, None); cc, m, mp = X['c'][ii], X[ek][ii], X[ek][np.clip(ii - n, 0, None)]
    return np.where(i < need, 0, np.where((cc > m) & (m > mp), 1, np.where((cc < m) & (m < mp), -1, 0)))
def pdmid_at(T):
    i = np.searchsorted(D1['end'], T, side='right') - 1; ii = np.clip(i, 0, None)
    return np.where(i >= 0, (D1['h'][ii] + D1['l'][ii]) / 2, np.nan)
def act_rel(atr, n):                 # độ sôi động: ATR hiện tại / ATR trung bình n nến trước
    m = pd.Series(atr).rolling(n, min_periods=n // 2).mean().shift(1).values; return atr / m

# ------------------------------------------------ Setup A (Day.compute)
def pivots(X, k):
    H_, L_ = X['h'], X['l']; n = len(H_); hi = []; lo = []
    for j in range(k, n - k):
        isH = all(H_[q] < H_[j] for q in range(j - k, j)) and all(H_[q] <= H_[j] for q in range(j + 1, j + k + 1))
        isL = all(L_[q] > L_[j] for q in range(j - k, j)) and all(L_[q] >= L_[j] for q in range(j + 1, j + k + 1))
        if isH: hi.append((X['end'][j + k], H_[j]))
        if isL: lo.append((X['end'][j + k], L_[j]))
    return np.array(hi), np.array(lo)
PH, PL = pivots(H1, 3)
T5 = t + 300
ih = np.searchsorted(PH[:, 0], T5, side='right') - 1; il = np.searchsorted(PL[:, 0], T5, side='right') - 1
hiLv = np.where(ih >= 0, PH[np.clip(ih, 0, None), 1], np.nan); loLv = np.where(il >= 0, PL[np.clip(il, 0, None), 1], np.nan)
o1, c1, l1, h1 = np.r_[np.nan, o[:-1]], np.r_[np.nan, c[:-1]], np.r_[np.nan, l[:-1]], np.r_[np.nan, h[:-1]]
b1, b2, r2 = np.abs(c1 - o1), np.abs(c - o), h - l
doji = np.where(r2 > 0, b2 <= 0.15 * r2, True); lowP = np.minimum(l1, l); highP = np.maximum(h1, h)
base = (b1 > 0) & (b2 <= 0.5 * b1) & np.isfinite(hiLv) & np.isfinite(loLv) & (np.arange(len(c)) >= 30)
buy = base & (c1 < o1) & (lowP <= loLv) & ((c >= o) | doji) & (h > c)
sell = base & ~buy & (c1 > o1) & (highP >= hiLv) & ((c <= o) | doji) & (l < c)
kA = np.flatnonzero(buy | sell); dA = np.where(buy[kA], 1, -1)
eA = np.where(dA == 1, h[kA], l[kA]); xA = np.where(dA == 1, lowP[kA], highP[kA]); lvA = np.where(dA == 1, loLv[kA], hiLv[kA])
sl0 = xA - dA * 0.1 * a5[kA]; distA = np.maximum(np.abs(eA - sl0), 0.5 * a5[kA]); slA = eA - dA * distA
roomA = (np.where(dA == 1, hiLv[kA], loLv[kA]) - eA) * dA; tpA = eA + dA * np.minimum(roomA, 5 * distA)

@njit(cache=True)
def simA(k, d, e, sl, tp, H, L, C, SP, SL_, hold):
    n = len(k); R = np.full(n, np.nan); F = np.full(n, -1, np.int64); X = np.full(n, -1, np.int64); N = len(C)
    for s in range(n):
        f = k[s] + 1
        if f >= N - 1: continue
        if not ((H[f] >= e[s]) if d[s] == 1 else (L[f] <= e[s])): continue      # lệnh STOP chỉ hiệu lực trong nến 3
        r = abs(e[s] - sl[s]); px = np.nan; j = f
        for j in range(f, min(N, f + hold + 1)):
            if (L[j] <= sl[s]) if d[s] == 1 else (H[j] >= sl[s]): px = sl[s]; break
            if j > f and ((H[j] >= tp[s]) if d[s] == 1 else (L[j] <= tp[s])): px = tp[s]; break
        if px != px: px = C[j]
        R[s] = (px - e[s]) * d[s] / r - (SP[f] + SL_[f]) / r; F[s] = f; X[s] = j
    return R, F, X
okA = roomA >= distA
RA, FA, XA = simA(kA, dA, eA, slA, tpA, h, l, c, sp, slip, 288)
TA = T5[kA]
A = pd.DataFrame(dict(setup='A', k=kA, tm=TA, d=dA, e=eA, sl=slA, tp=tpA, R=RA, fill=FA, exit=XA, hr=hrVN[kA],
                      th=trend_at(TA, H1, 'e21', 3, 3) == dA, td=trend_at(TA, D1, 'e50', 5, 55) == dA,
                      pd=(eA - pdmid_at(TA)) * dA < 0, cost=(sp[kA] + slip[kA]) / distA, act=act_rel(a5, 288 * 5)[kA],
                      ema=(c[kA] - e50_5[kA]) * dA > 0, room2=roomA >= 2 * distA, sweep=(lowP[kA] < lvA) & (c[kA] > lvA) if True else None,
                      okbase=okA, rr=np.minimum(roomA, 5 * distA) / distA))
A['sweep'] = np.where(dA == 1, (lowP[kA] < lvA) & (c[kA] > lvA), (highP[kA] > lvA) & (c[kA] < lvA))
A = A[A.okbase].drop(columns='okbase')
print('A:', len(A), 'tín hiệu (đủ chỗ ≥1R)', f'{time.time()-T0:.0f}s', flush=True)

# ------------------------------------------------ Setup B, C (Day.computeBC) trên M15
mo, mh, ml, mc, mT = M15['o'], M15['h'], M15['l'], M15['c'], M15['end']
a15 = M15['atr']; msp, mslip = M15['sp'], M15['slip']
mid4 = (t[M15['i0']] + shift[M15['i0']]) // 14400
j4 = np.searchsorted(H4['id'], mid4, side='left') - 1                         # nến H4 liền trước nến H4 chứa nến M15
crtHi = np.where(j4 >= 0, H4['h'][np.clip(j4, 0, None)], np.nan); crtLo = np.where(j4 >= 0, H4['l'][np.clip(j4, 0, None)], np.nan)
crtId = np.where(j4 >= 0, mid4, -1).astype(np.int64)

@njit(cache=True)
def zones(mc, mT, H4end, H4h, H4l, a4):
    n = len(mc); hiL = np.full(n, np.nan); hiI = np.full(n, -1, np.int64); loL = np.full(n, np.nan); loI = np.full(n, -1, np.int64)
    bzT = bzB = szT = szB = np.nan; bzI = szI = -1; q = 0
    for k in range(n):
        while q < len(H4end) and H4end[q] <= mT[k]:
            if q >= 2:
                if H4l[q] - H4h[q - 2] >= 0.1 * a4[q]: bzT = H4l[q]; bzB = H4h[q - 2]; bzI = q
                if H4l[q - 2] - H4h[q] >= 0.1 * a4[q]: szB = H4h[q]; szT = H4l[q - 2]; szI = q
            q += 1
        if bzI >= 0 and (mc[k] < bzB or q - 1 - bzI > 12): bzI = -1
        if szI >= 0 and (mc[k] > szT or q - 1 - szI > 12): szI = -1
        if szI >= 0: hiL[k] = szB; hiI[k] = szI
        if bzI >= 0: loL[k] = bzT; loI[k] = bzI
    return hiL, hiI, loL, loI
@njit(cache=True)
def cisdRef(O, C, kx, side):
    j = kx
    if side == -1:
        while j > 0 and not (C[j] > O[j]): j -= 1
        while j > 0 and C[j - 1] > O[j - 1]: j -= 1
    else:
        while j > 0 and not (C[j] < O[j]): j -= 1
        while j > 0 and C[j - 1] < O[j - 1]: j -= 1
    return O[j]
@njit(cache=True)
def trig(O, Hh, Ll, C, hiL, hiI, loL, loI, cisd, W, mlook):
    n = len(C); ok = np.empty(n * 2, np.int64); od = np.empty(n * 2, np.int64); oe = np.empty(n * 2); m = 0
    cur = np.array([-2, -2]); arm = np.array([False, False]); st = np.array([0, 0]); ks = np.array([0, 0]); ex = np.array([0.0, 0.0]); kx = np.array([0, 0])
    for k in range(mlook + 3, n):
        for s in range(2):
            d = -1 if s == 0 else 1; idv = hiI[k] if d == -1 else loI[k]; lev = hiL[k] if d == -1 else loL[k]
            if idv != cur[s]: cur[s] = idv; arm[s] = idv >= 0; st[s] = 0
            if st[s] == 1:
                if k - ks[s] > W or idv < 0: st[s] = 0
                elif (Hh[k] > ex[s]) if d == -1 else (Ll[k] < ex[s]): ex[s] = Hh[k] if d == -1 else Ll[k]; kx[s] = k
            elif arm[s] and ((Hh[k] > lev) if d == -1 else (Ll[k] < lev)):
                arm[s] = False; st[s] = 1; ks[s] = k; ex[s] = Hh[k] if d == -1 else Ll[k]; kx[s] = k
            if st[s] != 1: continue
            fire = False
            if cisd:
                r = cisdRef(O, C, kx[s], d); fire = (C[k] < r) if d == -1 else (C[k] > r)
            else:
                j = k - 1
                while j >= ks[s] - mlook and j >= 2:
                    if d == -1 and Ll[j] > Hh[j - 2]: fire = C[k] < Hh[j - 2]; break
                    if d == 1 and Hh[j] < Ll[j - 2]: fire = C[k] > Ll[j - 2]; break
                    j -= 1
            if fire: ok[m] = k; od[m] = d; oe[m] = ex[s]; m += 1; st[s] = 0
    return ok[:m], od[:m], oe[:m]
@njit(cache=True)
def simM15(k, d, e, sl, tp, lim, H, L, C, SP, SL_, hold, expn):
    n = len(k); R = np.full(n, np.nan); F = np.full(n, -1, np.int64); X = np.full(n, -1, np.int64); N = len(C)
    for s in range(n):
        f = -1; j = k[s] + 1
        if lim:
            while j < N and j <= k[s] + expn:
                if (L[j] <= e[s]) if d[s] == 1 else (H[j] >= e[s]): f = j; break
                if (H[j] >= tp[s]) if d[s] == 1 else (L[j] <= tp[s]): break
                j += 1
            if f < 0: continue
        else:
            f = k[s] + 1
            if f >= N: continue
        r = abs(e[s] - sl[s]); px = np.nan; j = f
        for j in range(f, min(N, f + hold + 1)):
            if (L[j] <= sl[s]) if d[s] == 1 else (H[j] >= sl[s]): px = sl[s]; break
            if (j > f or not lim) and ((H[j] >= tp[s]) if d[s] == 1 else (L[j] <= tp[s])): px = tp[s]; break
        if px != px: px = C[j]
        R[s] = (px - e[s]) * d[s] / r - (SP[f] + SL_[f]) / r; F[s] = f; X[s] = j
    return R, F, X
def mk(k, d, ext, en, rr):
    sl = ext - d * 0.1 * a15[k]; dist = np.maximum(np.abs(en - sl), 0.5 * a15[k]); return en - d * dist, en + d * rr * dist, dist
def feats(name, k, d, e, sl, tp, dist, R, F, X):
    T = mT[k]
    return pd.DataFrame(dict(setup=name, k=k, tm=T, d=d, e=e, sl=sl, tp=tp, R=R, fill=F, exit=X, hr=((T // 3600) + 7) % 24,
                             th=trend_at(T, H1, 'e21', 3, 3) == d, td=trend_at(T, D1, 'e50', 5, 55) == d, pd=(e - pdmid_at(T)) * d < 0,
                             cost=(msp[k] + mslip[k]) / dist, act=act_rel(a15, 96 * 5)[k], ema=(mc[k] - e50_15[k]) * d > 0,
                             room2=True, sweep=True, rr=np.abs(tp - e) / dist))
kB, dB, xB = trig(mo, mh, ml, mc, crtHi, crtId, crtLo, crtId, True, 8, 6)
slB, tpB, dsB = mk(kB, dB, xB, mc[kB], 3.0)
RB, FB, XB = simM15(kB, dB, mc[kB], slB, tpB, False, mh, ml, mc, msp, mslip, 96, 0)
B = feats('B', kB, dB, mc[kB], slB, tpB, dsB, RB, FB, XB)
zhL, zhI, zlL, zlI = zones(mc, mT, H4['end'], H4['h'], H4['l'], H4['atr'])
kC, dC, xC = trig(mo, mh, ml, mc, zhL, zhI, zlL, zlI, False, 24, 6)
enC = np.full(len(kC), np.nan)
for i, (k, d) in enumerate(zip(kC, dC)):
    for j in range(k, max(k - 8, 2) - 1, -1):
        if d == 1 and ml[j] > mh[j - 2] and ml[j] < mc[k]: enC[i] = ml[j]; break
        if d == -1 and mh[j] < ml[j - 2] and mh[j] > mc[k]: enC[i] = mh[j]; break
okC = np.isfinite(enC) & ((enC - xC) * dC > 0); kC, dC, xC, enC = kC[okC], dC[okC], xC[okC], enC[okC]
slC, tpC, dsC = mk(kC, dC, xC, enC, 2.5)
RC, FC, XC = simM15(kC, dC, enC, slC, tpC, True, mh, ml, mc, msp, mslip, 96, 12)
C = feats('C', kC, dC, enC, slC, tpC, dsC, RC, FC, XC)
print('B:', len(B), 'C:', len(C), f'{time.time()-T0:.0f}s', flush=True)

# ------------------------------------------------ đánh giá
SIGS = {'A': A, 'B': B, 'C': C}
for nm in list(SIGS):
    SIGS[nm] = SIGS[nm].sort_values('k').reset_index(drop=True); S = SIGS[nm]
    S['year'] = pd.to_datetime(S['tm'], unit='s').dt.year.values
    pass
ORIG = {'A': lambda S: S.th & S.hr.between(19, 23), 'B': lambda S: S.th & S.td & S.hr.between(19, 23), 'C': lambda S: S.th}
def take(S, m):                     # 1 lệnh mỗi lúc cho mỗi setup
    S = S[m & np.isfinite(S.R)]; keep = []; busy = -1
    for k, f, x in zip(S.k.values, S.fill.values, S.exit.values):
        if k > busy: keep.append(True); busy = x
        else: keep.append(False)
    return S[np.array(keep, bool)] if len(S) else S
def stats(S):
    R = S.R.values; n = len(R)
    if n == 0: return dict(n=0, exp=0, wr=0, tot=0, dd=0, ms=0, pos=0, ys={})
    eq = np.cumsum(R); ms = st = 0
    for x in R: st = st + 1 if x < 0 else 0; ms = max(ms, st)
    ys = {int(y): [int((S.year == y).sum()), round(float(R[S.year.values == y].sum()), 1)] for y in YEARS}
    return dict(n=n, exp=round(float(R.mean()), 3), wr=round(100 * float((R > 0).mean()), 1), tot=round(float(R.sum()), 1), dd=round(float(np.max(np.maximum.accumulate(eq) - eq)), 1),
                ms=ms, pos=sum(1 for y in YEARS if ys[y][0] and ys[y][1] > 0), ys=ys, per_m=round(n / 71, 1))
SESS = {'Á 07-14h': (7, 13), 'London 14-19h': (14, 18), 'NY 19-24h': (19, 23), 'Đêm 00-07h': (0, 6)}
FEAT = {'A': ['th', 'td', 'pd', 'ema', 'room2', 'sweep', 'lowcost', 'active'], 'B': ['th', 'td', 'pd', 'ema', 'lowcost', 'active'], 'C': ['th', 'td', 'pd', 'ema', 'lowcost', 'active']}
res = {'market': MK, 'setups': {}}
for name, S in SIGS.items():
    S = S[S.tm >= START].copy(); S['lowcost'] = S.cost <= 0.10; S['active'] = S.act >= 1.0
    SIGS[name] = S
    out = {'orig': stats(take(S, ORIG[name](S))), 'sess': {}, 'combos': []}
    base = ORIG[name](S) | True
    nonhour = S.th & (S.td if name == 'B' else True)
    for sn, (a, b) in SESS.items(): out['sess'][sn] = stats(take(S, nonhour & S.hr.between(a, b)))
    out['allhours_orig_filters'] = stats(take(S, nonhour))
    # điểm chất lượng = số yếu tố hợp lưu đạt
    F = FEAT[name]; S['score'] = S[F].sum(axis=1)
    out['by_score'] = {int(v): stats(take(S, S.score == v)) for v in sorted(S.score.unique())}
    out['by_feat'] = {f: [stats(take(S, S[f])), stats(take(S, ~S[f]))] for f in F}
    # tìm tổ hợp bộ lọc (mọi giờ) — tối đa 4 yếu tố bắt buộc
    for r_ in range(0, 5):
        for comb in itertools.combinations(F, r_):
            m = np.ones(len(S), bool)
            for f in comb: m &= S[f].values
            st_ = stats(take(S, m)); st_['filters'] = list(comb)
            if st_['n'] >= 30: out['combos'].append(st_)
    sc = lambda n_, s_: (s_ / n_) * np.sqrt(n_) if n_ >= 30 else -9
    folds = []; on = 0; os_ = 0.0
    for Y in (2023, 2024, 2025, 2026):
        tr = list(range(2021, Y)); best = max(out['combos'], key=lambda r: sc(sum(r['ys'][y][0] for y in tr), sum(r['ys'][y][1] for y in tr)))
        tn, ts = best['ys'][Y]; folds.append(dict(test=Y, pick=best['filters'], n=tn, R=ts)); on += tn; os_ += ts
    out['wf'] = dict(folds=folds, oos_n=on, oos_exp=round(os_ / max(on, 1), 3))
    out['top'] = sorted([x for x in out['combos'] if x['n'] >= 60 and x['pos'] >= 5], key=lambda r: -sc(r['n'], r['tot']))[:8]
    res['setups'][name] = out
    print(f"\n===== {MK} setup {name}")
    o_ = out['orig']; print(f"  GỐC (có lọc giờ): {o_['n']} lệnh {o_['exp']:+.3f}R WR {o_['wr']}% {o_['pos']}/6 năm DD {o_['dd']}R")
    a_ = out['allhours_orig_filters']; print(f"  BỎ lọc giờ, giữ lọc xu hướng: {a_['n']} lệnh {a_['exp']:+.3f}R {a_['pos']}/6 năm DD {a_['dd']}R")
    for sn, v in out['sess'].items(): print(f"    {sn:14s} {v['n']:5d} lệnh {v['exp']:+.3f}R {v['pos']}/6 năm")
    print('  theo điểm hợp lưu (mọi giờ):', {k: (v['n'], v['exp']) for k, v in out['by_score'].items()})
    print('  từng yếu tố (có / không):', {f: ((a['n'], a['exp']), (b['n'], b['exp'])) for f, (a, b) in out['by_feat'].items()})
    print(f"  WF chọn bộ lọc mọi giờ: ngoài mẫu {out['wf']['oos_n']} lệnh {out['wf']['oos_exp']:+.3f}R", [(f['test'], f['pick'], f['n'], f['R']) for f in out['wf']['folds']])
    for x in out['top'][:6]: print(f"    top {x['filters']}: {x['n']} lệnh ({x['per_m']}/tháng) {x['exp']:+.3f}R WR {x['wr']}% {x['pos']}/6 năm DD {x['dd']}R chuỗi thua {x['ms']}")

# ------------------------------------------------ luật "mọi giờ – chỉ lệnh chất lượng" (đề xuất cho indicator): giữ lệnh trong khung giờ gốc + thêm lệnh ngoài giờ đạt đủ hợp lưu
RULE = {'A': lambda S: (S.th & S.hr.between(19, 23)) | (S.td & S.sweep & S.room2 & S.active),
        'B': lambda S: (S.th & S.td & S.hr.between(19, 23)) | (S.th & S.td & S.active),
        'C': lambda S: S.th}
res['rule'] = {}
print('\n===== LUẬT MỚI (mọi giờ, chỉ lệnh chất lượng)')
for name, S in SIGS.items():
    m = RULE[name](S); st_ = stats(take(S, m)); out_ = stats(take(S, m & ~S.hr.between(19, 23)))
    res['rule'][name] = dict(all=st_, outside=out_)
    print(f"  {name}: {st_['n']} lệnh ({st_['per_m']}/tháng) {st_['exp']:+.3f}R WR {st_['wr']}% {st_['pos']}/6 năm DD {st_['dd']}R chuỗi thua {st_['ms']} | riêng lệnh ngoài 19-24h: {out_['n']} lệnh {out_['exp']:+.3f}R {out_['pos']}/6 năm", st_['ys'])
if REVIEW:
    t0 = pd.Timestamp(REVIEW, tz='UTC').timestamp(); rows = []
    for name, S in SIGS.items():
        for _, s in S[S.tm >= t0].iterrows():
            rows.append(dict(setup=name, vn=str(pd.to_datetime(int(s['tm']) + 7 * 3600, unit='s'))[5:16], d='MUA' if s.d == 1 else 'BÁN', e=round(float(s.e), 2), sl=round(float(s.sl), 2),
                             tp=round(float(s.tp), 2), R=None if not np.isfinite(s.R) else round(float(s.R), 2), hr=int(s.hr),
                             **{f: bool(s[f]) for f in ('th', 'td', 'pd', 'ema', 'room2', 'sweep', 'lowcost', 'active')}))
    res['review'] = rows
    for name, S in SIGS.items():
        W = S[S.tm >= t0]
        for tag, m in (('tất cả tín hiệu', np.ones(len(W), bool)), ('luật gốc', ORIG[name](W).values), ('luật mới', RULE[name](W).values)):
            Q = take(W, m); print(f"  tuần qua {name} — {tag}: {len(Q)} lệnh, tổng {Q.R.sum():+.1f}R", [(str(pd.to_datetime(int(x) + 7 * 3600, unit='s'))[5:16], 'MUA' if d == 1 else 'BÁN', round(float(r), 2)) for x, d, r in zip(Q.tm, Q.d, Q.R)] if tag != 'tất cả tín hiệu' else '')
    print('\n===== tín hiệu từ', REVIEW, '(giờ VN) — R = kết quả nếu vào lệnh (None = không khớp / chưa xong)')
    for r in rows: print('  ', r)
res['secs'] = round(time.time() - T0)
json.dump(res, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, default=lambda x: x.tolist() if hasattr(x, 'tolist') else str(x))
print('xong', res['secs'], 's')
