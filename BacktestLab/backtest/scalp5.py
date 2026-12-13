"""Hệ thống "Scalping 5 bước" (TikTok @smartmoneylab.gold, thư mục Documents/Trade For Beginer/Các bước vào lệnh cho M15) — backtest trên nến dựng từ tick Exness XAUUSDm.
 B1  M15: hướng theo cấu trúc (BOS/CHoCH = nến đóng cửa vượt swing gần nhất).
 B2  M15: POI = PDH/PDL, FVG M15 chưa bị lấp, hỗ trợ/kháng cự (swing H1). Ngồi im tới khi giá chạm POI (ưu tiên 9:30 NY).
 B3-4 khung nhỏ (M1 như video; M5 để so sánh): sau khi chạm POI chờ CHoCH (đóng cửa vượt đỉnh/đáy swing gần nhất) + trong nhịp phá có FVG
      → lệnh chờ ở 50% FVG, SL dưới đáy nơi phe mua phản ứng (đáy nhịp); dời hòa vốn khi giá phá đỉnh nhịp (BOS tiếp theo).
 B5  chốt 50% ở 4R, phần còn lại gồng tới PDH/PDL hoặc tới khi có CHoCH ngược ở khung nhỏ.
 B6  bộ lọc Fibonacci: FVG/điểm vào nằm trong vùng 0.5–0.618 của sóng đẩy.
Chi phí: spread thật từng phút + 0.05$ trượt giá + swap. SL chạm trước TP nếu cùng nến. Dùng: python scalp5.py <M1 csv> <json ra>
"""
import sys, os, json, itertools, time, types
try: import pandas as pd
except ImportError:
    for _m in [m for m in sys.modules if m.startswith('pandas')]: del sys.modules[_m]
    sys.modules['pandas._libs.testing'] = types.ModuleType('pandas._libs.testing'); import pandas as pd
import numpy as np
from numba import njit
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eng import load, htf, ind
sys.stdout.reconfigure(encoding='utf-8')
T0 = time.time(); SRC, OUT = sys.argv[1], sys.argv[2]
SWAP, SLIP = 0.5, 0.05
df = load(SRC, '2020-10-01')
df['b_m5'] = df['time'] // 300; df['b_m15'] = df['time'] // 900; df['b_h1'] = df['time'] // 3600
B = {k: htf(df, 'b_' + k.lower(), bar=60) for k in ('M5', 'M15', 'H1', 'D1')}
mt = df['time'].values.astype(np.int64)
mo, mh, ml, mc = (df[k].values.astype(np.float64) for k in ('open', 'high', 'low', 'close'))
msp = df['spread'].fillna(df['spread'].median()).values.astype(np.float64)
mnym = df['nym'].values.astype(np.int64)
B['M1'] = ind(mo, mh, ml, mc, df['volume'].values.astype(np.float64)); B['M1'].update(end=mt + 60, first=mt, i0=np.arange(len(mt)), i1=np.arange(len(mt)))
del df
D1, M15, H1 = B['D1'], B['M15'], B['H1']
print(f'M1 {len(mt):,} nến {pd.to_datetime(mt[0], unit="s").date()} → {pd.to_datetime(mt[-1], unit="s").date()}, nạp {time.time()-T0:.0f}s', flush=True)
START = pd.Timestamp('2021-01-01', tz='UTC').timestamp(); YEARS = list(range(2021, 2027))

@njit(cache=True)
def swings(h, l, k):
    """đỉnh/đáy fractal(k) đã xác nhận tính tới nến j: mức + chỉ số nến của swing (-1 nếu chưa có)"""
    n = len(h); HL = np.full(n, np.nan); HB = np.full(n, -1, np.int64); LL = np.full(n, np.nan); LB = np.full(n, -1, np.int64)
    hl = np.nan; hb = -1; ll = np.nan; lb = -1
    for j in range(n):
        t = j - k
        if t >= k:
            okh = True; okl = True
            for q in range(t - k, t + k + 1):
                if q == t: continue
                if (q < t and h[q] >= h[t]) or (q > t and h[q] > h[t]): okh = False
                if (q < t and l[q] <= l[t]) or (q > t and l[q] < l[t]): okl = False
            if okh: hl = h[t]; hb = t
            if okl: ll = l[t]; lb = t
        HL[j] = hl; HB[j] = hb; LL[j] = ll; LB[j] = lb
    return HL, HB, LL, LB

