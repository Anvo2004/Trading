"""Backtest các mô hình từ 10 video "Trade For Beginer" (@dailymarketgold, 11/2026) trên tick Exness XAUUSDm (spread thật + trượt giá + swap).
 crt     — Candle Range Theory: nến khung lớn (H1/H4/D1) trước làm "range"; nến hiện tại quét đỉnh/đáy range rồi khung nhỏ (M5/M15) xác nhận quay lại
           → vào lệnh, mục tiêu = cạnh đối diện của range.
 bias    — Daily Bias Guide: nến D1/H4 vừa đóng quét đỉnh/đáy nến trước rồi đóng lại vào trong → đảo chiều; đóng vượt hẳn → tiếp diễn; nằm trong → bỏ.
           Vào lệnh ở đầu nến kế tiếp, SL ngoài cực trị nến vừa đóng.
 asia    — Liquidity Delivery Model: phiên Á (7h–14h VN) tạo đỉnh/đáy; phiên Âu/Mỹ quét đỉnh/đáy đó rồi khung nhỏ xác nhận → TP cạnh đối diện phiên Á.
 fvg4    — Top-down: hồi về FVG H4 còn hiệu lực (POI) rồi khung nhỏ đổi cấu trúc → TP đỉnh/đáy ngày trước (thanh khoản D1).
 bb      — R.Z.Y / Bollinger: xu hướng nhỏ + giá chạm dải Bollinger ngược hướng rồi nến đảo chiều → TP dải giữa/dải đối diện/R.
 pin+    — luật đang ghim trên web (Sneaky Pivot M5 tại swing H1) + thêm bộ lọc Daily Bias / CISD để xem có cải thiện không.
 Xác nhận khung nhỏ: close (đóng lại vào trong mức), cisd (đóng qua giá mở của chuỗi nến đẩy vào cực trị), mss (đóng qua đỉnh/đáy 6 nến trước khi quét),
 ifvg (đóng xuyên FVG ngược chiều hình thành trong nhịp quét).
Dùng: python beg.py <M5 csv> <json ra> [data/beg.js]
"""
import sys, os, json, itertools, time, types
try: import pandas as pd
except ImportError:      # Windows Smart App Control đôi khi chặn pandas/_libs/testing.pyd (không dùng tới) → thay bằng module rỗng
    for _m in [m for m in sys.modules if m.startswith('pandas')]: del sys.modules[_m]
    sys.modules['pandas._libs.testing'] = types.ModuleType('pandas._libs.testing'); import pandas as pd
import numpy as np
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
del df
SEC = {'M5': 300, 'M15': 900, 'H1': 3600, 'H4': 14400, 'D1': 86400}
START = pd.Timestamp('2021-01-01', tz='UTC').timestamp()
YEARS = list(range(2021, 2027))

# ---------------------------------------------------------------- bộ tạo tín hiệu
@njit(cache=True)
def cisd_ref(o, c, kx, side):
    """giá mở của nến đầu tiên trong chuỗi nến cùng màu đẩy vào cực trị (side=-1: chuỗi nến tăng trước đỉnh; 1: chuỗi nến giảm trước đáy)"""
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
    """mỗi mã mức chỉ cho 1 lần quét/1 tín hiệu mỗi phía. conf: 0 close, 1 cisd, 2 mss, 3 ifvg"""
    n = len(c); sk = np.empty(n, np.int64); sd = np.empty(n, np.int64); sx = np.empty(n); m = 0
    curH = -2; armH = False; stH = 0; ksH = 0; exH = 0.0; kxH = 0; rH = 0.0
    curL = -2; armL = False; stL = 0; ksL = 0; exL = 0.0; kxL = 0; rL = 0.0
    for k in range(mlook + 3, n):
        # ---------------- BÁN: quét lên trên mức hiL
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
        # ---------------- MUA: quét xuống dưới mức loL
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
    """lệnh limit tại mép FVG cùng chiều gần nhất hình thành trong nhịp đổi cấu trúc (≤W nến trước tín hiệu); NaN nếu không có"""
    out = np.full(len(k), np.nan)
    for s in range(len(k)):
        kk = k[s]
        for j in range(kk, max(kk - W, 2) - 1, -1):
            if d[s] == 1 and l[j] > h[j - 2] and l[j] < c[kk]: out[s] = l[j]; break
            if d[s] == -1 and h[j] < l[j - 2] and h[j] > c[kk]: out[s] = h[j]; break
    return out

