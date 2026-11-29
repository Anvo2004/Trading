"""Backtest các chiến lược DAY TRADE M5/M15 từ 5 video (11/2026) trên dữ liệu tick Exness XAUUSDm (spread thật + trượt giá + swap).
 Họ A — QUÉT THANH KHOẢN rồi đảo chiều (video Sneaky Pivot, Swing Failure Pattern, Day Trading 4 bước, CVD phân kỳ):
   mức thanh khoản = đỉnh/đáy NGÀY TRƯỚC (PDH/PDL) | đỉnh/đáy swing H1 | swing H4 ; giá vượt mức rồi:
   xác nhận = 'sfp' (nến đóng lại vào trong mức) | 'c3' (mô hình 3 nến: nến đóng phá đáy/đỉnh của nến tạo cực trị) | 'mss' (đóng phá đáy/đỉnh của nhịp đẩy vào mức)
   lọc CVD (tùy chọn) = delta ước lượng từ tick-volume phân kỳ với lúc tạo mức.
 Họ B — ICT cơ bản: phá đỉnh/đáy gần nhất (BOS) → đặt lệnh chờ tại Order Block (nến ngược màu cuối cùng trước cú phá).
 Vào lệnh: market khi nến xác nhận đóng | limit hồi 50% về cực trị. SL ngoài cực trị/OB + 0.1×ATR (tối thiểu 0.5×ATR khung vào).
 TP = 1 / 1.5 / 2 / 3 R hoặc mức thanh khoản đối diện. Giữ tối đa 24h (day) hoặc 72h (giữ theo M30/H1).
 Quản lý lệnh trên từng nến M5 thật; SL & TP cùng nến → tính SL. Chỉ 1 lệnh/lúc cho mỗi cấu hình.
Dùng: python liq.py <M5 csv> <json ra>
"""
import sys, os, json, itertools, time
import numpy as np, pandas as pd
from numba import njit
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eng import load, htf
sys.stdout.reconfigure(encoding='utf-8')
T0 = time.time(); SRC, OUT = sys.argv[1], sys.argv[2]
SWAP, SLIP = 0.5, 0.05
df = load(SRC, '2020-06-01'); df['b_m5'] = df['time']
B = {k: htf(df, 'b_' + k.lower()) for k in ('M5', 'M15', 'H1', 'H4', 'D1')}
mt = df['time'].values.astype(np.int64); mh, ml, mc = (df[k].values.astype(np.float64) for k in ('high', 'low', 'close'))
msp = df['spread'].fillna(df['spread'].median()).values.astype(np.float64)
D1 = B['D1']; mday = (np.searchsorted(D1['first'], mt, side='right') - 1).astype(np.int64)
# "ngày" kiểu Sneaky Pivot: từ 8:30 New York (20:30 VN mùa đông / 19:30 mùa hè) đến 8:30 hôm sau
_ny = df['dt'].dt.tz_convert('America/New_York') - pd.Timedelta(minutes=510)
sid = pd.factorize(_ny.dt.strftime('%Y-%m-%d').values)[0]
_g = pd.DataFrame({'s': sid, 'h': mh, 'l': ml, 't': mt})
SNY = dict(h=_g.groupby('s').h.max().values, l=_g.groupby('s').l.min().values, end=_g.groupby('s').t.max().values + 300,
           th=_g.loc[_g.groupby('s').h.idxmax(), 't'].values + 300, tl=_g.loc[_g.groupby('s').l.idxmin(), 't'].values + 300)
del df, _ny, _g
SEC = {'M5': 300, 'M15': 900, 'H1': 3600}
START = pd.Timestamp('2021-01-01', tz='UTC').timestamp()

# ---------------------------------------------------------------- công cụ
def fractal(X, k):
    """đỉnh/đáy fractal k nến mỗi bên → (giá, thời điểm xác nhận = lúc nến j+k đóng, thời điểm nến đỉnh đóng)"""
    h, l, e = X['h'], X['l'], X['end']; n = len(h); out = []
    for side, a, cmp in ((1, h, np.greater), (-1, l, np.less)):
        P = []
        for j in range(k, n - k):
            L, R = a[j - k:j], a[j + 1:j + k + 1]
            if side == 1 and a[j] > L.max() and a[j] >= R.max(): P.append((a[j], e[j + k], e[j]))
            if side == -1 and a[j] < L.min() and a[j] <= R.min(): P.append((a[j], e[j + k], e[j]))
        out.append(np.array(P))
    return out