@njit(cache=True)
def gen(h, l, c, HiL, HiB, atrz, zs, ze, ztop, zbot, W, canc, minf):
    """không gian 'lệnh mua' (lệnh bán: truyền giá đảo dấu). Mỗi POI: lần chạm đầu → chờ CHoCH + FVG trong nhịp phá (tối đa W nến)."""
    N = len(c); nz = len(zs); m = 0
    oj = np.empty(nz, np.int64); oz = np.empty(nz, np.int64); oLw = np.empty(nz); oHh = np.empty(nz); oft = np.empty(nz); ofb = np.empty(nz); oc1 = np.empty(nz); otc = np.empty(nz, np.int64)
    for z in range(nz):
        j = zs[z]; touch = -1
        while j < N and j < ze[z]:
            if l[j] <= ztop[z]: touch = j; break
            j += 1
        if touch < 0: continue
        Lw = l[touch]; li = touch
        for j in range(touch, min(N, touch + W)):
            if l[j] < Lw: Lw = l[j]; li = j
            if c[j] < zbot[z] - canc * atrz[j]: break                       # POI bị đâm xuyên → bỏ
            if j > li and HiB[j] >= 0 and c[j] > HiL[j] and c[j - 1] <= HiL[j]:   # CHoCH: nến đóng cửa vượt đỉnh swing gần nhất
                t = j; fnd = -1
                while t >= li + 2:
                    if l[t] - h[t - 2] >= minf * atrz[j]: fnd = t; break
                    t -= 1
                if fnd < 0: break                                            # không có FVG trong nhịp phá → bỏ qua (luật của video)
                Hh = Lw
                for q in range(li, j + 1): Hh = max(Hh, h[q])
                oj[m] = j; oz[m] = z; oLw[m] = Lw; oHh[m] = Hh; oft[m] = l[fnd]; ofb[m] = h[fnd - 2]; oc1[m] = l[fnd - 2]; otc[m] = touch; m += 1
                break
    return oj[:m], oz[:m], oLw[:m], oHh[:m], oft[:m], ofb[:m], oc1[:m], otc[:m]

@njit(cache=True)
def simulate(i0, d, e, sl, tp1, half, rt, bel, useBE, ex, H, L, C, SP, DAY, LoL, LoB, HiL, HiB, maxhold, slip, swap):
    N = len(C); m = len(i0); R = np.full(m, np.nan); F = np.full(m, -1, np.int64); X = np.full(m, -1, np.int64); busy = -1
    for s in range(m):
        j = i0[s]
        if j <= busy or j >= N - 2: continue
        r = abs(e[s] - sl[s])
        if r <= 0: continue
        fill = -1; k = j + 1
        while k < N and k <= ex[s]:
            if d[s] == 1:
                if L[k] <= e[s]: fill = k; break
                if H[k] >= tp1[s]: break
            else:
                if H[k] >= e[s]: fill = k; break
                if L[k] <= tp1[s]: break
            k += 1
        if fill < 0: continue
        end = min(N - 1, fill + maxhold); cur = sl[s]; res = 0.0; rem = 1.0; took = False; be = False; xk = end
        for k in range(fill, end + 1):
            if (L[k] <= cur) if d[s] == 1 else (H[k] >= cur):
                res += rem * (cur - e[s]) * d[s]; rem = 0.0; xk = k; break
            if k > fill:
                if not took:
                    if (H[k] >= tp1[s]) if d[s] == 1 else (L[k] <= tp1[s]):
                        if half[s]:
                            res += 0.5 * (tp1[s] - e[s]) * d[s]; rem = 0.5; took = True; cur = e[s]
                            continue
                        res += (tp1[s] - e[s]) * d[s]; rem = 0.0; xk = k; break
                else:
                    if rt[s] == rt[s] and ((H[k] >= rt[s]) if d[s] == 1 else (L[k] <= rt[s])):
                        res += rem * (rt[s] - e[s]) * d[s]; rem = 0.0; xk = k; break
                    if d[s] == 1 and LoB[k] > fill and C[k] < LoL[k]:
                        res += rem * (C[k] - e[s]); rem = 0.0; xk = k; break
                    if d[s] == -1 and HiB[k] > fill and C[k] > HiL[k]:
                        res += rem * (e[s] - C[k]); rem = 0.0; xk = k; break
            if useBE and not be and ((C[k] > bel[s]) if d[s] == 1 else (C[k] < bel[s])):
                be = True
                if (cur < e[s]) if d[s] == 1 else (cur > e[s]): cur = e[s]
        if rem > 0: res += rem * (C[end] - e[s]) * d[s]
        nights = DAY[xk] - DAY[fill]
        R[s] = res / r - (SP[fill] + slip + swap * nights) / r
        F[s] = fill; X[s] = xk; busy = xk
    return R, F, X