@njit(cache=True)
def fvg_zones(Hh, Hl, Hend, Hatr, e, c, maxage, minsz):
    """FVG khung lớn còn hiệu lực tại mỗi nến khung nhỏ (FVG mới nhất mỗi chiều; chết khi nến nhỏ đóng xuyên qua hoặc quá maxage nến lớn)"""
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

# ---------------------------------------------------------------- bối cảnh: xu hướng, bias, phiên
def bias_of(X):
    """Daily Bias Guide trên nến đã đóng q so với q-1: +1 tăng / -1 giảm / 0 tránh; kèm loại (r = đảo chiều, c = tiếp diễn)"""
    h, l, c = X['h'], X['l'], X['c']; ph, pl = np.r_[np.nan, h[:-1]], np.r_[np.nan, l[:-1]]
    up_sw, dn_sw = h > ph, l < pl
    b = np.zeros(len(c), np.int64); kind = np.zeros(len(c), np.int64)   # 1 đảo chiều, 2 tiếp diễn
    rev_dn = up_sw & ~dn_sw & (c < ph); rev_up = dn_sw & ~up_sw & (c > pl)
    con_up = c > ph; con_dn = c < pl
    b[rev_dn] = -1; kind[rev_dn] = 1; b[rev_up] = 1; kind[rev_up] = 1
    b[con_up & ~dn_sw] = 1; kind[con_up & ~dn_sw] = 2; b[con_dn & ~up_sw] = -1; kind[con_dn & ~up_sw] = 2
    return b, kind