def map_level(A, P):
    """mức đang hoạt động (pivot xác nhận gần nhất) tại mỗi nến khung vào lệnh: giá, mã mức, chỉ số nến lúc tạo mức"""
    j = np.searchsorted(P[:, 1], A['end'], side='right') - 1; ok = j >= 0; jj = np.clip(j, 0, None)
    lv = np.where(ok, P[jj, 0], np.nan); kk = np.searchsorted(A['end'], P[jj, 2], side='left')
    return lv, np.where(ok, j, -1).astype(np.int64), kk.astype(np.int64)

@njit(cache=True)
def gen_sweep(h, l, c, hiL, hiID, hiK, loL, loID, loK, cvd, conf, use_cvd, W, mlook):
    n = len(c); sk = np.empty(n, np.int64); sd = np.empty(n, np.int64); sx = np.empty(n); m = 0
    curH = -2; armH = False; stH = 0; ksH = 0; exH = 0.0; lxH = 0.0; refH = 0.0; kxH = 0
    curL = -2; armL = False; stL = 0; ksL = 0; exL = 0.0; hxL = 0.0; refL = 0.0; kxL = 0
    for k in range(mlook + 1, n):
        # ---- phía BÁN: quét đỉnh
        if hiID[k] != curH:
            curH = hiID[k]; armH = hiID[k] >= 0; stH = 0
        if stH == 1:
            if k - ksH > W: stH = 0
            else:
                if h[k] > exH: exH = h[k]; lxH = l[k]; kxH = k
                ok = False
                if conf == 0: ok = c[k] < hiL[k]
                elif conf == 1: ok = c[k] < lxH and k > kxH
                else: ok = c[k] < refH
                if ok:
                    if (not use_cvd) or cvd[kxH] < cvd[hiK[k]]:
                        sk[m] = k; sd[m] = -1; sx[m] = exH; m += 1
                    stH = 0
        elif armH and h[k] > hiL[k]:
            armH = False; stH = 1; ksH = k; exH = h[k]; lxH = l[k]; kxH = k
            refH = l[k - mlook:k].min()
            ok = (conf == 0 and c[k] < hiL[k]) or (conf == 2 and c[k] < refH)
            if ok:
                if (not use_cvd) or cvd[k] < cvd[hiK[k]]:
                    sk[m] = k; sd[m] = -1; sx[m] = exH; m += 1
                stH = 0
        # ---- phía MUA: quét đáy
        if loID[k] != curL:
            curL = loID[k]; armL = loID[k] >= 0; stL = 0
        if stL == 1:
            if k - ksL > W: stL = 0
            else:
                if l[k] < exL: exL = l[k]; hxL = h[k]; kxL = k
                ok = False
                if conf == 0: ok = c[k] > loL[k]
                elif conf == 1: ok = c[k] > hxL and k > kxL
                else: ok = c[k] > refL
                if ok:
                    if (not use_cvd) or cvd[kxL] > cvd[loK[k]]:
                        sk[m] = k; sd[m] = 1; sx[m] = exL; m += 1
                    stL = 0
        elif armL and l[k] < loL[k]:
            armL = False; stL = 1; ksL = k; exL = l[k]; hxL = h[k]; kxL = k
            refL = h[k - mlook:k].max()
            ok = (conf == 0 and c[k] > loL[k]) or (conf == 2 and c[k] > refL)
            if ok:
                if (not use_cvd) or cvd[k] > cvd[loK[k]]:
                    sk[m] = k; sd[m] = 1; sx[m] = exL; m += 1
                stL = 0
    return sk[:m], sd[:m], sx[:m]