def fractal(X, k):
    h, l, e = X['h'], X['l'], X['end']; n = len(h); out = []
    for side, a in ((1, h), (-1, l)):
        P = []
        for j in range(k, n - k):
            Lf, Rt = a[j - k:j], a[j + 1:j + k + 1]
            if side == 1 and a[j] > Lf.max() and a[j] >= Rt.max(): P.append((a[j], e[j + k], e[j]))
            if side == -1 and a[j] < Lf.min() and a[j] <= Rt.min(): P.append((a[j], e[j + k], e[j]))
        out.append(np.array(P))
    return out

# ------------------------------------------------ B1: cấu trúc M15 (BOS/CHoCH bằng giá đóng cửa vượt swing fractal(2) đã xác nhận)
fh, fl = fractal(M15, 2)
def struct_state(X, fh, fl):
    c, e = X['c'], X['end']; st = np.zeros(len(c), np.int64); s = 0; ih = il = 0; hv = lv = np.nan
    for i in range(len(c)):
        while ih < len(fh) and fh[ih, 1] <= e[i]: hv = fh[ih, 0]; ih += 1
        while il < len(fl) and fl[il, 1] <= e[i]: lv = fl[il, 0]; il += 1
        if hv == hv and c[i] > hv: s = 1
        elif lv == lv and c[i] < lv: s = -1
        st[i] = s
    return st
M15['st'] = struct_state(M15, fh, fl)
def at_closed(X, key, t):
    i = np.searchsorted(X['end'], t, side='right') - 1
    return np.where(i >= 0, X[key][np.clip(i, 0, None)], 0)
def trend_ema(X, t, n=3, ek='e21'):
    i = np.clip(np.searchsorted(X['end'], t, side='right') - 1, 0, None); c, m, mp = X['c'][i], X[ek][i], X[ek][np.clip(i - n, 0, None)]
    return np.where((c > m) & (m > mp), 1, np.where((c < m) & (m < mp), -1, 0))

# ------------------------------------------------ B2: POI (thời điểm bắt đầu có hiệu lực, hết hạn, đỉnh/đáy vùng) cho lệnh mua / bán
def pois():
    h, l, e, a = M15['h'], M15['l'], M15['end'], M15['atr']; P = {1: [], -1: []}
    for i in range(2, len(h)):
        if l[i] - h[i - 2] >= 0.1 * a[i]: P[1].append((e[i], e[i] + 2 * 86400, l[i], h[i - 2], 0))      # FVG tăng: chạm mép trên
        if l[i - 2] - h[i] >= 0.1 * a[i]: P[-1].append((e[i], e[i] + 2 * 86400, h[i], l[i - 2], 0))     # FVG giảm: chạm mép dưới
    for i in range(len(D1['end']) - 1):
        P[1].append((D1['end'][i], D1['end'][i + 1], D1['l'][i], D1['l'][i], 1))                           # PDL
        P[-1].append((D1['end'][i], D1['end'][i + 1], D1['h'][i], D1['h'][i], 1))                          # PDH
    sh, sl_ = fractal(H1, 3)
    for lv, ce, _ in sl_: P[1].append((ce, ce + 5 * 86400, lv, lv, 2))                                    # hỗ trợ = đáy swing H1
    for lv, ce, _ in sh: P[-1].append((ce, ce + 5 * 86400, lv, lv, 2))                                    # kháng cự = đỉnh swing H1
    return {d: np.array(sorted(v)) for d, v in P.items()}
POI = pois()
print('POI mua/bán', len(POI[1]), len(POI[-1]), f'{time.time()-T0:.0f}s', flush=True)

