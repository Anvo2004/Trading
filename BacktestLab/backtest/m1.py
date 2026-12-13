"""Có đánh được khung M1 (lướt nhanh) không? — backtest trên nến M1 dựng từ tick Exness XAUUSDm (spread thật từng phút + trượt giá + swap).
 Phần 1: chính 3 mô hình đang dùng (Sneaky Pivot tại swing, CRT + CISD/MSS/IFVG, FVG khung lớn + IFVG) nhưng tín hiệu & vào lệnh ở M1,
         so với cùng mô hình ở M5 trên cùng dữ liệu; thêm EMA9×21 M1 làm mốc "lướt sóng phổ thông".
 Phần 2: giữ tín hiệu setup B/C (M15) nhưng dùng M1 để vào lệnh chính xác hơn (chờ hồi + CISD M1, SL ngắn, giữ nguyên TP).
Dùng: python m1.py <M1 csv> <json ra> [data/m1.js]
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
B = {k: htf(df, 'b_' + k.lower(), bar=60) for k in ('M5', 'M15', 'H1', 'H4', 'D1')}
mt = df['time'].values.astype(np.int64)
mo, mh, ml, mc = (df[k].values.astype(np.float64) for k in ('open', 'high', 'low', 'close'))
msp = df['spread'].fillna(df['spread'].median()).values.astype(np.float64)
B['M1'] = ind(mo, mh, ml, mc, df['volume'].values.astype(np.float64)); B['M1']['end'] = mt + 60
D1 = B['D1']; mday = (np.searchsorted(D1['first'], mt, side='right') - 1).astype(np.int64)
print(f'M1 {len(mt):,} nến, spread TB {np.nanmean(msp):.3f}, nạp {time.time()-T0:.0f}s', flush=True)
del df
SEC = {'M1': 60, 'M5': 300, 'M15': 900, 'H1': 3600, 'H4': 14400, 'D1': 86400}
START = pd.Timestamp('2021-01-01', tz='UTC').timestamp()
YEARS = list(range(2021, 2027))

# ---------------------------------------------------------------- bộ tạo tín hiệu (giống beg.py)
@njit(cache=True)
def cisd_ref(o, c, kx, side):
    j = kx
    if side == -1:
        while j > 0 and not (c[j] > o[j]): j -= 1
        while j > 0 and c[j - 1] > o[j - 1]: j -= 1
    else:
        while j > 0 and not (c[j] < o[j]): j -= 1
        while j > 0 and c[j - 1] < o[j - 1]: j -= 1
    return o[j]

@njit(cache=True)
def gen_trig(o, h, l, c, hiL, hiID, loL, loID, conf, W, mlook):
    n = len(c); sk = np.empty(n, np.int64); sd = np.empty(n, np.int64); sx = np.empty(n); m = 0
    curH = -2; armH = False; stH = 0; ksH = 0; exH = 0.0; kxH = 0; rH = 0.0
    curL = -2; armL = False; stL = 0; ksL = 0; exL = 0.0; kxL = 0; rL = 0.0
    for k in range(mlook + 3, n):
        if hiID[k] != curH:
            curH = hiID[k]; armH = hiID[k] >= 0; stH = 0
        fire = False
        if stH == 1:
            if k - ksH > W or hiID[k] < 0: stH = 0
            else:
                if h[k] > exH: exH = h[k]; kxH = k
        elif armH and h[k] > hiL[k]:
            armH = False; stH = 1; ksH = k; exH = h[k]; kxH = k
            mn = l[k - mlook]
            for q in range(k - mlook, k):
                if l[q] < mn: mn = l[q]
            rH = mn
        if stH == 1:
            if conf == 0: fire = c[k] < hiL[k]
            elif conf == 1: fire = c[k] < cisd_ref(o, c, kxH, -1)
            elif conf == 2: fire = c[k] < rH
            else:
                for j in range(k - 1, ksH - mlook - 1, -1):
                    if j >= 2 and l[j] > h[j - 2]:
                        fire = c[k] < h[j - 2]; break
            if fire:
                sk[m] = k; sd[m] = -1; sx[m] = exH; m += 1; stH = 0
        if loID[k] != curL:
            curL = loID[k]; armL = loID[k] >= 0; stL = 0
        fire = False
        if stL == 1:
            if k - ksL > W or loID[k] < 0: stL = 0
            else:
                if l[k] < exL: exL = l[k]; kxL = k
        elif armL and l[k] < loL[k]:
            armL = False; stL = 1; ksL = k; exL = l[k]; kxL = k
            mx = h[k - mlook]
            for q in range(k - mlook, k):
                if h[q] > mx: mx = h[q]
            rL = mx
        if stL == 1:
            if conf == 0: fire = c[k] > loL[k]
            elif conf == 1: fire = c[k] > cisd_ref(o, c, kxL, 1)
            elif conf == 2: fire = c[k] > rL
            else:
                for j in range(k - 1, ksL - mlook - 1, -1):
                    if j >= 2 and h[j] < l[j - 2]:
                        fire = c[k] > l[j - 2]; break
            if fire:
                sk[m] = k; sd[m] = 1; sx[m] = exL; m += 1; stL = 0
    return sk[:m], sd[:m], sx[:m]

@njit(cache=True)
def fvg_entry(h, l, c, k, d, W):
    out = np.full(len(k), np.nan)
    for s in range(len(k)):
        kk = k[s]
        for j in range(kk, max(kk - W, 2) - 1, -1):
            if d[s] == 1 and l[j] > h[j - 2] and l[j] < c[kk]: out[s] = l[j]; break
            if d[s] == -1 and h[j] < l[j - 2] and h[j] > c[kk]: out[s] = h[j]; break
    return out

@njit(cache=True)
def fvg_zones(Hh, Hl, Hend, Hatr, e, c, maxage, minsz):
    n = len(e); bt = np.full(n, np.nan); bid = np.full(n, -1, np.int64); st = np.full(n, np.nan); sid = np.full(n, -1, np.int64)
    p = 0; NB = len(Hend); bTop = np.nan; bBot = np.nan; bId = -1; sTop = np.nan; sBot = np.nan; sId = -1
    for k in range(n):
        while p < NB and Hend[p] <= e[k]:
            if p >= 2:
                if Hl[p] - Hh[p - 2] >= minsz * Hatr[p]: bTop = Hl[p]; bBot = Hh[p - 2]; bId = p
                if Hl[p - 2] - Hh[p] >= minsz * Hatr[p]: sBot = Hh[p]; sTop = Hl[p - 2]; sId = p
            p += 1
        if bId >= 0 and (c[k] < bBot or p - 1 - bId > maxage): bId = -1
        if sId >= 0 and (c[k] > sTop or p - 1 - sId > maxage): sId = -1
        if bId >= 0: bt[k] = bTop; bid[k] = bId
        if sId >= 0: st[k] = sBot; sid[k] = sId
    return st, sid, bt, bid

@njit(cache=True)
def gen_pivot(o, h, l, c, hiL, loL, small):
    n = len(c); sk = np.empty(n, np.int64); sd = np.empty(n, np.int64); se = np.empty(n); sx = np.empty(n); m = 0
    for k in range(1, n):
        b1 = abs(c[k - 1] - o[k - 1]); b2 = abs(c[k] - o[k]); r2 = h[k] - l[k]
        if b1 <= 0 or b2 > small * b1: continue
        doji = b2 <= 0.15 * r2 if r2 > 0 else True
        lo = min(l[k - 1], l[k]); hi = max(h[k - 1], h[k])
        if c[k - 1] < o[k - 1] and lo <= loL[k] and (c[k] >= o[k] or doji) and h[k] > c[k]:
            sk[m] = k; sd[m] = 1; se[m] = h[k]; sx[m] = lo; m += 1
        elif c[k - 1] > o[k - 1] and hi >= hiL[k] and (c[k] <= o[k] or doji) and l[k] < c[k]:
            sk[m] = k; sd[m] = -1; se[m] = l[k]; sx[m] = hi; m += 1
    return sk[:m], sd[:m], se[:m], sx[:m]

@njit(cache=True)
def gen_ema(c, l, h, f, s, look):
    """EMA nhanh cắt EMA chậm → vào ở giá đóng, SL dưới đáy/trên đỉnh `look` nến gần nhất"""
    n = len(c); sk = np.empty(n, np.int64); sd = np.empty(n, np.int64); sx = np.empty(n); m = 0
    for k in range(look + 1, n):
        up = f[k] > s[k] and f[k - 1] <= s[k - 1]; dn = f[k] < s[k] and f[k - 1] >= s[k - 1]
        if up or dn:
            ex = l[k]; ey = h[k]
            for q in range(k - look, k):
                if l[q] < ex: ex = l[q]
                if h[q] > ey: ey = h[q]
            sk[m] = k; sd[m] = 1 if up else -1; sx[m] = ex if up else ey; m += 1
    return sk[:m], sd[:m], sx[:m]

@njit(cache=True)
def simulate(i0, d, e, sl, tp, lim, ex, H, L, C, SP, DAY, maxhold, slip, swap):
    N = len(C); m = len(i0); R = np.full(m, np.nan); F = np.full(m, -1, np.int64); X = np.full(m, -1, np.int64); busy = -1
    for s in range(m):
        j = i0[s]
        if j <= busy or j >= N - 1: continue
        r = abs(e[s] - sl[s])
        if r <= 0: continue
        fill = -1
        if lim[s] == 1:
            while j < N and j <= ex[s]:
                if d[s] == 1:
                    if L[j] <= e[s]: fill = j; break
                    if H[j] >= tp[s]: break
                else:
                    if H[j] >= e[s]: fill = j; break
                    if L[j] <= tp[s]: break
                j += 1
            if fill < 0: continue
        elif lim[s] == 2:
            while j < N and j <= ex[s]:
                if d[s] == 1:
                    if H[j] >= e[s]: fill = j; break
                    if L[j] <= sl[s]: break
                else:
                    if L[j] <= e[s]: fill = j; break
                    if H[j] >= sl[s]: break
                j += 1
            if fill < 0: continue
        else: fill = j
        end = min(N - 1, fill + maxhold); px = C[end]; k = fill; xk = end
        while k <= end:
            if (L[k] <= sl[s]) if d[s] == 1 else (H[k] >= sl[s]): px = sl[s]; xk = k; break
            if (k > fill or lim[s] == 0) and ((H[k] >= tp[s]) if d[s] == 1 else (L[k] <= tp[s])): px = tp[s]; xk = k; break
            k += 1
        nights = DAY[xk] - DAY[fill]
        R[s] = (px - e[s]) * d[s] / r - (SP[fill] + slip + swap * nights) / r
        F[s] = fill; X[s] = xk; busy = xk
    return R, F, X

@njit(cache=True)
def refine(o, h, l, c, atr, i0, d, e, slO, tpO, lim, ex, win, minrr):
    """Vào lệnh bằng M1: (lệnh limit thì chờ chạm giá trước) → theo dõi nhịp hồi ngược hướng; khi nến M1 đóng qua giá mở chuỗi nến hồi (CISD M1)
    → vào ở giá đóng, SL = cực trị nhịp hồi ± 0,1 ATR M1 (tối thiểu 0,5 ATR M1), TP giữ nguyên. Hủy nếu chạm SL/TP gốc trước hoặc quá `win` phút."""
    N = len(c); m = len(i0); K = np.full(m, -1, np.int64); E = np.full(m, np.nan); S = np.full(m, np.nan)
    for s in range(m):
        j = i0[s]; ds = d[s]
        if lim[s] == 1:
            ok = False
            while j < N and j <= ex[s]:
                if (l[j] <= e[s]) if ds == 1 else (h[j] >= e[s]): ok = True; break
                if (h[j] >= tpO[s]) if ds == 1 else (l[j] <= tpO[s]): break
                j += 1
            if not ok: continue
        st = j; ext = l[j] if ds == 1 else h[j]; kx = j
        for q in range(st, min(N, st + win)):
            if ds == 1:
                if l[q] <= slO[s] or h[q] >= tpO[s]: break
                if l[q] < ext: ext = l[q]; kx = q
                if q > kx and c[q] > cisd_ref(o, c, kx, 1):
                    en = c[q]; dist = max(en - (ext - 0.1 * atr[q]), 0.5 * atr[q])
                    if tpO[s] - en >= minrr * dist: K[s] = q; E[s] = en; S[s] = en - dist
                    break
            else:
                if h[q] >= slO[s] or l[q] <= tpO[s]: break
                if h[q] > ext: ext = h[q]; kx = q
                if q > kx and c[q] < cisd_ref(o, c, kx, -1):
                    en = c[q]; dist = max((ext + 0.1 * atr[q]) - en, 0.5 * atr[q])
                    if en - tpO[s] >= minrr * dist: K[s] = q; E[s] = en; S[s] = en + dist
                    break
    return K, E, S

def fractal(X, k):
    h, l, e = X['h'], X['l'], X['end']; n = len(h); out = []
    for side, a in ((1, h), (-1, l)):
        P = []
        for j in range(k, n - k):
            L, R = a[j - k:j], a[j + 1:j + k + 1]
            if side == 1 and a[j] > L.max() and a[j] >= R.max(): P.append((a[j], e[j + k], e[j]))
            if side == -1 and a[j] < L.min() and a[j] <= R.min(): P.append((a[j], e[j + k], e[j]))
        out.append(np.array(P))
    return out
def map_level(A, P):
    j = np.searchsorted(P[:, 1], A['end'], side='right') - 1; ok = j >= 0; jj = np.clip(j, 0, None)
    return np.where(ok, P[jj, 0], np.nan), np.where(ok, j, -1).astype(np.int64)

# ---------------------------------------------------------------- bối cảnh
def trend_of(X, e, n_slope, ekey):
    i = np.clip(np.searchsorted(X['end'], e, side='right') - 1, 0, None)
    c, m, mp = X['c'][i], X[ekey][i], X[ekey][np.clip(i - n_slope, 0, None)]
    return np.where((c > m) & (m > mp), 1, np.where((c < m) & (m < mp), -1, 0))
CTX = {}
for tf in ('M1', 'M5', 'M15'):
    A = B[tf]; e = A['end']
    id1 = np.searchsorted(D1['end'], e, side='right') - 1; ok = id1 >= 0; i1 = np.clip(id1, 0, None)
    dc, e50, e50_5 = D1['c'][i1], D1['e50'][i1], D1['e50'][np.clip(i1 - 5, 0, None)]
    trd = np.where((dc > e50) & (e50 > e50_5), 1, np.where((dc < e50) & (e50 < e50_5), -1, 0)) * (id1 >= 60)
    CTX[tf] = dict(A=A, trd=trd, trh=trend_of(B['H1'], e, 3, 'e21'), trm=trend_of(B['M15'], e, 3, 'e21'),
                   pdh=np.where(ok, D1['h'][i1], np.nan), pdl=np.where(ok, D1['l'][i1], np.nan),
                   hr=((e + 7 * 3600) // 3600) % 24, e=e, atr=A['atr'], i0=np.searchsorted(mt, e, side='left').astype(np.int64))
PIV = {'m15': fractal(B['M15'], 3), 'h1': fractal(B['H1'], 3)}
print(f'bối cảnh {time.time()-T0:.0f}s', flush=True)

RAW = {}; CONF = ('close', 'cisd', 'mss', 'ifvg')
def add(key, tf, k, d, ext, opp, en=None, lim=0, exn=6):
    X = CTX[tf]; atr = X['atr']; c = X['A']['c']
    if en is None: en = c[k]
    sl = ext - d * 0.1 * atr[k]; dist = np.maximum(np.abs(en - sl), 0.5 * atr[k]); sl = en - d * dist
    RAW[key] = dict(tf=tf, k=k, d=d, e=en, sl=sl, opp=opp, lim=np.full(len(k), lim, np.int64), exn=exn)
def add2(key, tf, k, d, ext, opp):
    add(key, tf, k, d, ext, opp)
    A = CTX[tf]['A']; en = fvg_entry(A['h'], A['l'], A['c'], k, d, 12 if tf != 'M15' else 8); ok = np.isfinite(en) & ((en - ext) * d > 0)
    add(key[:3] + (key[3] + '/fvg',), tf, k[ok], d[ok], ext[ok], opp[ok], en=en[ok], lim=1, exn=12)
for tf in ('M1', 'M5', 'M15'):
    X = CTX[tf]; A = X['A']; o, h, l, c, e = A['o'], A['h'], A['l'], A['c'], X['e']; W = 8 if tf == 'M15' else 12
    for H in ('M15', 'H1', 'H4'):
        if SEC[H] <= 2 * SEC[tf]: continue
        if tf == 'M15' and H != 'H4': continue
        HB = B[H]; cur = np.searchsorted(HB['end'], e, side='left'); ok = (cur >= 1) & (cur < len(HB['end']))
        pq = np.clip(cur - 1, 0, None); hiL = np.where(ok, HB['h'][pq], np.nan); loL = np.where(ok, HB['l'][pq], np.nan); ID = np.where(ok, cur, -1).astype(np.int64)
        for cf in (1, 2, 3):
            if tf == 'M15' and cf != 1: continue
            k, d, ext = gen_trig(o, h, l, c, hiL, ID, loL, ID, cf, W, 6)
            add2(('crt', tf, H, CONF[cf]), tf, k, d, ext, np.where(d == 1, hiL[k], loL[k]))
    for H in ('M15', 'H1', 'H4'):
        if SEC[H] <= 2 * SEC[tf]: continue
        if tf == 'M15' and H != 'H4': continue
        HB = B[H]; st, sid, bt, bid = fvg_zones(HB['h'], HB['l'], HB['end'], HB['atr'], e, c, 12, 0.1)
        for cf in (1, 3):
            if tf == 'M15' and cf != 3: continue
            k, d, ext = gen_trig(o, h, l, c, st, sid, bt, bid, cf, 3 * W, 6)
            add2(('fvg', tf, H, CONF[cf]), tf, k, d, ext, np.where(d == 1, X['pdh'][k], X['pdl'][k]))
    if tf == 'M15': continue
    for lv in ('m15', 'h1'):
        if tf == 'M5' and lv == 'm15': continue
        P = PIV[lv]; hiL, hiID = map_level(A, P[0]); loL, loID = map_level(A, P[1])
        k, d, en, ext = gen_pivot(o, h, l, c, hiL, loL, 0.5)
        add(('pin', tf, lv, 'c3'), tf, k, d, ext, np.where(d == -1, loL[k], hiL[k]), en=en, lim=2, exn=1)
    k, d, ext = gen_ema(c, l, h, A['e9'], A['e21'], 10)
    add(('ema', tf, '9x21', 'cross'), tf, k, d, ext, np.full(len(k), np.nan))
print('tín hiệu thô:', len(RAW), 'bộ', f'{time.time()-T0:.0f}s', flush=True)

RRS = (1.0, 1.5, 2.0, 3.0, 'opp'); TRS = ('none', 'm15', 'h1', 'd1h1')
SESS = {'all': (0, 24), 'asia': (7, 14), 'ldn': (14, 19), 'ny': (19, 24), 'ldnny': (14, 24)}
HOLD = {'scalp': 120, 'day': 1440}
PRE = {}
for key, S in RAW.items():
    X = CTX[S['tf']]; k = S['k']
    exn = np.searchsorted(mt, X['e'][k] + S['exn'] * SEC[S['tf']], side='left').astype(np.int64) - 1
    PRE[key] = dict(valid=X['e'][k] >= START, i0=X['i0'][k], exn=exn, hr=X['hr'][k], td=X['trd'][k], th=X['trh'][k], tm=X['trm'][k], atr=X['atr'][k])
def mask(key, trn, ss):
    S = RAW[key]; Q = PRE[key]; d = S['d']; a, b = SESS[ss]; m = Q['valid'] & (Q['hr'] >= a) & (Q['hr'] < b)
    if trn == 'm15': m &= Q['tm'] == d
    elif trn == 'h1': m &= Q['th'] == d
    elif trn == 'd1h1': m &= (Q['td'] == d) & (Q['th'] == d)
    return m
def tp_of(S, rr):
    r_ = np.abs(S['e'] - S['sl']); d = S['d']
    if rr == 'opp':
        tpv = S['opp']; ok = np.isfinite(tpv) & ((tpv - S['e']) * d >= 1.0 * r_)
        return S['e'] + d * np.where(np.isfinite(tpv), np.minimum(np.abs(tpv - S['e']), 5 * r_), 0), ok
    return S['e'] + d * rr * r_, np.ones(len(d), bool)
def run_one(key, rr, trn, ss, hold, slip=SLIP, spadd=0.0, minn=30):
    S = RAW[key]; Q = PRE[key]; d = S['d']; m = mask(key, trn, ss); tp, ok = tp_of(S, rr); m &= ok
    idx = np.where(m)[0]
    if len(idx) < minn: return None
    R, F, Xx = simulate(Q['i0'][idx], d[idx].astype(np.int64), S['e'][idx], S['sl'][idx], tp[idx], S['lim'][idx], Q['exn'][idx], mh, ml, mc, msp + spadd, mday, HOLD[hold], slip, SWAP)
    ok = np.isfinite(R)
    if ok.sum() < minn: return None
    r_ = np.abs(S['e'] - S['sl'])
    return F[ok], Xx[ok], d[idx][ok], R[ok], S['e'][idx][ok], r_[idx][ok]
def stats_of(Rr, yy):
    n = len(Rr); w = Rr[Rr > 0]; lo = Rr[Rr < 0]; eq = np.cumsum(Rr); dd = float(np.max(np.maximum.accumulate(eq) - eq))
    st = ms = 0
    for x in Rr:
        st = st + 1 if x < 0 else 0; ms = max(ms, st)
    ys = {int(y): [int((yy == y).sum()), round(float(Rr[yy == y].sum()), 2)] for y in YEARS}
    return dict(n=n, wr=round(len(w) / n * 100, 1), exp=round(float(Rr.mean()), 3), tot=round(float(Rr.sum()), 1), pf=round(float(w.sum() / -lo.sum()), 2) if len(lo) else 99,
                dd=round(dd, 1), ms=ms, ys=ys, pos_years=sum(1 for y in YEARS if ys[y][0] and ys[y][1] > 0))
def yrs(F): return pd.to_datetime(mt[F], unit='s').year.values

rows = []
for key in RAW:
    if key[1] == 'M15': continue
    for rr, trn, ss, hold in itertools.product(RRS, TRS, SESS, HOLD):
        if rr == 'opp' and key[0] == 'ema': continue
        out = run_one(key, rr, trn, ss, hold)
        if out is None: continue
        F, Xx, dd_, R, E, Rk = out
        st = stats_of(R, yrs(F))
        st.update(dict(fam=key[0], tf=key[1], lv=key[2], conf=key[3], rr=rr, trend=trn, sess=ss, hold=hold, key=list(key), id=len(rows)))
        st['risk_usd'] = round(float(np.median(Rk)), 2); st['cost_r'] = round(float(np.median((msp[F] + SLIP) / Rk)), 3)
        st['per_month'] = round(st['n'] / 71, 1); st['hold_min'] = round(float(np.median((mt[Xx] - mt[F]) / 60)), 0)
        rows.append(st)
print(f'{len(rows)} tổ hợp, {sum(r["n"] for r in rows):,} lệnh, {time.time()-T0:.0f}s', flush=True)

score = lambda n_, s_: (s_ / n_) * np.sqrt(n_) if n_ >= 40 else -9
def agg(r, ys): return sum(r['ys'][y][0] for y in ys), sum(r['ys'][y][1] for y in ys)
def wf(rs):
    folds = []; on = 0; os_ = 0.0
    for Y in (2023, 2024, 2025, 2026):
        tr_y = list(range(2021, Y)); best = max(rs, key=lambda r: score(*agg(r, tr_y)))
        tn, ts = best['ys'][Y]; folds.append({'test': Y, 'pick': best['name'], 'test_n': tn, 'test_R': ts}); on += tn; os_ += ts
    return {'folds': folds, 'oos_n': on, 'oos_R': round(os_, 2), 'oos_exp': round(os_ / on, 3) if on else 0}
FN = {'pin': 'Sneaky Pivot tại swing', 'crt': 'CRT (quét nến trước)', 'fvg': 'FVG khung lớn + đổi cấu trúc', 'ema': 'EMA9×21 cắt nhau'}
CFN = {'cisd': 'CISD', 'mss': 'MSS', 'ifvg': 'IFVG', 'c3': '3 nến', 'cross': 'cắt'}
for r in rows:
    cf = r['conf'].split('/')
    r['name'] = f"{FN[r['fam']]} · {r['tf']} · {r['lv']} · {CFN[cf[0]]}{' → limit FVG' if len(cf) > 1 else ''} · TP {'mục tiêu' if r['rr'] == 'opp' else str(r['rr']) + 'R'} · {r['trend']} · {r['sess']} · {r['hold']}"
KEYS = ('lv', 'conf', 'rr', 'trend', 'sess', 'hold')
SUMK = ('name', 'n', 'wr', 'exp', 'tot', 'pf', 'dd', 'ms', 'pos_years', 'ys', 'risk_usd', 'cost_r', 'per_month', 'hold_min')
res = {'n_combos': len(rows), 'n_trades_total': int(sum(r['n'] for r in rows)), 'spread_avg': round(float(np.nanmean(msp)), 3), 'fam': {}}
for tf in ('M1', 'M5'):
    for fam in FN:
        rs = [r for r in rows if r['fam'] == fam and r['tf'] == tf]
        if not rs: continue
        W_ = wf(rs); pos = round(100 * np.mean([r['exp'] > 0 for r in rs]), 1)
        cand = [r for r in rs if r['n'] >= 100]
        stable = sorted([r for r in cand if r['pos_years'] >= 5 and r['exp'] > 0], key=lambda r: -score(r['n'], r['n'] * r['exp']))
        best = stable[0] if stable else (max(cand, key=lambda r: r['exp']) if cand else max(rs, key=lambda r: r['exp']))
        res['fam'][f'{fam}_{tf}'] = {'fam': fam, 'tf': tf, 'n_cfg': len(rs), 'pct_pos': pos, 'avg_exp': round(float(np.mean([r['exp'] for r in rs])), 3), 'wf': W_,
                                     'n_stable': len(stable), 'best': {k: best[k] for k in SUMK}, 'top': [{k: r[k] for k in SUMK} for r in stable[:5]],
                                     'avg_cost_r': round(float(np.median([r['cost_r'] for r in rs])), 3),
                                     'marg': {kk: {str(v): round(float(np.mean([r['exp'] for r in rs if r[kk] == v])), 3) for v in sorted(set(r[kk] for r in rs), key=str)} for kk in KEYS}}
        print(f"{fam:4s} {tf} cfg={len(rs):5d} dương={pos:5.1f}% TB={np.mean([r['exp'] for r in rs]):+.3f} phí={res['fam'][f'{fam}_{tf}']['avg_cost_r']:.2f}R WF {W_['oos_exp']:+.3f}R ({W_['oos_n']}) ổn định={len(stable)}", flush=True)
        for r in stable[:4]: print(f"      {r['name'][:100]:100s} n={r['n']} wr={r['wr']} exp={r['exp']:+.3f} dd={r['dd']} ms={r['ms']} yrs={r['pos_years']} SL={r['risk_usd']}$")
        if not stable: print(f"      tốt nhất: {best['name'][:100]} n={best['n']} exp={best['exp']:+.3f} yrs={best['pos_years']}")

# ---------------------------------------------------------------- Phần 2: setup B/C (tín hiệu M15) + vào lệnh bằng M1
SET = {'B': dict(key=('crt', 'M15', 'H4', 'cisd'), rr=3.0, trend='d1h1', sess='ny'),
       'C': dict(key=('fvg', 'M15', 'H4', 'ifvg/fvg'), rr=2.5, trend='h1', sess='all')}
A1 = B['M1']; res['refine'] = {}
def st_short(R_, F_, Rk=None):
    s = stats_of(R_, yrs(F_)); out = {k: s[k] for k in ('n', 'wr', 'exp', 'tot', 'pf', 'dd', 'ms', 'pos_years', 'ys')}
    if Rk is not None: out['risk_usd'] = round(float(np.median(Rk)), 2)
    return out
for nm, cf in SET.items():
    key = cf['key']; S = RAW[key]; Q = PRE[key]; d = S['d']; m = mask(key, cf['trend'], cf['sess']); tp, _ = tp_of(S, cf['rr']); idx = np.where(m)[0]
    base = run_one(key, cf['rr'], cf['trend'], cf['sess'], 'day', minn=10)
    if base is None or len(idx) < 20: continue
    out = {'base': st_short(base[3], base[0], base[5])}
    print(f"SETUP {nm} gốc (vào M15): n={out['base']['n']} wr={out['base']['wr']} exp={out['base']['exp']:+.3f} SL TB {out['base']['risk_usd']}$", flush=True)
    for win in (30, 60, 120):
        for minrr in (1.0, 2.0):
            K, E, SL = refine(mo, mh, ml, mc, A1['atr'], Q['i0'][idx], d[idx].astype(np.int64), S['e'][idx], S['sl'][idx], tp[idx], S['lim'][idx], Q['exn'][idx], win, minrr)
            ok = K >= 0
            if ok.sum() < 20: continue
            R, F, Xx = simulate((K[ok] + 1).astype(np.int64), d[idx][ok].astype(np.int64), E[ok], SL[ok], tp[idx][ok], np.zeros(ok.sum(), np.int64), np.zeros(ok.sum(), np.int64),
                                mh, ml, mc, msp, mday, 1440, SLIP, SWAP)
            g = np.isfinite(R)
            v = st_short(R[g], F[g], np.abs(E[ok] - SL[ok])[g]); v['win'] = win; v['minrr'] = minrr; v['taken_pct'] = round(100 * ok.sum() / len(idx), 0)
            R2, F2, _ = simulate((K[ok] + 1).astype(np.int64), d[idx][ok].astype(np.int64), E[ok], SL[ok], tp[idx][ok], np.zeros(ok.sum(), np.int64), np.zeros(ok.sum(), np.int64),
                                 mh, ml, mc, msp + 0.10, mday, 1440, 0.15, SWAP)
            v['cost2_exp'] = round(float(np.nanmean(R2)), 3)
            out.setdefault('m1', []).append(v)
            print(f"   M1 vào lệnh (chờ ≤{win}p, TP≥{minrr}R): n={v['n']} ({v['taken_pct']:.0f}% tín hiệu) wr={v['wr']} exp={v['exp']:+.3f} tot={v['tot']} yrs={v['pos_years']} SL TB {v['risk_usd']}$ phí×2 {v['cost2_exp']:+.3f}", flush=True)
    res['refine'][nm] = out

res['updated'] = time.strftime('%Y-%m-%d %H:%M'); res['secs'] = round(time.time() - T0)
J = lambda o: o.tolist() if hasattr(o, 'tolist') else str(o)
json.dump(res, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, default=J)
print(f'xong {res["secs"]}s')
if len(sys.argv) > 3: open(sys.argv[3], 'w', encoding='utf-8').write('window.M1 = ' + json.dumps(res, ensure_ascii=False, default=J) + ';\n')