@njit(cache=True)
def gen_pivot(o, h, l, c, hiL, loL, small):
    """Sneaky Pivot (M15): nến 1 lao vào biên (chạm mức), nến 2 thân nhỏ (≤ small × thân nến 1) cùng phía đảo chiều hoặc lưỡng lự,
    nến 3 phá đỉnh (mua) / đáy (bán) nến 2 trong lúc hình thành → lệnh stop tại đỉnh/đáy nến 2, chỉ có hiệu lực trong nến 3.
    Trả về chỉ số nến 2, hướng, giá stop, cực trị của mô hình."""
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
def gen_ob(o, h, l, c, kf, back):
    """BOS (đóng cửa vượt swing fractal kf gần nhất chưa bị phá) → OB = nến ngược màu cuối cùng trong 'back' nến trước đó"""
    n = len(c); sk = np.empty(n, np.int64); sd = np.empty(n, np.int64); top = np.empty(n); bot = np.empty(n); m = 0
    SH = np.nan; shb = True; SL = np.nan; slb = True
    for k in range(2 * kf + 1, n):
        j = k - kf
        hi = True; lo = True
        for q in range(j - kf, j):
            if h[q] >= h[j]: hi = False
            if l[q] <= l[j]: lo = False
        for q in range(j + 1, k + 1):
            if h[q] > h[j]: hi = False
            if l[q] < l[j]: lo = False
        if hi: SH = h[j]; shb = False
        if lo: SL = l[j]; slb = False
        if (not shb) and c[k] > SH:
            shb = True
            for q in range(k - 1, max(k - back, 0) - 1, -1):
                if c[q] < o[q]:
                    sk[m] = k; sd[m] = 1; top[m] = h[q]; bot[m] = l[q]; m += 1; break
        if (not slb) and c[k] < SL:
            slb = True
            for q in range(k - 1, max(k - back, 0) - 1, -1):
                if c[q] > o[q]:
                    sk[m] = k; sd[m] = -1; top[m] = h[q]; bot[m] = l[q]; m += 1; break
    return sk[:m], sd[:m], top[:m], bot[:m]

@njit(cache=True)
def simulate(i0, d, e, sl, tp, lim, ex, H, L, C, SP, DAY, maxhold, slip, swap):
    N = len(C); m = len(i0); R = np.full(m, np.nan); F = np.full(m, -1, np.int64); X = np.full(m, -1, np.int64); busy = -1
    for s in range(m):
        j = i0[s]
        if j <= busy or j >= N - 1: continue
        r = abs(e[s] - sl[s])
        if r <= 0: continue
        fill = -1
        if lim[s] == 1:          # limit: chờ giá hồi về; hủy nếu chạm TP trước
            while j < N and j <= ex[s]:
                if d[s] == 1:
                    if L[j] <= e[s]: fill = j; break
                    if H[j] >= tp[s]: break
                else:
                    if H[j] >= e[s]: fill = j; break
                    if L[j] <= tp[s]: break
                j += 1
            if fill < 0: continue
        elif lim[s] == 2:        # stop: chờ giá phá qua; hủy nếu chạm SL trước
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