# ------------------------------------------------ B3-4: tín hiệu ở khung nhỏ
TFS = {'M1': dict(X=B['M1'], W=120, exp=30, hold=360), 'M5': dict(X=B['M5'], W=24, exp=6, hold=72)}
SIG = {}; LTF = {}
for tf, cfg in TFS.items():
    X = cfg['X']; o, h, l, c = X['o'], X['h'], X['l'], X['c']; first = X['first']; end = X['end']
    sp = msp[X['i1']]; nym = mnym[X['i0']]
    day = (np.searchsorted(D1['first'], first, side='right') - 1).astype(np.int64)
    atrz = M15['atr'][np.clip(np.searchsorted(M15['end'], end, side='right') - 1, 0, None)]
    LTF[tf] = dict(h=h, l=l, c=c, sp=sp, day=day, end=end, nym=nym, atr=X['atr'])
    for k in (2, 3):
        HL, HB, LL, LB = swings(h, l, k)
        LTF[tf][k] = (HL, HB, LL, LB)
        rows = []
        for d in (1, -1):
            Z = POI[d]
            zs = np.searchsorted(first, Z[:, 0], side='left').astype(np.int64); ze = np.searchsorted(first, Z[:, 1], side='left').astype(np.int64)
            if d == 1: out = gen(h, l, c, HL, HB, atrz, zs, ze, Z[:, 2].copy(), Z[:, 3].copy(), cfg['W'], 0.3, 0.03)
            else: out = gen(-l, -h, -c, -LL, LB, atrz, zs, ze, -Z[:, 2], -Z[:, 3], cfg['W'], 0.3, 0.03)
            j, z, Lw, Hh, ft, fb, c1, tc = out
            rows.append(pd.DataFrame(dict(j=j, d=d, typ=Z[z, 4].astype(int), Lw=Lw, Hh=Hh, ft=ft, fb=fb, c1=c1, touch=tc)))
        S = pd.concat(rows).sort_values(['j', 'typ']).reset_index(drop=True)
        t = end[S.j.values]; d = S.d.values
        S['t'] = t; S['nym'] = nym[S.j.values]; S['atrz'] = atrz[S.j.values]; S['buf'] = 0.1 * X['atr'][S.j.values]
        S['tm'] = at_closed(M15, 'st', t); S['th'] = trend_ema(H1, t)
        i1 = np.clip(np.searchsorted(D1['end'], t, side='right') - 1, 0, None)
        e50, e50p = D1['e50'][i1], D1['e50'][np.clip(i1 - 5, 0, None)]
        S['td'] = np.where((D1['c'][i1] > e50) & (e50 > e50p), 1, np.where((D1['c'][i1] < e50) & (e50 < e50p), -1, 0))
        S['pdx'] = np.where(d == 1, D1['h'][i1], -D1['l'][i1])          # mục tiêu phần gồng (không gian lệnh mua)
        S['ex'] = np.minimum(S.j.values + cfg['exp'], len(c) - 1)
        S = S[S.t >= START].reset_index(drop=True)
        SIG[(tf, k)] = S
        print(tf, 'k', k, 'tín hiệu', len(S), 'mua', int((S.d == 1).sum()), f'{time.time()-T0:.0f}s', flush=True)

# ------------------------------------------------ lưới tham số
POIS = {'fvg': (0,), 'pdhl': (1,), 'sr': (2,), 'any': (0, 1, 2)}
TRN = ('none', 'm15s', 'h1', 'd1h1')
SESS = {'nyam': (570, 720), 'ny': (480, 960), 'ldnny': (180, 720), 'all': (0, 1440)}
FIB = ('none', 'gz', 'deep'); ENT = ('mid', 'edge'); SLM = ('swing', 'fvg'); MINR = (0.0, 0.25)
MG = ('R2', 'R3', 'R4', 'R6', 'video', 'vpd'); BE = (False, True)

def prep(S, ent, slm):
    e = np.where(ent == 'mid', (S.ft.values + S.fb.values) / 2, S.ft.values)
    sl = (S.Lw.values if slm == 'swing' else np.minimum(S.c1.values, S.fb.values)) - S.buf.values
    retr = (S.Hh.values - e) / np.maximum(S.Hh.values - S.Lw.values, 1e-9)
    return e, sl, retr