BIAS = {'D1': bias_of(D1), 'H4': bias_of(B['H4'])}
vn_day = (mt + 7 * 3600) // 86400; vn_hr = ((mt + 7 * 3600) // 3600) % 24
_g = pd.DataFrame({'d': vn_day, 'h': mh, 'l': ml})[(vn_hr >= 7) & (vn_hr < 14)].groupby('d')
ASIA = (_g.h.max(), _g.l.min())
PIV = fractal(B['H1'], 3)
CTX = {}
for tf in ('M5', 'M15', 'H1', 'H4', 'D1'):
    A = B[tf]; e = A['end']
    id1 = np.searchsorted(D1['end'], e, side='right') - 1; ok = id1 >= 0; i1 = np.clip(id1, 0, None)
    dc, e50, e50_5 = D1['c'][i1], D1['e50'][i1], D1['e50'][np.clip(i1 - 5, 0, None)]
    trd = np.where((dc > e50) & (e50 > e50_5), 1, np.where((dc < e50) & (e50 < e50_5), -1, 0)) * (id1 >= 60)
    H1 = B['H1']; ih = np.clip(np.searchsorted(H1['end'], e, side='right') - 1, 0, None)
    hc, h21, h21_3 = H1['c'][ih], H1['e21'][ih], H1['e21'][np.clip(ih - 3, 0, None)]
    trh = np.where((hc > h21) & (h21 > h21_3), 1, np.where((hc < h21) & (h21 < h21_3), -1, 0))
    bd = np.where(ok, BIAS['D1'][0][i1], 0)
    ih4 = np.searchsorted(B['H4']['end'], e, side='right') - 1; bh4 = np.where(ih4 >= 0, BIAS['H4'][0][np.clip(ih4, 0, None)], 0)
    pdh, pdl = np.where(ok, D1['h'][i1], np.nan), np.where(ok, D1['l'][i1], np.nan)
    CTX[tf] = dict(A=A, trd=trd, trh=trh, bd=bd, bh4=bh4, pdh=pdh, pdl=pdl, hr=((e + 7 * 3600) // 3600) % 24, e=e, atr=A['atr'],
                   i0=np.searchsorted(mt, e, side='left').astype(np.int64))
print(f'nạp dữ liệu {time.time()-T0:.0f}s', flush=True)

# ---------------------------------------------------------------- tín hiệu thô
RAW = {}; CONF = ('close', 'cisd', 'mss', 'ifvg')
def add(key, tf, k, d, ext, opp, en=None, lim=0, exn=6):
    X = CTX[tf]; atr = X['atr']; c = X['A']['c']
    if en is None: en = c[k]
    sl = ext - d * 0.1 * atr[k]; dist = np.maximum(np.abs(en - sl), 0.5 * atr[k]); sl = en - d * dist
    RAW[key] = dict(tf=tf, k=k, d=d, e=en, sl=sl, opp=opp, lim=np.full(len(k), lim, np.int64), exn=exn)
def add2(key, tf, k, d, ext, opp):
    """market khi nến xác nhận đóng + biến thể limit tại FVG của nhịp đổi cấu trúc (hết hạn sau 12 nến)"""
    add(key, tf, k, d, ext, opp)
    A = CTX[tf]['A']; en = fvg_entry(A['h'], A['l'], A['c'], k, d, 12 if tf == 'M5' else 8); ok = np.isfinite(en) & ((en - ext) * d > 0)
    add(key[:3] + (key[3] + '/fvg',), tf, k[ok], d[ok], ext[ok], opp[ok], en=en[ok], lim=1, exn=12)
for tf in ('M5', 'M15'):
    X = CTX[tf]; A = X['A']; o, h, l, c, e = A['o'], A['h'], A['l'], A['c'], X['e']; W = 12 if tf == 'M5' else 8
    # CRT: range = nến khung lớn trước đó, chỉ trong thời gian nến khung lớn hiện tại
    for H in ('H1', 'H4', 'D1'):
        if SEC[H] <= 2 * SEC[tf]: continue
        HB = B[H]; cur = np.searchsorted(HB['end'], e, side='left'); ok = (cur >= 1) & (cur < len(HB['end']))
        pq = np.clip(cur - 1, 0, None); hiL = np.where(ok, HB['h'][pq], np.nan); loL = np.where(ok, HB['l'][pq], np.nan); ID = np.where(ok, cur, -1).astype(np.int64)
        for cf in range(4):
            k, d, ext = gen_trig(o, h, l, c, hiL, ID, loL, ID, cf, W, 6)
            add2(('crt', tf, H, CONF[cf]), tf, k, d, ext, np.where(d == 1, hiL[k], loL[k]))
    # Asia sweep (Liquidity Delivery Model) trong phiên Âu (14–19h) hoặc Âu+Mỹ (14–24h)
    vd = (e - 300 + 7 * 3600) // 86400; hr = X['hr']
    aH = pd.Series(vd).map(ASIA[0]).values; aL = pd.Series(vd).map(ASIA[1]).values
    for win, (a, b) in (('ldn', (14, 19)), ('ldnny', (14, 24))):
        act = (hr >= a) & (hr < b) & np.isfinite(aH)
        hiL = np.where(act, aH, np.nan); loL = np.where(act, aL, np.nan); ID = np.where(act, vd, -1).astype(np.int64)
        for cf in range(4):
            k, d, ext = gen_trig(o, h, l, c, hiL, ID, loL, ID, cf, W, 6)
            add2(('asia', tf, win, CONF[cf]), tf, k, d, ext, np.where(d == 1, aH[k], aL[k]))
    # FVG H4 (POI) → khung nhỏ đổi cấu trúc; TP = đỉnh/đáy ngày trước
    H4 = B['H4']
    for age in (12, 30):
        st, sid, bt, bid = fvg_zones(H4['h'], H4['l'], H4['end'], H4['atr'], e, c, age, 0.1)
        for cf in (1, 2, 3):
            k, d, ext = gen_trig(o, h, l, c, st, sid, bt, bid, cf, 3 * W, 6)
            add2(('fvg4', tf, f'age{age}', CONF[cf]), tf, k, d, ext, np.where(d == 1, X['pdh'][k], X['pdl'][k]))
    # pin + biến thể: Sneaky Pivot / CISD tại swing H1
    hiL, hiID = map_level(A, PIV[0]); loL, loID = map_level(A, PIV[1])
    k, d, en, ext = gen_pivot(o, h, l, c, hiL, loL, 0.5)
    add(('pin', tf, 'h1', 'c3'), tf, k, d, ext, np.where(d == -1, loL[k], hiL[k]), en=en, lim=2, exn=1)
    for cf in range(4):
        k, d, ext = gen_trig(o, h, l, c, hiL, hiID, loL, loID, cf, W, 6)
        add2(('pin', tf, 'h1', CONF[cf]), tf, k, d, ext, np.where(d == -1, loL[k], hiL[k]))
# Daily/H4 bias vào đầu nến kế tiếp
for H in ('H4', 'D1'):
    X = CTX[H]; A = X['A']; b, kind = BIAS[H]
    for kd, nm in ((1, 'rev'), (2, 'cont'), (0, 'both')):
        sel = (b != 0) & ((kind == kd) if kd else True); k = np.where(sel)[0]; d = b[k]
        ext = np.where(d == 1, A['l'][k], A['h'][k])
        add(('bias', H, H, nm), H, k, d, ext, np.where(d == 1, A['h'][k], A['l'][k]), exn=1)
# R.Z.Y Bollinger: xu hướng nhỏ (EMA21 dốc) + nến chạm dải ngoài ngược hướng rồi đóng lại vào trong dải
for tf in ('M5', 'M15', 'H1'):
    X = CTX[tf]; A = X['A']; c = A['c']; o = A['o']
    mid = pd.Series(c).rolling(20).mean().values; sd = pd.Series(c).rolling(20).std(ddof=0).values
    up, lo = mid + 2 * sd, mid - 2 * sd; e21 = A['e21']; slope = e21 - np.r_[np.full(5, np.nan), e21[:-5]]
    for trd_nm, tu, td in (('ema', slope > 0, slope < 0), ('none', np.ones(len(c), bool), np.ones(len(c), bool))):
        lng = tu & (A['l'] <= lo) & (c > lo) & (c > o); sht = td & (A['h'] >= up) & (c < up) & (c < o)
        k = np.where(lng | sht)[0]; k = k[k > 30]; d = np.where(lng[k], 1, -1)
        ext = np.where(d == 1, A['l'][k], A['h'][k])
        add(('bb', tf, trd_nm, 'mid'), tf, k, d, ext, mid[k])
        add(('bb', tf, trd_nm, 'band'), tf, k, d, ext, np.where(d == 1, up[k], lo[k]))
print('tín hiệu thô:', len(RAW), 'bộ', f'{time.time()-T0:.0f}s', flush=True)

# ---------------------------------------------------------------- chạy tổ hợp
RRS = (1.0, 1.5, 2.0, 2.5, 3.0, 'opp'); TRS = ('none', 'd1', 'h1', 'bias', 'biash4', 'd1h1')
SESS = {'all': (0, 24), 'asia': (7, 14), 'ldn': (14, 19), 'ny': (19, 24), 'ldnny': (14, 24)}
HOLD = {'day': 288, 'swing': 864}
PRE = {}
for key, S in RAW.items():
    X = CTX[S['tf']]; k = S['k']
    exn = np.searchsorted(mt, X['e'][k] + S['exn'] * SEC[S['tf']], side='left').astype(np.int64) - 1
    PRE[key] = dict(valid=X['e'][k] >= START, i0=X['i0'][k], exn=exn, hr=X['hr'][k], td=X['trd'][k], th=X['trh'][k], bd=X['bd'][k], bh4=X['bh4'][k])
def run_one(key, rr, trn, ss, hold, slip=SLIP, spadd=0.0, minn=30):
    S = RAW[key]; Q = PRE[key]; d = S['d']
    a, b = SESS[ss]; m = Q['valid'] & (Q['hr'] >= a) & (Q['hr'] < b)
    if trn == 'd1': m &= Q['td'] == d
    elif trn == 'h1': m &= Q['th'] == d
    elif trn == 'd1h1': m &= (Q['td'] == d) & (Q['th'] == d)
    elif trn == 'bias': m &= Q['bd'] == d
    elif trn == 'biash4': m &= Q['bh4'] == d
    r_ = np.abs(S['e'] - S['sl'])
    if rr == 'opp':
        tpv = S['opp']; m &= np.isfinite(tpv) & ((tpv - S['e']) * d >= 1.0 * r_)
        tp = S['e'] + d * np.where(np.isfinite(tpv), np.minimum(np.abs(tpv - S['e']), 5 * r_), 0)
    else: tp = S['e'] + d * rr * r_
    idx = np.where(m)[0]
    if len(idx) < minn: return None
    R, F, Xx = simulate(Q['i0'][idx], d[idx].astype(np.int64), S['e'][idx], S['sl'][idx], tp[idx], S['lim'][idx], Q['exn'][idx], mh, ml, mc, msp + spadd, mday, HOLD[hold], slip, SWAP)
    ok = np.isfinite(R)
    if ok.sum() < minn: return None
    return F[ok], Xx[ok], d[idx][ok], R[ok], S['e'][idx][ok], r_[idx][ok]
def stats_of(Rr, yy):
    n = len(Rr); w = Rr[Rr > 0]; lo = Rr[Rr < 0]; eq = np.cumsum(Rr); dd = float(np.max(np.maximum.accumulate(eq) - eq))
    st = ms = 0
    for x in Rr:
        st = st + 1 if x < 0 else 0; ms = max(ms, st)
    ys = {int(y): [int((yy == y).sum()), round(float(Rr[yy == y].sum()), 2)] for y in YEARS}
    return dict(n=n, wr=round(len(w) / n * 100, 1), exp=round(float(Rr.mean()), 3), tot=round(float(Rr.sum()), 1), pf=round(float(w.sum() / -lo.sum()), 2) if len(lo) else 99,
                dd=round(dd, 1), ms=ms, ys=ys, pos_years=sum(1 for y in YEARS if ys[y][0] and ys[y][1] > 0))
rows = []; TRADES = {}
for key in RAW:
    fam, tf = key[0], key[1]
    for rr, trn, ss, hold in itertools.product(RRS, TRS, SESS, HOLD):
        if fam == 'bias' and ss != 'all': continue
        if fam == 'bias' and trn in ('bias', 'biash4'): continue
        out = run_one(key, rr, trn, ss, hold)
        if out is None: continue
        F, Xx, dd_, R, E, Rk = out
        st = stats_of(R, pd.to_datetime(mt[F], unit='s').year.values)
        st.update(dict(fam=fam, tf=tf, lv=key[2], conf=key[3], rr=rr, trend=trn, sess=ss, hold=hold, key=list(key), id=len(rows)))
        st['long'] = round(float(R[dd_ == 1].mean()), 3) if (dd_ == 1).any() else 0
        st['short'] = round(float(R[dd_ == -1].mean()), 3) if (dd_ == -1).any() else 0
        st['risk_usd'] = round(float(np.median(Rk)), 2)
        rows.append(st); TRADES[st['id']] = out
print(f'{len(rows)} tổ hợp, {sum(r["n"] for r in rows):,} lệnh, {time.time()-T0:.0f}s', flush=True)

score = lambda n_, s_: (s_ / n_) * np.sqrt(n_) if n_ >= 40 else -9
def agg(r, ys): return sum(r['ys'][y][0] for y in ys), sum(r['ys'][y][1] for y in ys)
def wf(rs):
    folds = []; on = 0; os_ = 0.0
    for Y in (2023, 2024, 2025, 2026):
        tr_y = list(range(2021, Y)); best = max(rs, key=lambda r: score(*agg(r, tr_y)))
        tn, ts = best['ys'][Y]; folds.append({'test': Y, 'pick': best['name'], 'test_n': tn, 'test_R': ts}); on += tn; os_ += ts
    return {'folds': folds, 'oos_n': on, 'oos_R': round(os_, 2), 'oos_exp': round(os_ / on, 3) if on else 0}
FN = {'crt': 'CRT', 'asia': 'Quét đỉnh/đáy phiên Á', 'fvg4': 'FVG H4 + đổi cấu trúc', 'bias': 'Daily Bias', 'bb': 'Bollinger R.Z.Y', 'pin': 'Swing H1'}
CFN = {'close': 'đóng lại vào trong', 'cisd': 'CISD', 'mss': 'MSS', 'ifvg': 'IFVG', 'c3': 'Sneaky Pivot 3 nến', 'rev': 'đảo chiều', 'cont': 'tiếp diễn', 'both': 'cả 2',
       'mid': 'TP dải giữa', 'band': 'TP dải đối diện'}
def cname(r):
    cf = r['conf'].split('/'); cs = CFN[cf[0]] + (' → limit tại FVG' if len(cf) > 1 else '')
    return f"{FN[r['fam']]} · {r['tf']} · {r['lv']} · {cs} · TP {'mục tiêu video' if r['rr'] == 'opp' else str(r['rr']) + 'R'} · {r['trend']} · {r['sess']} · {r['hold']}"
for r in rows: r['name'] = cname(r)
KEYS = ('tf', 'lv', 'conf', 'rr', 'trend', 'sess', 'hold')
res = {'n_combos': len(rows), 'n_trades_total': int(sum(r['n'] for r in rows)), 'fam': {}}
for fam in FN:
    rs = [r for r in rows if r['fam'] == fam]
    if not rs: continue
    W_ = wf(rs); pos = round(100 * np.mean([r['exp'] > 0 for r in rs]), 1)
    cand = [r for r in rs if r['n'] >= 100]
    stable = sorted([r for r in cand if r['pos_years'] >= 5 and r['exp'] > 0], key=lambda r: -score(r['n'], r['n'] * r['exp']))
    best = stable[0] if stable else (max(cand, key=lambda r: r['exp']) if cand else max(rs, key=lambda r: r['exp']))
    res['fam'][fam] = {'n_cfg': len(rs), 'pct_pos': pos, 'avg_exp': round(float(np.mean([r['exp'] for r in rs])), 3), 'wf': W_, 'n_stable': len(stable),
                       'best': {k: best[k] for k in ('name', 'n', 'wr', 'exp', 'tot', 'pf', 'dd', 'ms', 'pos_years', 'ys', 'long', 'short', 'risk_usd')},
                       'marg': {kk: {str(v): round(float(np.mean([r['exp'] for r in rs if r[kk] == v])), 3) for v in sorted(set(r[kk] for r in rs), key=str)} for kk in KEYS}}
    print(f"{fam:5s} cfg={len(rs):5d} dương={pos:5.1f}% TB={np.mean([r['exp'] for r in rs]):+.3f} WF {W_['oos_exp']:+.3f}R ({W_['oos_n']}) ổn định={len(stable)} | {best['name'][:90]} n={best['n']} wr={best['wr']} exp={best['exp']:+.3f} yrs={best['pos_years']}", flush=True)
    for r in stable[:6]: print(f"      {r['name'][:110]:110s} n={r['n']} wr={r['wr']} exp={r['exp']:+.3f} dd={r['dd']} ms={r['ms']} yrs={r['pos_years']}")
# pin gốc vs pin + bộ lọc
PINK = ('pin', 'M5', 'h1', 'c3')
res['pin_filters'] = []
for trn in ('h1', 'd1h1', 'bias', 'biash4', 'none', 'd1'):
    r = next((x for x in rows if tuple(x['key']) == PINK and x['rr'] == 'opp' and x['trend'] == trn and x['sess'] == 'ny' and x['hold'] == 'day'), None)
    if r: res['pin_filters'].append({k: r[k] for k in ('trend', 'n', 'wr', 'exp', 'tot', 'pos_years', 'dd', 'ms')}); print('PIN', trn, r['n'], r['wr'], r['exp'], r['pos_years'])
# PIN + bias: chạy thêm lọc kép h1 & bias
S = RAW[PINK]; Q = PRE[PINK]
def pin_combo(extra):
    keep = Q['bd'] == S['d'] if extra == 'bias' else (Q['bh4'] == S['d'] if extra == 'biash4' else Q['bd'] != -S['d'])
    RAW[('pinx', 'M5', 'h1', extra)] = {kk: (v[keep] if isinstance(v, np.ndarray) else v) for kk, v in S.items()}
    PRE[('pinx', 'M5', 'h1', extra)] = {kk: v[keep] for kk, v in Q.items()}
    out = run_one(('pinx', 'M5', 'h1', extra), 'opp', 'h1', 'ny', 'day', minn=10)
    if out is None: return None
    st = stats_of(out[3], pd.to_datetime(mt[out[0]], unit='s').year.values); st['filter'] = 'h1+' + extra
    print('PIN h1 +', extra, st['n'], st['wr'], st['exp'], st['pos_years']); return {k: st[k] for k in ('filter', 'n', 'wr', 'exp', 'tot', 'pos_years', 'dd', 'ms')}
for ex in ('bias', 'biash4', 'notagainst'):
    v = pin_combo(ex)
    if v: res['pin_filters'].append(v)
# ---------------------------------------------------------------- 3 SETUP GHIM (luật đang dùng trên web) — A = liq.py PIN, B = CRT, C = FVG H4
SET = {'A': dict(key=('pin', 'M5', 'h1', 'c3'), rr='opp', trend='h1', sess='ny', hold='day'),
       'B': dict(key=('crt', 'M15', 'H4', 'cisd'), rr=3.0, trend='d1h1', sess='ny', hold='day'),
       'C': dict(key=('fvg4', 'M15', 'age12', 'ifvg/fvg'), rr=2.5, trend='h1', sess='all', hold='day')}
FAMWF = {'B': [('crt', tf, H, cf) for tf in ('M5', 'M15') for H in ('H1', 'H4') for cf in ('cisd', 'ifvg', 'mss', 'close')],
         'C': [('fvg4', tf, 'age12', cf) for tf in ('M5', 'M15') for cf in ('cisd/fvg', 'mss/fvg', 'ifvg/fvg', 'ifvg', 'cisd')]}
def st_of(out):
    F, X_, d_, R_, E_, S_ = out; st = stats_of(R_, pd.to_datetime(mt[F], unit='s').year.values)
    st['long'] = round(float(R_[d_ == 1].mean()), 3) if (d_ == 1).any() else 0; st['short'] = round(float(R_[d_ == -1].mean()), 3) if (d_ == -1).any() else 0
    w = R_[R_ > 0]; st['avgw'] = round(float(w.mean()), 2) if len(w) else 0
    st['risk_usd'] = round(float(np.median(S_)), 2); st['hold_med_h'] = round(float(np.median((mt[X_] - mt[F]) / 3600)), 1); return st
res['setups'] = {}; PORT = []
for nm, cf in SET.items():
    key = cf['key']; base = run_one(key, cf['rr'], cf['trend'], cf['sess'], cf['hold'])
    if base is None: continue
    S_ = st_of(base); S_.update({k: (list(v) if k == 'key' else v) for k, v in cf.items()})
    S_['rr_table'] = []
    for rr in RRS:
        o = run_one(key, rr, cf['trend'], cf['sess'], cf['hold'], minn=10)
        if o is not None: s2 = st_of(o); S_['rr_table'].append({k: s2[k] for k in ('n', 'wr', 'exp', 'tot', 'pf', 'dd', 'ms', 'avgw', 'pos_years')} | {'rr': rr})
    S_['variants'] = []
    for chg, vals in (('trend', TRS), ('sess', tuple(SESS))):
        for v in vals:
            if v == cf[chg]: continue
            a = dict(cf); a[chg] = v; o = run_one(key, a['rr'], a['trend'], a['sess'], a['hold'], minn=10)
            if o is not None: s2 = st_of(o); S_['variants'].append({k: s2[k] for k in ('n', 'wr', 'exp', 'pos_years', 'dd')} | {'chg': chg, 'val': v})
    for chg, alt in (('conf', [key[:3] + (c,) for c in ('close', 'cisd', 'mss', 'ifvg', 'cisd/fvg', 'ifvg/fvg') if c != key[3]]), ('tf', [(key[0], 'M5' if key[1] == 'M15' else 'M15') + key[2:]])):
        if nm == 'A': continue
        for k2 in alt:
            if k2 not in RAW: continue
            o = run_one(k2, cf['rr'], cf['trend'], cf['sess'], cf['hold'], minn=10)
            if o is not None: s2 = st_of(o); S_['variants'].append({k: s2[k] for k in ('n', 'wr', 'exp', 'pos_years', 'dd')} | {'chg': chg, 'val': k2[3] if chg == 'conf' else k2[1]})
    if nm == 'B':
        for H in ('H1',):
            o = run_one(('crt', 'M15', H, 'cisd'), cf['rr'], cf['trend'], cf['sess'], cf['hold'], minn=10)
            if o is not None: s2 = st_of(o); S_['variants'].append({k: s2[k] for k in ('n', 'wr', 'exp', 'pos_years', 'dd')} | {'chg': 'htf', 'val': H})
    o2 = run_one(key, cf['rr'], cf['trend'], cf['sess'], cf['hold'], slip=0.15, spadd=0.10)
    S_['cost2'] = {'n': int(len(o2[3])), 'exp': round(float(o2[3].mean()), 3), 'wr': round(float((o2[3] > 0).mean() * 100), 1)} if o2 else None
    if nm in FAMWF:      # walk-forward trong họ (chọn cấu hình bằng năm cũ, thử năm sau)
        fr = []
        for k2, rr, t, s in itertools.product(FAMWF[nm], (1.5, 2.0, 2.5, 3.0, 'opp'), ('none', 'd1', 'h1', 'd1h1'), ('all', 'ldnny', 'ny')):
            if k2 not in RAW: continue
            o = run_one(k2, rr, t, s, 'day', minn=20)
            if o is None: continue
            yy = pd.to_datetime(mt[o[0]], unit='s').year.values
            fr.append({'name': f'{k2[1]} {k2[2]} {k2[3]} · TP {rr} · {t} · {s}', 'ys': {y: [int((yy == y).sum()), round(float(o[3][yy == y].sum()), 2)] for y in YEARS}})
        sc = lambda n_, s_: (s_ / n_) * np.sqrt(n_) if n_ >= 20 else -9
        folds = []; on = 0; os_ = 0.0
        for Y in (2023, 2024, 2025, 2026):
            tr_y = list(range(2021, Y)); b = max(fr, key=lambda r: sc(*agg(r, tr_y))); tn, ts = b['ys'][Y]
            folds.append({'test': Y, 'pick': b['name'], 'test_n': tn, 'test_R': ts}); on += tn; os_ += ts
        S_['wf'] = {'folds': folds, 'oos_n': on, 'oos_exp': round(os_ / max(on, 1), 3), 'n_cfg': len(fr), 'pct_pos': round(100 * np.mean([sum(v[1] for v in r['ys'].values()) > 0 for r in fr]), 0)}
    F, X_, d_, R_, E_, Rk = base
    S_['trades'] = [[int(mt[f]), int(mt[x]) + 300, int(dd), round(float(r), 3), round(float(e), 2), round(float(s), 2)] for f, x, dd, r, e, s in zip(F, X_, d_, R_, E_, Rk)]
    hv = ((mt[F] + 7 * 3600) // 3600) % 24; S_['by_hour'] = {int(h): [int((hv == h).sum()), round(float(R_[hv == h].sum()), 2)] for h in range(24) if (hv == h).any()}
    res['setups'][nm] = S_; PORT.append(base)
    print(f"SETUP {nm}: n={S_['n']} wr={S_['wr']} exp={S_['exp']:+.3f} yrs={S_['pos_years']} cost2={S_['cost2']} wf={S_.get('wf', {}).get('oos_exp')}", flush=True)
if PORT:
    R_ = np.concatenate([p[3] for p in PORT]); T_ = np.concatenate([mt[p[0]] for p in PORT]); X_ = np.concatenate([mt[p[1]] for p in PORT]); o = np.argsort(T_); R_, T_, X_ = R_[o], T_[o], X_[o]
    st = stats_of(R_, pd.to_datetime(T_, unit='s').year.values); st['max_open'] = max(int(((T_ <= t) & (X_ > t)).sum()) for t in T_)
    st['per_month'] = round(len(R_) / (len(YEARS) * 12 - 1), 1); res['portfolio'] = st
    print('DANH MỤC A+B+C:', {k: st[k] for k in ('n', 'wr', 'exp', 'tot', 'dd', 'ms', 'pos_years', 'max_open', 'per_month')}, flush=True)
res['updated'] = time.strftime('%Y-%m-%d %H:%M'); res['secs'] = round(time.time() - T0)
json.dump(res, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, default=lambda o: o.tolist() if hasattr(o, 'tolist') else str(o))
print(f'xong {res["secs"]}s')
if len(sys.argv) > 3:
    open(sys.argv[3], 'w', encoding='utf-8').write('window.BEG = ' + json.dumps(res, ensure_ascii=False, default=lambda o: o.tolist() if hasattr(o, 'tolist') else str(o)) + ';\n')