# ---------------------------------------------------------------- dữ liệu từng khung vào lệnh
SESS = {'all': (0, 24), 'asia': (7, 14), 'ldn': (14, 19), 'ny': (19, 24), 'ldnny': (14, 24)}   # giờ VN của nến tín hiệu
PIV = {'h1': fractal(B['H1'], 3), 'h4': fractal(B['H4'], 2)}
CTX = {}
for tf in ('M5', 'M15', 'H1'):
    A = B[tf]; e = A['end']
    id1 = np.searchsorted(D1['end'], e, side='right') - 1; ok = id1 >= 0; i1 = np.clip(id1, 0, None)
    # PDH/PDL: nến D1 đã đóng gần nhất; chỉ số nến tạo đỉnh/đáy hôm trước (cho CVD)
    pdh, pdl = np.where(ok, D1['h'][i1], np.nan), np.where(ok, D1['l'][i1], np.nan)
    dh_t = np.array([mt[D1['i0'][q] + np.argmax(mh[D1['i0'][q]:D1['i1'][q] + 1])] + 300 for q in range(len(D1['h']))])
    dl_t = np.array([mt[D1['i0'][q] + np.argmin(ml[D1['i0'][q]:D1['i1'][q] + 1])] + 300 for q in range(len(D1['h']))])
    LV = {'pd': (pdh, np.where(ok, id1, -1).astype(np.int64), np.searchsorted(e, dh_t[i1], side='left').astype(np.int64),
                 pdl, np.where(ok, id1, -1).astype(np.int64), np.searchsorted(e, dl_t[i1], side='left').astype(np.int64))}
    js = np.searchsorted(SNY['end'], e, side='right') - 1; okj = js >= 0; jj = np.clip(js, 0, None); idj = np.where(okj, js, -1).astype(np.int64)
    LV['pdny'] = (np.where(okj, SNY['h'][jj], np.nan), idj, np.searchsorted(e, SNY['th'][jj], side='left').astype(np.int64),
                  np.where(okj, SNY['l'][jj], np.nan), idj, np.searchsorted(e, SNY['tl'][jj], side='left').astype(np.int64))
    for nm, (PH, PL) in PIV.items(): LV[nm] = (*map_level(A, PH), *map_level(A, PL))
    # xu hướng D1 (EMA50 dốc 5 ngày) và H1 (giá vs EMA21 H1 dốc 3 nến), lấy nến đã đóng
    dc, e50, e50_5 = D1['c'][i1], D1['e50'][i1], D1['e50'][np.clip(i1 - 5, 0, None)]
    trd = np.where((dc > e50) & (e50 > e50_5), 1, np.where((dc < e50) & (e50 < e50_5), -1, 0)) * (id1 >= 60)
    H1 = B['H1']; ih = np.clip(np.searchsorted(H1['end'], e, side='right') - 1, 0, None)
    hc, h21, h21_3 = H1['c'][ih], H1['e21'][ih], H1['e21'][np.clip(ih - 3, 0, None)]
    trh = np.where((hc > h21) & (h21 > h21_3), 1, np.where((hc < h21) & (h21 < h21_3), -1, 0))
    rng = A['h'] - A['l']; delta = A['v'] * (A['c'] - A['o']) / np.where(rng > 0, rng, 1e9)
    CTX[tf] = dict(A=A, LV=LV, trd=trd, trh=trh, cvd=np.cumsum(delta), hr=((e + 7 * 3600) // 3600) % 24,
                   i0=np.searchsorted(mt, e, side='left').astype(np.int64), yr=pd.to_datetime(e, unit='s').year.values, atr=A['atr'], e=e)
print(f'nạp dữ liệu {time.time()-T0:.0f}s', flush=True)

# ---------------------------------------------------------------- tạo tín hiệu thô
RAW = {}   # key → dict mảng (k, d, entry, sl, opp, lim, exp)
for tf in ('M5', 'M15', 'H1'):
    X = CTX[tf]; A = X['A']; atr = X['atr']; c = A['c']; W = 12 if tf == 'M5' else 8
    for lv, conf, cv, ent in itertools.product(('pd', 'pdny', 'h1', 'h4') if tf != 'H1' else (), (0, 2), (0, 1), ('mkt', 'lim50')):
        hiL, hiID, hiK, loL, loID, loK = X['LV'][lv]
        k, d, ext = gen_sweep(A['h'], A['l'], c, hiL, hiID, hiK, loL, loID, loK, X['cvd'], conf, bool(cv), W, 6)
        px = c[k]; en = px if ent == 'mkt' else px + 0.5 * (ext - px)
        sl = ext - d * 0.1 * atr[k]; dist = np.maximum(np.abs(en - sl), 0.5 * atr[k]); sl = en - d * dist
        opp = np.where(d == -1, loL[k], hiL[k])
        RAW[('sweep', tf, lv, ['sfp', 'c3', 'mss'][conf], cv, ent)] = dict(k=k, d=d, e=en, sl=sl, opp=opp, lim=np.full(len(k), 0 if ent == 'mkt' else 1, np.int64), exn=6)
    for lv, small in itertools.product(('pd', 'pdny', 'h1', 'h4') if tf != 'H1' else (), (0.5, 0.8)):
        hiL, hiID, hiK, loL, loID, loK = X['LV'][lv]
        k, d, en, ext = gen_pivot(A['o'], A['h'], A['l'], c, hiL, loL, small)
        sl = ext - d * 0.1 * atr[k]; dist = np.maximum(np.abs(en - sl), 0.5 * atr[k]); sl = en - d * dist
        opp = np.where(d == -1, loL[k], hiL[k])
        RAW[('pivot', tf, lv, 'c3', 0, f's{small}')] = dict(k=k, d=d, e=en, sl=sl, opp=opp, lim=np.full(len(k), 2, np.int64), exn=1)
    for kf, ent in itertools.product((2, 3), ('top', 'mid')):
        k, d, top, bot = gen_ob(A['o'], A['h'], A['l'], c, kf, 12)
        en = np.where(d == 1, top, bot) if ent == 'top' else (top + bot) / 2
        sl = np.where(d == 1, bot, top) - d * 0.1 * atr[k]; dist = np.maximum(np.abs(en - sl), 0.5 * atr[k]); sl = en - d * dist
        good = (en - c[k]) * d < 0          # giá lệnh chờ phải nằm phía hồi về
        sel = lambda a: a[good]
        RAW[('ob', tf, f'k{kf}', ent, 0, 'lim')] = dict(k=sel(k), d=sel(d), e=sel(en), sl=sel(sl), opp=np.full(good.sum(), np.nan), lim=np.ones(good.sum(), np.int64), exn=24)
print('tín hiệu thô:', {'/'.join(map(str, kk)): len(v['k']) for kk, v in list(RAW.items())[:6]}, f'{time.time()-T0:.0f}s', flush=True)

# ---------------------------------------------------------------- chạy tất cả tổ hợp
RRS = (1.0, 1.5, 2.0, 3.0, 'opp'); TRS = ('none', 'd1', 'h1', 'd1h1', 'fade', 'range'); HOLD = {'day': 288, 'swing': 864}
YEARS = list(range(2021, 2027)); rows = []; TRADES = {}
def stats_of(Rr, yy):
    n = len(Rr)
    if n == 0: return None
    w = Rr[Rr > 0]; lo = Rr[Rr < 0]; eq = np.cumsum(Rr); dd = float(np.max(np.maximum.accumulate(eq) - eq))
    st = ms = 0
    for x in Rr:
        st = st + 1 if x < 0 else 0; ms = max(ms, st)
    ys = {int(y): [int((yy == y).sum()), round(float(Rr[yy == y].sum()), 2)] for y in YEARS}
    return dict(n=n, wr=round(len(w) / n * 100, 1), exp=round(float(Rr.mean()), 3), tot=round(float(Rr.sum()), 1), pf=round(float(w.sum() / -lo.sum()), 2) if len(lo) else 99,
                dd=round(dd, 1), ms=ms, ys=ys, avgw=round(float(w.mean()), 2) if len(w) else 0, pos_years=sum(1 for y in YEARS if ys[y][0] and ys[y][1] > 0))
PRE = {}
for key, S in RAW.items():
    fam, tf = key[0], key[1]; X = CTX[tf]; k = S['k']
    exn = np.searchsorted(mt, X['e'][k] + S['exn'] * SEC[tf], side='left').astype(np.int64) - 1   # lệnh chờ hết hạn sau exn nến khung vào
    PRE[key] = dict(valid=X['e'][k] >= START, i0=X['i0'][k], exn=exn, hr=X['hr'][k], td=X['trd'][k], th=X['trh'][k])
def run_one(key, rr, trn, ss, hold, slip=SLIP, spadd=0.0):
    S = RAW[key]; Q = PRE[key]; d = S['d']; td, th = Q['td'], Q['th']
    a, b = SESS[ss]; m = Q['valid'] & (Q['hr'] >= a) & (Q['hr'] < b)
    if trn == 'd1': m &= td == d
    elif trn == 'h1': m &= th == d
    elif trn == 'd1h1': m &= (td == d) & (th == d)
    elif trn == 'fade': m &= td == -d          # đảo chiều NGƯỢC xu hướng D1 (đỉnh cũ trong xu hướng tăng)
    elif trn == 'range': m &= td == 0          # chỉ khi D1 đi ngang (video Sneaky Pivot: hiệu quả nhất lúc sideway)
    r_ = np.abs(S['e'] - S['sl'])
    if rr == 'opp':
        tpv = S['opp']; m &= np.isfinite(tpv) & ((tpv - S['e']) * d >= 1.0 * r_); tpv = np.where(np.isfinite(tpv), np.minimum(np.abs(tpv - S['e']), 5 * r_), 0)
        tp = S['e'] + d * tpv
    else: tp = S['e'] + d * rr * r_
    idx = np.where(m)[0]
    if len(idx) < 30: return None
    R, F, Xx = simulate(Q['i0'][idx], d[idx].astype(np.int64), S['e'][idx], S['sl'][idx], tp[idx], S['lim'][idx], Q['exn'][idx], mh, ml, mc, msp + spadd, mday, HOLD[hold], slip, SWAP)
    ok = np.isfinite(R)
    if ok.sum() < 30: return None
    return F[ok], Xx[ok], d[idx][ok], R[ok], S['e'][idx][ok], r_[idx][ok]
for key in RAW:
    fam, tf = key[0], key[1]
    for rr, trn, ss, hold in itertools.product(RRS, TRS, SESS, HOLD):
        if fam == 'ob' and rr == 'opp': continue
        if fam == 'ob' and trn in ('fade', 'range'): continue
        out = run_one(key, rr, trn, ss, hold)
        if out is None: continue
        F, Xx, dd_, R, E, Rk = out
        yy = pd.to_datetime(mt[F], unit='s').year.values; st = stats_of(R, yy)
        st.update(dict(fam=fam, tf=tf, lv=key[2], conf=key[3], cvd=key[4], ent=key[5], rr=rr, trend=trn, sess=ss, hold=hold)); st['id'] = len(rows); st['key'] = list(key)
        st['long'] = round(float(R[dd_ == 1].mean()), 3) if (dd_ == 1).any() else 0
        st['short'] = round(float(R[dd_ == -1].mean()), 3) if (dd_ == -1).any() else 0
        st['risk_usd'] = round(float(np.median(Rk)), 2)
        rows.append(st); TRADES[st['id']] = out
print(f'{len(rows)} tổ hợp, {sum(r["n"] for r in rows):,} lệnh, {time.time()-T0:.0f}s', flush=True)

# ---------------------------------------------------------------- walk-forward + chọn
score = lambda n_, s_: (s_ / n_) * np.sqrt(n_) if n_ >= 40 else -9
def agg(r, ys): n_ = sum(r['ys'][y][0] for y in ys); s_ = sum(r['ys'][y][1] for y in ys); return n_, s_
def wf(rs, test_years=(2023, 2024, 2025, 2026)):
    folds = []; on = 0; os_ = 0.0
    for Y in test_years:
        tr_y = [y for y in range(2021, Y)]
        if not rs: break
        best = max(rs, key=lambda r: score(*agg(r, tr_y)))
        nn, ss = agg(best, tr_y); tn, ts = best['ys'][Y]
        folds.append({'test': Y, 'pick': cname(best), 'train_n': nn, 'train_exp': round(ss / max(nn, 1), 3), 'test_n': tn, 'test_R': ts, 'test_exp': round(ts / tn, 3) if tn else 0})
        on += tn; os_ += ts
    return {'folds': folds, 'oos_n': on, 'oos_R': round(os_, 2), 'oos_exp': round(os_ / on, 3) if on else 0}
LVN = {'pd': 'Đỉnh/đáy ngày trước', 'pdny': 'Đỉnh/đáy ngày trước (mốc 20h30)', 'h1': 'Swing H1', 'h4': 'Swing H4', 'k2': 'BOS fractal 2', 'k3': 'BOS fractal 3'}
CFN = {'sfp': 'SFP', 'c3': 'Sneaky Pivot 3 nến', 'mss': 'MSS', 'top': 'OB mép', 'mid': 'OB 50%'}
def cname(r):
    en = {'lim50': 'limit 50%', 'mkt': 'market', 'lim': 'lệnh chờ', 's0.5': 'stop, nến 2 ≤ ½ nến 1', 's0.8': 'stop, nến 2 ≤ 0.8 nến 1'}[r['ent']]
    s = f"{r['tf']} · {LVN[r['lv']]} · {CFN[r['conf']]}{' + CVD' if r['cvd'] else ''} · {en} · TP {r['rr'] if r['rr'] == 'opp' else str(r['rr']) + 'R'} · {r['trend']} · {r['sess']} · {r['hold']}"
    return s.replace('TP opp', 'TP thanh khoản đối diện')
for r in rows: r['name'] = cname(r)
FAM = {
    'pivot': lambda r: r['fam'] == 'pivot',
    'pivot_pd': lambda r: r['fam'] == 'pivot' and r['lv'] in ('pd', 'pdny'),
    'pdsweep': lambda r: r['fam'] == 'sweep' and r['lv'] in ('pd', 'pdny'),
    'sfp': lambda r: r['fam'] == 'sweep' and r['conf'] == 'sfp',
    'mss': lambda r: r['fam'] == 'sweep' and r['conf'] == 'mss',
    'cvd': lambda r: r['fam'] == 'sweep' and r['cvd'] == 1,
    'ob': lambda r: r['fam'] == 'ob',
    'all': lambda r: True,
}
res = {'n_combos': len(rows), 'n_trades_total': int(sum(r['n'] for r in rows)), 'fam': {}, 'secs': 0}
for fk, f in FAM.items():
    for tf in ('M5', 'M15', 'H1', 'both'):
        rs = [r for r in rows if f(r) and (tf == 'both' or r['tf'] == tf)]
        if not rs: continue
        W_ = wf(rs); pos = round(100 * np.mean([r['exp'] > 0 for r in rs]), 1)
        res['fam'][f'{fk}_{tf}'] = {'n_cfg': len(rs), 'pct_pos': pos, 'avg_exp': round(float(np.mean([r['exp'] for r in rs])), 3), 'wf': W_}
        print(f"{fk:6s} {tf:4s} cfg={len(rs):5d} dương={pos:5.1f}% TB={np.mean([r['exp'] for r in rs]):+.3f} WF OOS {W_['oos_exp']:+.3f}R ({W_['oos_n']} lệnh)", flush=True)
# ảnh hưởng tham số
KEYS = ('tf', 'lv', 'conf', 'cvd', 'ent', 'rr', 'trend', 'sess', 'hold')
res['marg'] = {kk: {str(v): round(float(np.mean([r['exp'] for r in rows if r[kk] == v])), 3) for v in sorted(set(r[kk] for r in rows), key=str)} for kk in KEYS}
# ứng viên ổn định
cand = [r for r in rows if r['n'] >= 100]
stable = sorted([r for r in cand if r['pos_years'] >= 5 and r['exp'] > 0], key=lambda r: -score(r['n'], r['n'] * r['exp']))
res['stable_top'] = [{k: v for k, v in r.items()} for r in stable[:25]]
res['top_exp'] = sorted(cand, key=lambda r: -r['exp'])[:15]
res['top_wr'] = sorted([r for r in cand if r['exp'] > 0], key=lambda r: -r['wr'])[:15]
# bảng winrate theo R:R cho cấu hình tốt nhất (đổi riêng TP)
def rr_table(r0):
    out = []
    for r in rows:
        if all(r[k] == r0[k] for k in KEYS if k != 'rr'): out.append({k: r[k] for k in ('rr', 'n', 'wr', 'exp', 'tot', 'pf', 'dd', 'ms', 'avgw', 'pos_years')})
    return sorted(out, key=lambda x: (x['rr'] == 'opp', x['rr'] if x['rr'] != 'opp' else 0))
def neigh(r0):
    out = [o['exp'] for o in rows if sum(1 for k in KEYS if o[k] != r0[k]) == 1 and o['n'] >= 30]
    return round(float(np.mean([x > 0 for x in out])) * 100, 0) if out else 0
for r in res['stable_top'][:10]: r['rr_table'] = rr_table(r); r['neighbors_pos_pct'] = neigh(r)
# ---------------------------------------------------------------- phương pháp GHIM (luật đang dùng trên web) — luôn xuất số liệu của đúng luật này
PIN = dict(fam='pivot', tf='M5', lv='h1', conf='c3', cvd=0, ent='s0.5', rr='opp', trend='h1', sess='ny', hold='day')
def cost2(r):
    out = run_one(tuple(r['key']), r['rr'], r['trend'], r['sess'], r['hold'], slip=0.15, spadd=0.10)
    return {'n': int(len(out[3])), 'exp': round(float(out[3].mean()), 3), 'wr': round(float((out[3] > 0).mean() * 100), 1)} if out else None
for r in res['stable_top'][:10]: r['cost2'] = cost2(r)
pin = next((r for r in rows if all(r[k] == v for k, v in PIN.items())), None)
if pin:
    P = dict(pin); P['rr_table'] = rr_table(pin); P['neighbors_pos_pct'] = neigh(pin); P['cost2'] = cost2(pin)
    P['rank'] = 1 + sum(1 for r in stable if score(r['n'], r['n'] * r['exp']) > score(pin['n'], pin['n'] * pin['exp']))
    P['is_top'] = bool(stable) and stable[0]['id'] == pin['id'] or (bool(stable) and all(stable[0][k] == pin[k] for k in KEYS if k != 'hold'))
    P['variants'] = [{k: o[k] for k in ('n', 'wr', 'exp', 'tot', 'pos_years', 'dd', 'ms') } | {'chg': kk, 'val': str(o[kk])} for kk in ('tf', 'lv', 'ent', 'trend', 'sess', 'hold') for o in rows
                     if o['fam'] == 'pivot' and o[kk] != pin[kk] and all(o[q] == pin[q] for q in KEYS if q != kk)]
    F_, X_, d_, R_, E_, S_ = TRADES[pin['id']]
    P['trades'] = [[int(mt[f]), int(mt[x]) + 300, int(dd_), round(float(rr_), 3), round(float(e_), 2), round(float(s_), 2)] for f, x, dd_, rr_, e_, s_ in zip(F_, X_, d_, R_, E_, S_)]
    P['hold_med_h'] = round(float(np.median((mt[X_] - mt[F_]) / 3600)), 1)
    # cùng luật nhưng mọi giờ trong ngày → thống kê theo giờ VN (chứng minh vì sao chỉ trade phiên NY)
    allh = run_one(tuple(pin['key']), pin['rr'], pin['trend'], 'all', pin['hold'])
    if allh:
        hv = ((mt[allh[0]] + 7 * 3600) // 3600) % 24
        P['by_hour_all'] = {int(h): [int((hv == h).sum()), round(float(allh[3][hv == h].sum()), 2), round(float((allh[3][hv == h] > 0).mean() * 100), 0)] for h in range(24) if (hv == h).any()}
    res['pin'] = P
    print('PIN', P['name'], P['n'], P['wr'], P['exp'], P['cost2'], 'rank', P['rank'], 'top?', P['is_top'])
res['best_wr_profitable'] = [{k: r[k] for k in ('name', 'n', 'wr', 'exp', 'pos_years')} for r in res['top_wr'][:5]]
res['updated'] = time.strftime('%Y-%m-%d %H:%M')
res['secs'] = round(time.time() - T0)
json.dump(res, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, default=lambda o: o.tolist() if hasattr(o, 'tolist') else (int(o) if isinstance(o, np.integer) else float(o) if isinstance(o, np.floating) else str(o)))
print('ỔN ĐỊNH (≥100 lệnh, ≥5/6 năm dương):')
for r in res['stable_top'][:15]: print(f"  {r['name'][:110]:110s} n={r['n']} wr={r['wr']} exp={r['exp']:+.3f} pf={r['pf']} dd={r['dd']} ms={r['ms']} yrs={r['pos_years']}", flush=True)
print('MARG', json.dumps(res['marg'], ensure_ascii=False))
print(f'xong {res["secs"]}s')
if len(sys.argv) > 3:      # xuất bản rút gọn cho web: data/liq.js
    keep = ('name', 'n', 'wr', 'exp', 'tot', 'pf', 'dd', 'ms', 'pos_years', 'ys', 'long', 'short', 'risk_usd', 'cost2', 'neighbors_pos_pct')
    W = {k: res[k] for k in ('n_combos', 'n_trades_total', 'fam', 'marg', 'pin', 'best_wr_profitable', 'updated') if k in res}
    W['stable_top'] = [{k: r.get(k) for k in keep} for r in res['stable_top'][:8]]
    open(sys.argv[3], 'w', encoding='utf-8').write('window.LIQ = ' + json.dumps(W, ensure_ascii=False, default=lambda o: o.tolist() if hasattr(o, 'tolist') else str(o)) + ';\n')