def run(tf, k, poi, trn, ss, fib, ent, slm, minr, mg, be, slip=SLIP, spadd=0.0, minn=30, ret=False):
    S = SIG[(tf, k)]; e, sl, retr = PRE[(tf, k, ent, slm)]; d = S.d.values; r = e - sl
    m = np.isin(S.typ.values, POIS[poi]) & (r > 0) & (r >= minr * S.atrz.values)
    a, b = SESS[ss]; m &= (S.nym.values >= a) & (S.nym.values < b)
    if trn == 'm15s': m &= S.tm.values == d
    elif trn == 'h1': m &= S.th.values == d
    elif trn == 'd1h1': m &= (S.td.values == d) & (S.th.values == d)
    if fib == 'gz': m &= (retr >= 0.5) & (retr <= 0.618)
    elif fib == 'deep': m &= retr >= 0.5
    RR = {'R2': 2, 'R3': 3, 'R4': 4, 'R6': 6}.get(mg, 4)
    if mg == 'vpd': m &= S.pdx.values >= e + RR * r
    idx = np.where(m)[0]
    if len(idx):
        _, u = np.unique(S.j.values[idx], return_index=True); idx = idx[np.sort(u)]
    if len(idx) < minn: return None
    dd = d[idx].astype(np.int64)
    E, SL_, Rr = e[idx] * dd, sl[idx] * dd, r[idx]
    tp1 = E + dd * RR * Rr; half = np.full(len(idx), mg in ('video', 'vpd'))
    pdx = S.pdx.values[idx] * dd; rt = np.where((pdx - tp1) * dd > 0, pdx, np.nan)
    bel = S.Hh.values[idx] * dd
    L_ = LTF[tf]; HL, HB, LL, LB = L_[k]
    R, F, Xx = simulate(S.j.values[idx].astype(np.int64), dd, E, SL_, tp1, half, rt, bel, be, S.ex.values[idx].astype(np.int64),
                        L_['h'], L_['l'], L_['c'], L_['sp'] + spadd, L_['day'], LL, LB, HL, HB, TFS[tf]['hold'], slip, SWAP)
    ok = np.isfinite(R)
    if ok.sum() < minn: return None
    out = (F[ok], Xx[ok], dd[ok], R[ok], Rr[ok], L_['sp'][F[ok]])
    return out
PRE = {(tf, k, en, sm): prep(SIG[(tf, k)], en, sm) for (tf, k) in SIG for en in ENT for sm in SLM}

def stats_of(Rr, yy):
    n = len(Rr); w = Rr[Rr > 0]; lo = Rr[Rr < 0]; eq = np.cumsum(Rr); dd = float(np.max(np.maximum.accumulate(eq) - eq))
    st = ms = 0
    for x in Rr:
        st = st + 1 if x < 0 else 0; ms = max(ms, st)
    ys = {int(y): [int((yy == y).sum()), round(float(Rr[yy == y].sum()), 2)] for y in YEARS}
    return dict(n=n, wr=round(len(w) / n * 100, 1), exp=round(float(Rr.mean()), 3), tot=round(float(Rr.sum()), 1), pf=round(float(w.sum() / -lo.sum()), 2) if len(lo) else 99,
                dd=round(dd, 1), ms=ms, ys=ys, pos_years=sum(1 for y in YEARS if ys[y][0] and ys[y][1] > 0))
KEYS = ('tf', 'k', 'poi', 'trn', 'ss', 'fib', 'ent', 'slm', 'minr', 'mg', 'be')
MONTHS = (mt[-1] - START) / (30.44 * 86400)
rows = []
for tf, k in SIG:
    tmt = LTF[tf]['end']
    for cfg in itertools.product(POIS, TRN, SESS, FIB, ENT, SLM, MINR, MG, BE):
        out = run(tf, k, *cfg)
        if out is None: continue
        F, Xx, dd_, R, Rk, spf = out
        st = stats_of(R, pd.to_datetime(tmt[F], unit='s').year.values)
        st.update(dict(zip(KEYS, (tf, k) + cfg)))
        st['risk_usd'] = round(float(np.median(Rk)), 2); st['cost_r'] = round(float(np.median((spf + SLIP) / Rk)), 3)
        st['per_month'] = round(st['n'] / MONTHS, 1); st['hold_min'] = round(float(np.median((tmt[Xx] - tmt[F]) / 60)), 0)
        st['id'] = len(rows); rows.append(st)
print(f'{len(rows)} tổ hợp, {sum(r["n"] for r in rows):,} lệnh, {time.time()-T0:.0f}s', flush=True)

score = lambda n_, s_: (s_ / n_) * np.sqrt(n_) if n_ >= 40 else -9
def agg(r, ys): return sum(r['ys'][y][0] for y in ys), sum(r['ys'][y][1] for y in ys)
def wf(rs):
    folds = []; on = 0; os_ = 0.0
    for Y in (2023, 2024, 2025, 2026):
        tr_y = list(range(2021, Y)); best = max(rs, key=lambda r: score(*agg(r, tr_y)))
        tn, ts = best['ys'][Y]; folds.append({'test': Y, 'pick': {k: best[k] for k in KEYS}, 'test_n': tn, 'test_R': ts}); on += tn; os_ += ts
    return {'folds': folds, 'oos_n': on, 'oos_R': round(os_, 2), 'oos_exp': round(os_ / on, 3) if on else 0}
def short(r): return {k: r[k] for k in KEYS + ('n', 'wr', 'exp', 'tot', 'pf', 'dd', 'ms', 'pos_years', 'ys', 'risk_usd', 'cost_r', 'per_month', 'hold_min')}
res = {'months': round(MONTHS, 1), 'combos': len(rows), 'tf': {}}
VIDEO = dict(poi='any', trn='m15s', ss='nyam', fib='gz', ent='mid', slm='swing', minr=0.0, mg='video', be=True)
for tf in TFS:
    R_ = [r for r in rows if r['tf'] == tf]
    pos = [r for r in R_ if r['exp'] > 0]
    big = [r for r in R_ if r['n'] >= 100]
    lit = [r for r in R_ if all(r[k] == v for k, v in VIDEO.items())]
    lit_any = [r for r in R_ if all(r[k] == v for k, v in VIDEO.items() if k not in ('fib', 'ss'))]
    rob = sorted([r for r in R_ if r['n'] >= 60 and r['pos_years'] >= 5], key=lambda r: -score(r['n'], r['tot']))[:15]
    by = {}
    for dim in ('poi', 'trn', 'ss', 'fib', 'ent', 'slm', 'minr', 'mg', 'be', 'k'):
        by[dim] = {str(v): round(float(np.mean([r['exp'] for r in big if r[dim] == v])), 3) if any(r[dim] == v for r in big) else None
                   for v in sorted(set(r[dim] for r in R_), key=str)}
    res['tf'][tf] = dict(n_cfg=len(R_), pct_pos=round(100 * len(pos) / max(len(R_), 1), 1), pct_pos_big=round(100 * sum(r['exp'] > 0 for r in big) / max(len(big), 1), 1),
                         median_exp=round(float(np.median([r['exp'] for r in R_])), 3), literal=[short(r) for r in lit], literal_variants=[short(r) for r in sorted(lit_any, key=lambda r: -r['exp'])[:12]],
                         robust=[short(r) for r in rob], by_dim=by, wf=wf(R_))
    T = res['tf'][tf]
    print(f"\n==== {tf}: {T['n_cfg']} cấu hình, dương {T['pct_pos']}% (n≥100: {T['pct_pos_big']}%), kỳ vọng trung vị {T['median_exp']}R | WF ngoài mẫu {T['wf']['oos_n']} lệnh {T['wf']['oos_exp']:+.3f}R", flush=True)
    for f in T['wf']['folds']: print('   WF', f['test'], f['test_n'], 'lệnh', f"{f['test_R']:+.1f}R", f['pick'])
    print('  ĐÚNG VIDEO:', [(x['k'], x['n'], x['wr'], x['exp'], x['pos_years'], x['risk_usd'], x['cost_r']) for x in T['literal']])
    print('  biến thể video (khác giờ/fib):'); [print('    ', {k: x[k] for k in ('k', 'ss', 'fib', 'n', 'wr', 'exp', 'pos_years', 'risk_usd', 'cost_r', 'ms')}) for x in T['literal_variants'][:8]]
    print('  theo tham số (kỳ vọng TB, cấu hình n≥100):'); [print('    ', k, v) for k, v in T['by_dim'].items()]
    print('  bền nhất (n≥60, ≥5 năm dương):'); [print('    ', {k: x[k] for k in KEYS + ('n', 'wr', 'exp', 'tot', 'dd', 'ms', 'pos_years', 'risk_usd', 'cost_r', 'per_month')}) for x in T['robust'][:10]]
# kiểm tra chi phí ×2 cho các cấu hình bền nhất
for tf in TFS:
    for x in res['tf'][tf]['robust'][:5]:
        out = run(*(x[k] for k in KEYS), slip=SLIP * 2, spadd=float(np.median(msp)))
        x['cost2_exp'] = round(float(out[3].mean()), 3) if out else None
    print(tf, 'chi phí ×2:', [x['cost2_exp'] for x in res['tf'][tf]['robust'][:5]])
res['secs'] = round(time.time() - T0)
J = lambda o: o.tolist() if hasattr(o, 'tolist') else (bool(o) if isinstance(o, np.bool_) else str(o))
json.dump(res, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, default=J)
print('xong', res['secs'], 's')
