/* ICT Gold Lab — Trang "Day trade M5": phương pháp ngắn hạn rút ra từ 5 video (11/2026) sau khi backtest trên tick Exness 2021–2026.
   Luật đang dùng = cấu hình GHIM trong backtest/liq.py (Sneaky Pivot 3 nến trên M5 tại đỉnh/đáy swing H1, thuận xu hướng H1, phiên New York).
   Số liệu: data/liq.js. Máy quét trực tiếp: nến PAXG/USDT của Binance (≈ XAUUSD, có ô bù chênh lệch giá sàn). */
'use strict';
const Day = {
  sig: [], lastScan: 0, timer: null, seen: Store.get('daySeen', 0),
  VN: t => (Math.floor((t + 7 * 3600) / 3600)) % 24,

  init() {
    setInterval(() => { if (Router.cur === 'day') this.scan(true); }, 60e3);
  },
  cls: v => v > 0.05 ? 'pos' : v < -0.05 ? 'neg' : '',
  pct: v => `${v}%`,

  // ---------------------------------------------------------------- máy quét trực tiếp
  pivots(H, k) {           // fractal k nến mỗi bên trên H1 → {lv, conf (thời điểm xác nhận), side}
    const hi = [], lo = [];
    for (let j = k; j < H.length - k; j++) {
      let isH = true, isL = true;
      for (let q = j - k; q < j; q++) { if (H[q].h >= H[j].h) isH = false; if (H[q].l <= H[j].l) isL = false; }
      for (let q = j + 1; q <= j + k; q++) { if (H[q].h > H[j].h) isH = false; if (H[q].l < H[j].l) isL = false; }
      if (isH) hi.push({ lv: H[j].h, conf: H[j + k].t + 3600, t: H[j].t });
      if (isL) lo.push({ lv: H[j].l, conf: H[j + k].t + 3600, t: H[j].t });
    }
    return { hi, lo };
  },
  lastBefore(arr, T) { let r = null; for (const p of arr) { if (p.conf <= T) r = p; else break; } return r; },
  compute(m5, h1) {
    const now = Date.now() / 1000, M = m5.filter(b => b.t + 300 <= now), H = h1.filter(b => b.t + 3600 <= now);
    const e21 = Plan.ema(H.map(b => b.c), 21), P = this.pivots(H, 3);
    const tr = M.map((b, i) => i ? Math.max(b.h - b.l, Math.abs(b.h - M[i - 1].c), Math.abs(b.l - M[i - 1].c)) : b.h - b.l), atr = [];
    tr.forEach((x, i) => atr.push(i ? (atr[i - 1] * 13 + x) / 14 : x));
    const trendAt = T => { let i = H.length - 1; while (i >= 0 && H[i].t + 3600 > T) i--; if (i < 3) return 0; const c = H[i].c, e = e21[i], e3 = e21[i - 3]; return c > e && e > e3 ? 1 : c < e && e < e3 ? -1 : 0; };
    const sigs = []; let busy = -1;
    for (let k = 30; k < M.length; k++) {
      const a = M[k - 1], b = M[k], T = b.t + 300, b1 = Math.abs(a.c - a.o), b2 = Math.abs(b.c - b.o), r2 = b.h - b.l;
      if (b1 <= 0 || b2 > 0.5 * b1) continue;
      const hi = this.lastBefore(P.hi, T), lo = this.lastBefore(P.lo, T); if (!hi || !lo) continue;
      const doji = r2 > 0 ? b2 <= 0.15 * r2 : true, lowP = Math.min(a.l, b.l), highP = Math.max(a.h, b.h);
      let d = 0, e, ext;
      if (a.c < a.o && lowP <= lo.lv && (b.c >= b.o || doji) && b.h > b.c) { d = 1; e = b.h; ext = lowP; }
      else if (a.c > a.o && highP >= hi.lv && (b.c <= b.o || doji) && b.l < b.c) { d = -1; e = b.l; ext = highP; }
      if (!d) continue;
      const hr = this.VN(T), tdir = trendAt(T), inS = hr >= 19 && hr < 24;
      let sl = ext - d * 0.1 * atr[k]; const dist = Math.max(Math.abs(e - sl), 0.5 * atr[k]); sl = e - d * dist;
      const opp = d === 1 ? hi.lv : lo.lv, room = (opp - e) * d, tp = e + d * Math.min(room, 5 * dist);
      const s = { k, t: T, d, e, sl, tp, r: dist, lvl: d === 1 ? lo.lv : hi.lv, hr, tdir, inS, okTrend: tdir === d, okRoom: room >= dist, valid: false, st: '' };
      s.valid = s.inS && s.okTrend && s.okRoom;
      if (!s.valid) { s.st = !s.inS ? 'ngoài giờ 19–24h' : !s.okTrend ? 'ngược xu hướng H1' : 'TP < 1R'; sigs.push(s); continue; }
      if (k < busy) { s.st = 'đang có lệnh'; s.valid = false; sigs.push(s); continue; }
      // nến 3 = M[k+1]: khớp khi phá đỉnh/đáy nến 2
      const c3 = M[k + 1];
      if (!c3) { s.st = 'CHỜ'; sigs.push(s); continue; }
      const fill = d === 1 ? c3.h >= e : c3.l <= e;
      if (!fill) { s.st = 'không khớp'; sigs.push(s); continue; }
      let j = k + 1, res = null;
      for (; j < M.length && j <= k + 1 + 288; j++) {
        const x = M[j];
        if (d === 1 ? x.l <= sl : x.h >= sl) { res = 'SL'; break; }
        if (j > k + 1 && (d === 1 ? x.h >= tp : x.l <= tp)) { res = 'TP'; break; }
      }
      s.st = res || (j > k + 289 ? 'Hết 24h' : 'ĐANG MỞ'); s.R = res === 'TP' ? (tp - e) * d / dist : res === 'SL' ? -1 : null; s.exitT = res ? M[j].t + 300 : null;
      busy = res ? j : M.length; sigs.push(s);
    }
    const last = M[M.length - 1], hiNow = this.lastBefore(P.hi, now), loNow = this.lastBefore(P.lo, now);
    return { sigs, last, hi: hiNow, lo: loNow, trend: trendAt(now + 1), atr: atr[atr.length - 1], M };
  },
  async scan(silent) {
    const box = $('#dyLive'); if (!box) return;
    if (!silent) box.innerHTML = '<div class="muted">Đang tải nến M5 + M15 + H1 …</div>';
    try {
      const [m5, h1, m15] = await Promise.all([Plan.fetchK('5m', 1500), Plan.fetchK('1h', 3000), Plan.fetchK('15m', 1500)]);
      this.S = this.compute(m5, h1.slice(-1000)); this.lastScan = Date.now(); this.paintLive();
      try { this.S2 = this.computeBC(m15, h1); this.paintBC(); } catch (e) { console.error(e); const b2 = $('#dyLive2'); if (b2) b2.innerHTML = `<div class="note bad">Lỗi máy quét B/C: ${esc(String(e.message || e))}</div>`; }
    } catch (e) { box.innerHTML = `<div class="note bad">Không tải được dữ liệu Binance: ${esc(String(e.message || e))}. Thử lại sau.</div>`; }
  },

  // ---------------------------------------------------------------- setup B (CRT H4 + CISD M15) và C (FVG H4 + IFVG M15 → limit tại FVG) — bản JS của backtest/beg.py
  _nyF: null,
  nyOff(t) {               // chênh lệch giờ New York so với UTC (−5 mùa đông / −4 mùa hè)
    if (!this._nyF) this._nyF = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hour: 'numeric', hourCycle: 'h23' });
    const d = new Date(t * 1000); let o = (+this._nyF.format(d) % 24) - d.getUTCHours(); if (o > 12) o -= 24; if (o < -12) o += 24; return o;
  },
  bucket(H, P) {           // gộp H1 thành H4/D1 giống MT5 (ngày bắt đầu 17:00 New York)
    const out = [];
    for (const b of H) {
      const id = Math.floor((b.t + (this.nyOff(b.t) + 7) * 3600) / P), l = out[out.length - 1];
      if (l && l.id === id) { l.h = Math.max(l.h, b.h); l.l = Math.min(l.l, b.l); l.c = b.c; }
      else out.push({ id, t: b.t, o: b.o, h: b.h, l: b.l, c: b.c, end: (id + 1) * P - (this.nyOff(b.t) + 7) * 3600 });   // end = giờ đóng danh nghĩa
    }
    return out;
  },
  atrW(B) { const a = []; B.forEach((b, i) => { const x = i ? Math.max(b.h - b.l, Math.abs(b.h - B[i - 1].c), Math.abs(b.l - B[i - 1].c)) : b.h - b.l; a.push(i ? (a[i - 1] * 13 + x) / 14 : x); }); return a; },
  cisdRef(M, kx, side) {   // giá mở nến đầu chuỗi nến cùng màu đẩy vào cực trị
    let j = kx; const up = q => M[q].c > M[q].o, dn = q => M[q].c < M[q].o;
    if (side === -1) { while (j > 0 && !up(j)) j--; while (j > 0 && up(j - 1)) j--; }
    else { while (j > 0 && !dn(j)) j--; while (j > 0 && dn(j - 1)) j--; }
    return M[j].o;
  },
  // máy trạng thái quét mức + xác nhận (giống gen_trig): conf 'cisd' | 'ifvg'; lv(k) → {hi, hiID, lo, loID}
  trig(M, lv, conf, W, mlook) {
    const out = []; const S = { 1: { cur: -2, arm: false, st: 0, ks: 0, ex: 0, kx: 0 }, '-1': { cur: -2, arm: false, st: 0, ks: 0, ex: 0, kx: 0 } };
    for (let k = mlook + 3; k < M.length; k++) {
      const L = lv(k), b = M[k];
      for (const d of [-1, 1]) {
        const s = S[d], id = d === -1 ? L.hiID : L.loID, lev = d === -1 ? L.hi : L.lo;
        if (id !== s.cur) { s.cur = id; s.arm = id >= 0; s.st = 0; }
        if (s.st === 1) {
          if (k - s.ks > W || id < 0) s.st = 0;
          else if (d === -1 ? b.h > s.ex : b.l < s.ex) { s.ex = d === -1 ? b.h : b.l; s.kx = k; }
        } else if (s.arm && (d === -1 ? b.h > lev : b.l < lev)) { s.arm = false; s.st = 1; s.ks = k; s.ex = d === -1 ? b.h : b.l; s.kx = k; }
        if (s.st !== 1) continue;
        let fire = false;
        if (conf === 'cisd') { const r = this.cisdRef(M, s.kx, d); fire = d === -1 ? b.c < r : b.c > r; }
        else for (let j = k - 1; j >= s.ks - mlook; j--) {
          if (j < 2) break;
          if (d === -1 && M[j].l > M[j - 2].h) { fire = b.c < M[j - 2].h; break; }
          if (d === 1 && M[j].h < M[j - 2].l) { fire = b.c > M[j - 2].l; break; }
        }
        if (fire) { out.push({ k, d, ext: s.ex }); s.st = 0; }
      }
    }
    return out;
  },
  computeBC(m15, h1) {
    const now = Date.now() / 1000, M = m15.filter(b => b.t + 900 <= now), H = h1.filter(b => b.t + 3600 <= now);
    const H4 = this.bucket(H, 14400), D = this.bucket(H, 86400), a15 = this.atrW(M), a4 = this.atrW(H4);
    const e21 = Plan.ema(H.map(b => b.c), 21), e50 = Plan.ema(D.map(b => b.c), 50);
    const idxBefore = (A, T) => { let lo = 0, hi = A.length - 1, r = -1; while (lo <= hi) { const m = (lo + hi) >> 1; if (A[m].end <= T) { r = m; lo = m + 1; } else hi = m - 1; } return r; };
    const Hend = H.map(b => ({ end: b.t + 3600 }));
    const trH = T => { const i = idxBefore(Hend, T); if (i < 3) return 0; const c = H[i].c, e = e21[i], e3 = e21[i - 3]; return c > e && e > e3 ? 1 : c < e && e < e3 ? -1 : 0; };
    const trD = T => { const i = idxBefore(D, T); if (i < 55) return 0; const c = D[i].c, e = e50[i], e5 = e50[i - 5]; return c > e && e > e5 ? 1 : c < e && e < e5 ? -1 : 0; };
    // ---- B: CRT — range = nến H4 trước, nến H4 hiện tại quét đỉnh/đáy, M15 xác nhận CISD
    let p4 = 0;
    const crtLv = k => {      // nến H4 chứa nến M15 thứ k (theo mã ô giờ) → range = nến H4 liền trước
      const t = M[k].t, id = Math.floor((t + (this.nyOff(t) + 7) * 3600) / 14400);
      while (p4 < H4.length && H4[p4].id < id) p4++;
      const pv = H4[p4 - 1]; return pv ? { hi: pv.h, hiID: id, lo: pv.l, loID: id } : { hi: NaN, hiID: -1, lo: NaN, loID: -1 };
    };
    const sim = (s, startK, lim, expK) => {        // quản lý lệnh trên nến M15 (SL & TP cùng nến → tính SL)
      let fill = -1, j = startK;
      if (lim) {
        for (; j < M.length && j <= expK; j++) { const x = M[j]; if (s.d === 1 ? x.l <= s.e : x.h >= s.e) { fill = j; break; } if (s.d === 1 ? x.h >= s.tp : x.l <= s.tp) break; }
        if (fill < 0) return j > expK ? { st: 'không khớp' } : j >= M.length ? { st: 'CHỜ KHỚP', open: true } : { st: 'hủy: chạm TP trước' };
      }
      else { fill = startK; if (fill >= M.length) return { st: 'VÀO NGAY', open: true }; }
      for (j = fill; j < M.length && j <= fill + 96; j++) {
        const x = M[j];
        if (s.d === 1 ? x.l <= s.sl : x.h >= s.sl) return { st: 'SL', R: -1, x: j, fill };
        if ((j > fill || !lim) && (s.d === 1 ? x.h >= s.tp : x.l <= s.tp)) return { st: 'TP', R: (s.tp - s.e) * s.d / s.r, x: j, fill };
      }
      return j > fill + 96 ? { st: 'Hết 24h', R: (M[fill + 96].c - s.e) * s.d / s.r, x: fill + 96, fill } : { st: 'ĐANG MỞ', fill, open: true };
    };
    const mk = (tag, g, en, rr) => {
      const k = g.k, d = g.d, T = M[k].t + 900; let sl = g.ext - d * 0.1 * a15[k]; const dist = Math.max(Math.abs(en - sl), 0.5 * a15[k]); sl = en - d * dist;
      return { tag, k, t: T, d, e: en, sl, tp: en + d * rr * dist, r: dist, hr: this.VN(T), th: trH(T), td: trD(T) };
    };
    const B = [], C = []; let busyB = -1, busyC = -1;
    for (const g of this.trig(M, crtLv, 'cisd', 8, 6)) {
      const s = mk('B', g, M[g.k].c, 3);
      const bS = +Store.get('bStart', 19); s.inS = s.hr >= bS && s.hr < 24; s.okT = s.td === g.d && s.th === g.d; s.valid = s.inS && s.okT;
      if (!s.valid) { s.st = !s.inS ? `ngoài giờ ${bS}–24h` : 'ngược xu hướng D1/H1'; B.push(s); continue; }
      if (g.k < busyB) { s.st = 'đang có lệnh'; s.valid = false; B.push(s); continue; }
      const r = sim(s, g.k + 1, false); Object.assign(s, r); busyB = r.open ? M.length : r.x; B.push(s);
    }
    // ---- C: vùng FVG H4 còn hiệu lực (≤12 nến H4, chưa bị đóng xuyên), M15 IFVG → limit tại FVG M15
    let q = 0, bz = null, sz = null;
    const zoneLv = k => {
      const T = M[k].t + 900;
      while (q < H4.length && H4[q].end <= T) {
        if (q >= 2) {
          if (H4[q].l - H4[q - 2].h >= 0.1 * a4[q]) bz = { top: H4[q].l, bot: H4[q - 2].h, id: q };
          if (H4[q - 2].l - H4[q].h >= 0.1 * a4[q]) sz = { bot: H4[q].h, top: H4[q - 2].l, id: q };
        }
        q++;
      }
      if (bz && (M[k].c < bz.bot || q - 1 - bz.id > 12)) bz = null;
      if (sz && (M[k].c > sz.top || q - 1 - sz.id > 12)) sz = null;
      this._zone = { bz, sz };
      return { hi: sz ? sz.bot : NaN, hiID: sz ? sz.id : -1, lo: bz ? bz.top : NaN, loID: bz ? bz.id : -1 };
    };
    for (const g of this.trig(M, zoneLv, 'ifvg', 24, 6)) {
      let en = NaN;
      for (let j = g.k; j >= Math.max(g.k - 8, 2); j--) {
        if (g.d === 1 && M[j].l > M[j - 2].h && M[j].l < M[g.k].c) { en = M[j].l; break; }
        if (g.d === -1 && M[j].h < M[j - 2].l && M[j].h > M[g.k].c) { en = M[j].h; break; }
      }
      if (!isFinite(en) || (en - g.ext) * g.d <= 0) continue;
      const s = mk('C', g, en, 2.5); s.okT = s.th === g.d; s.valid = s.okT;
      if (!s.valid) { s.st = 'ngược xu hướng H1'; C.push(s); continue; }
      if (g.k < busyC) { s.st = 'đang có lệnh'; s.valid = false; C.push(s); continue; }
      s.exp = M[g.k].t + 900 + 12 * 900;
      const r = sim(s, g.k + 1, true, g.k + 12); Object.assign(s, r); busyC = r.open ? M.length : (r.x != null ? r.x : busyC); C.push(s);
    }
    zoneLv(M.length - 1);
    const lastH4 = H4[H4.length - 1], prevH4 = H4[H4.length - 2];
    return { B, C, M, last: M[M.length - 1], h4: lastH4, h4p: prevH4, zone: this._zone, th: trH(now + 1), td: trD(now + 1), now };
  },
  paintBC() {
    const S = this.S2, box = $('#dyLive2'); if (!S || !box) return;
    const o = this.off(), px = v => f2(v + o), TRN = { 1: '<span class="pill up">TĂNG</span>', '-1': '<span class="pill down">GIẢM</span>', 0: '<span class="pill">không rõ</span>' };
    const act = A => A.filter(s => s.valid && (s.st === 'VÀO NGAY' || s.st === 'CHỜ KHỚP' || s.st === 'ĐANG MỞ'));
    const head = (A, nm) => {
      const s = act(A).pop(); if (!s) return `<div class="muted" style="font-size:13px">Không có lệnh/tín hiệu ${nm} đang chờ.</div>`;
      const side = s.d === 1 ? 'MUA' : 'BÁN', rr = ((s.tp - s.e) * s.d / s.r).toFixed(1);
      if (s.st === 'VÀO NGAY') return `<div class="note ok" style="margin:0"><b>🔔 ${nm}: ${side} NGAY (market) ~${px(s.e)}</b> · SL ${px(s.sl)} (${s.r.toFixed(2)}$) · TP ${px(s.tp)} (${rr}R)</div>`;
      if (s.st === 'CHỜ KHỚP') return `<div class="note ok" style="margin:0"><b>🔔 ${nm}: đặt ${s.d === 1 ? 'BUY LIMIT' : 'SELL LIMIT'} tại ${px(s.e)}</b> · SL ${px(s.sl)} (${s.r.toFixed(2)}$) · TP ${px(s.tp)} (${rr}R) · hủy nếu chưa khớp trước ${T.fmt(s.exp, false)} hoặc giá chạm TP trước.</div>`;
      return `<div class="note warn" style="margin:0"><b>📌 ${nm}: đang có lệnh ${side}</b> vào ${px(s.e)} · SL ${px(s.sl)} · TP ${px(s.tp)}</div>`;
    };
    const tbl = A => A.slice(-6).reverse().map(s => `<tr><td class="mono">${T.fmt(s.t, false)}</td><td><span class="pill ${s.d === 1 ? 'up' : 'down'}">${s.d === 1 ? 'MUA' : 'BÁN'}</span></td><td class="mono">${px(s.e)}</td><td class="mono">${px(s.sl)}</td><td class="mono">${px(s.tp)}</td><td>${s.valid ? '<b>' + s.st + '</b>' : '<span class="muted">bỏ: ' + s.st + '</span>'}</td><td class="mono ${s.R != null ? this.cls(s.R) : ''}">${s.R != null ? fR(s.R) : ''}</td></tr>`).join('') || '<tr><td colspan="7" class="muted">Chưa có</td></tr>';
    const z = S.zone || {}, hdr = '<tr><th>Tín hiệu</th><th>Hướng</th><th>Vào</th><th>SL</th><th>TP</th><th>Trạng thái</th><th>KQ</th></tr>';
    box.innerHTML = `<div class="grid g4">
        <div class="card kpi"><div class="l">Xu hướng D1 (EMA50) · H1 (EMA21)</div><div style="margin-top:6px">D1 ${TRN[S.td]} · H1 ${TRN[S.th]}</div></div>
        <div class="card kpi"><div class="l">Range CRT = nến H4 trước (từ ${T.fmt(S.h4p.t, false)})</div><div class="mono" style="margin-top:6px">Đỉnh ${px(S.h4p.h)} · Đáy ${px(S.h4p.l)}</div></div>
        <div class="card kpi"><div class="l">FVG H4 tăng còn hiệu lực (vùng MUA)</div><div class="mono" style="margin-top:6px">${z.bz ? px(z.bz.bot) + ' – ' + px(z.bz.top) : '—'}</div></div>
        <div class="card kpi"><div class="l">FVG H4 giảm còn hiệu lực (vùng BÁN)</div><div class="mono" style="margin-top:6px">${z.sz ? px(z.sz.bot) + ' – ' + px(z.sz.top) : '—'}</div></div>
      </div>
      <div class="grid g2" style="margin-top:10px">
        <div><h4 style="margin:4px 0">Setup B — CRT H4 + CISD M15 (19–24h)</h4>${head(S.B, 'Setup B')}<div class="tblwrap" style="margin-top:6px"><table class="tbl">${hdr}${tbl(S.B)}</table></div></div>
        <div><h4 style="margin:4px 0">Setup C — FVG H4 + IFVG M15 (mọi giờ)</h4>${head(S.C, 'Setup C')}<div class="tblwrap" style="margin-top:6px"><table class="tbl">${hdr}${tbl(S.C)}</table></div></div>
      </div>
      <p class="muted" style="font-size:12px;margin:6px 0 0">Nến H4/D1 được gộp từ H1 theo giờ New York (ngày bắt đầu 17:00 NY = 4h/5h sáng VN) giống MT5. Kết quả "KQ" mô phỏng trên nến M15 nên có thể lệch nhẹ so với M5.</p>`;
    const fresh = [...act(S.B), ...act(S.C)].filter(s => s.st !== 'ĐANG MỞ' && s.t > this.seen);
    if (fresh.length) { const s = fresh[fresh.length - 1]; this.seen = s.t; Store.set('daySeen', s.t);
      try { if (window.Notification && Notification.permission === 'granted') new Notification('ICT Gold Lab — Setup ' + s.tag, { body: `${s.d === 1 ? 'MUA' : 'BÁN'} ${px(s.e)} · SL ${px(s.sl)} · TP ${px(s.tp)}` }); } catch (e) { } }
  },
  off() { const v = +Store.get('dayOff', 0), S = this.S; return v > 0 && S ? v - S.last.c : 0; },
  paintLive() {
    const S = this.S, box = $('#dyLive'); if (!S || !box) return;
    const o = this.off(), px = v => f2(v + o), now = Date.now() / 1000, hr = this.VN(now), inS = hr >= 19 && hr < 24;
    const TRN = { 1: '<span class="pill up">TĂNG → chỉ MUA</span>', '-1': '<span class="pill down">GIẢM → chỉ BÁN</span>', 0: '<span class="pill">Không rõ → đứng ngoài</span>' };
    const valid = S.sigs.filter(s => s.valid), cand = S.sigs.slice(-6).reverse();
    const lastSig = S.sigs[S.sigs.length - 1], pending = lastSig && lastSig.valid && lastSig.st === 'CHỜ' && lastSig.k === S.M.length - 1;
    const open = valid.find(s => s.st === 'ĐANG MỞ');
    let head;
    if (pending) { const s = lastSig; head = `<div class="note ok" style="font-size:15px;margin:0"><b>🔔 CÓ TÍN HIỆU — đặt ${s.d === 1 ? 'BUY STOP' : 'SELL STOP'} tại ${px(s.e)}</b><br>SL ${px(s.sl)} (${s.r.toFixed(2)}$) · TP ${px(s.tp)} (${((s.tp - s.e) * s.d / s.r).toFixed(1)}R, swing H1 đối diện) · <b>chỉ hiệu lực tới ${T.fmt(s.t + 300, false)}</b> (hết nến thứ 3). Không khớp → hủy lệnh.</div>`; }
    else if (open) { const s = open; head = `<div class="note warn" style="font-size:15px;margin:0"><b>📌 Đang có lệnh ${s.d === 1 ? 'MUA' : 'BÁN'}</b> từ ${T.fmt(s.t + 300, false)} · vào ${px(s.e)} · SL ${px(s.sl)} · TP ${px(s.tp)}. Không dời SL, không chốt tay sớm (trừ khi có tin đỏ trong 5 phút tới).</div>`; }
    else head = `<div class="note" style="margin:0"><b>${inS ? '👀 Trong giờ giao dịch (19:00–24:00) — đang chờ mô hình 3 nến tại mức swing H1.' : '⏸ Ngoài giờ giao dịch. Cửa sổ vào lệnh: 19:00–24:00 giờ VN.'}</b></div>`;
    const dist = (lv, d) => lv ? `${px(lv.lv)} <span class="muted">(${((lv.lv - S.last.c) * d).toFixed(1)}$ ${d > 0 ? 'phía trên' : 'phía dưới'})</span>` : '—';
    const rows = cand.map(s => `<tr><td class="mono">${T.fmt(s.t, false)}</td><td><span class="pill ${s.d === 1 ? 'up' : 'down'}">${s.d === 1 ? 'MUA' : 'BÁN'}</span></td><td class="mono">${px(s.e)}</td><td class="mono">${px(s.sl)}</td><td class="mono">${px(s.tp)}</td><td>${s.valid ? '<b>' + s.st + '</b>' : '<span class="muted">bỏ: ' + s.st + '</span>'}</td><td class="mono ${s.R != null ? this.cls(s.R) : ''}">${s.R != null ? fR(s.R) : ''}</td></tr>`).join('');
    const vrow = valid.slice(-8).reverse().map(s => `<tr><td class="mono">${T.fmt(s.t)}</td><td><span class="pill ${s.d === 1 ? 'up' : 'down'}">${s.d === 1 ? 'MUA' : 'BÁN'}</span></td><td class="mono">${px(s.e)}</td><td>${s.st}</td><td class="mono ${s.R != null ? this.cls(s.R) : ''}"><b>${s.R != null ? fR(s.R) : '—'}</b></td></tr>`).join('');
    box.innerHTML = `${head}
      <div class="grid g4" style="margin-top:10px">
        <div class="card kpi"><div class="l">Giá PAXG${o ? ' (đã bù về giá sàn)' : ''}</div><div class="v">${px(S.last.c)}</div><div class="l">nến M5 đóng ${T.fmt(S.last.t + 300, false)}</div></div>
        <div class="card kpi"><div class="l">Xu hướng H1 (giá vs EMA21 dốc)</div><div style="margin-top:6px">${TRN[S.trend]}</div></div>
        <div class="card kpi"><div class="l">Swing H1 cao gần nhất (vùng BÁN / TP lệnh mua)</div><div class="mono" style="margin-top:6px">${dist(S.hi, 1)}</div></div>
        <div class="card kpi"><div class="l">Swing H1 thấp gần nhất (vùng MUA / TP lệnh bán)</div><div class="mono" style="margin-top:6px">${dist(S.lo, -1)}</div></div>
      </div>
      <div class="grid g2" style="margin-top:10px">
        <div><h4 style="margin:4px 0">Mô hình 3 nến gần nhất (mọi giờ, có lý do loại)</h4><div class="tblwrap"><table class="tbl"><tr><th>Nến 2 đóng</th><th>Hướng</th><th>Stop</th><th>SL</th><th>TP</th><th>Trạng thái</th><th>KQ</th></tr>${rows || '<tr><td colspan="7" class="muted">Chưa có</td></tr>'}</table></div></div>
        <div><h4 style="margin:4px 0">Tín hiệu hợp lệ 5 ngày qua (forward test)</h4><div class="tblwrap"><table class="tbl"><tr><th>Thời gian</th><th>Hướng</th><th>Vào</th><th>Kết quả</th><th>R</th></tr>${vrow || '<tr><td colspan="5" class="muted">Không có tín hiệu hợp lệ — bình thường (~2 lệnh/tháng)</td></tr>'}</table></div></div>
      </div>
      <p class="muted" style="font-size:12px;margin:6px 0 0">Cập nhật ${new Date(this.lastScan).toLocaleTimeString('vi-VN')} · tự quét lại mỗi phút khi đang mở trang. Nguồn PAXG/USDT (Binance) có thể lệch vài $ so với XAUUSD của sàn — nhập giá sàn hiện tại vào ô bù để quy đổi. Luôn kiểm tra lại mô hình trên chart MT5 của bạn trước khi đặt lệnh.</p>`;
    // thông báo trình duyệt khi có tín hiệu mới
    if (pending && lastSig.t > this.seen) {
      this.seen = lastSig.t; Store.set('daySeen', lastSig.t);
      try { if (window.Notification && Notification.permission === 'granted') new Notification('ICT Gold Lab — tín hiệu Day trade', { body: `${lastSig.d === 1 ? 'BUY STOP' : 'SELL STOP'} ${px(lastSig.e)} · SL ${px(lastSig.sl)} · TP ${px(lastSig.tp)}` }); } catch (e) { }
    }
  },
  notify() { try { Notification.requestPermission().then(p => { $('#dyNoti').textContent = p === 'granted' ? '🔔 Đã bật thông báo' : '🔕 Trình duyệt chặn thông báo'; }); } catch (e) { } },
  setOff(v) { Store.set('dayOff', v); this.paintLive(); this.calc(); },

  // ---------------------------------------------------------------- kiểm chứng 10 file "Trade For Beginer" (data/beg.js)
  vid10(G, c) {
    const F = G.fam || {}, L = window.LIQ ? window.LIQ.fam : {}, SU = G.setups || {};
    const fw = f => f ? `<td class="mono">${f.n_cfg.toLocaleString()}</td><td class="mono ${f.pct_pos >= 30 ? 'pos' : 'neg'}">${f.pct_pos}%</td><td class="mono ${c(f.wf.oos_exp)}">${fR(f.wf.oos_exp)} <span class="muted">(${f.wf.oos_n})</span></td>` : '<td>—</td><td>—</td><td>—</td>';
    const pf = G.pin_filters || [], pb = pf.find(x => x.filter === 'h1+bias'), p0 = pf.find(x => x.trend === 'h1');
    const bt = SU.B ? (SU.B.variants.find(v => v.chg === 'trend' && v.val === 'none') || {}) : {}, bc = SU.B ? (SU.B.variants.find(v => v.chg === 'conf' && v.val === 'close') || {}) : {};
    const V = [
      ['CRT — Candle Range Theory (H4 → M15)', 'Nến H4 quét đỉnh/đáy nến H4 trước rồi quay lại → M15 quét + đổi cấu trúc → vào ở BPR, TP đỉnh/đáy CRT', F.crt, `<b class="pos">DÙNG → Setup B.</b> Bản gốc thả lỏng (mọi giờ, không lọc) thua; thêm <b>CISD M15 + xu hướng D1&H1 + giờ NY + TP 3R</b> thì ${fR(SU.B ? SU.B.exp : 0)}/lệnh, phí ×2 vẫn ${fR(SU.B && SU.B.cost2 ? SU.B.cost2.exp : 0)}.`],
      ['Top-down D1 → H4 FVG → M15 (2 video)', 'D1 hướng về thanh khoản → chờ hồi về FVG H4 → M15 quét + MSS + FVG → lệnh chờ tại FVG, TP thanh khoản ngoài', F.fvg4, `<b class="pos">DÙNG → Setup C.</b> Họ có nhiều tổ hợp lãi nhất (${F.fvg4 ? F.fvg4.pct_pos : '—'}%). Bản tốt: IFVG M15 + limit tại FVG M15, lọc H1, TP 2.5R.`],
      ['"A+ setup" — đếm yếu tố hợp lưu', 'POI + nhịp hồi điều chỉnh + quét thanh khoản + MSS + FVG = A+', null, 'Đúng: setup C chính là chồng nhiều lớp (FVG H4 + quét + IFVG + limit tại FVG). Cùng vùng FVG H4 nhưng <b>vào ngay không chờ FVG M15</b> kém hơn (bảng "đổi 1 điều kiện" của C).'],
      ['Daily Bias Guide', 'Nến D1 quét đỉnh/đáy nến trước rồi đóng lại → hướng ngày mai; nến trong/quét 2 đầu → đứng ngoài', F.bias, `<b class="neg">KHÔNG dùng riêng.</b> Trade thẳng theo bias ≈ hòa vốn. Làm bộ lọc cho setup A: ${pb ? `${pb.n} lệnh, ${fR(pb.exp)}` : '—'} so với ${p0 ? `${p0.n} lệnh, ${fR(p0.exp)}` : '—'} → mất ~40% lệnh, lãi/lệnh gần như không đổi.`],
      ['Liquidity Delivery Model ("setup hoàn hảo 90%")', 'Đỉnh/đáy phiên Á dưới FVG M15 chưa lấp → London quét + chạm FVG → IFVG M1 / Breaker M5 → vào, TP 2.5–3R', F.asia, `<b class="neg">KHÔNG dùng.</b> Quét phiên Á + xác nhận M5/M15 đa số thua; thêm điều kiện "chạm FVG M15" còn tệ hơn (TB −0.14R, mẫu rất ít). Không có dữ liệu M1 để thử đúng bản gốc. "90%" là quảng cáo.`],
      ['Lớp xác nhận thứ 2: VSR, CISD, quét kép', 'Sau quét tại POI: chờ hồi chữ V, CISD (đóng qua giá mở chuỗi nến đẩy) hoặc quét 2 đầu range', null, `<b class="pos">CISD hữu ích</b> — là xác nhận của setup B. Cùng luật B mà chỉ cần "đóng lại vào range" (không CISD): ${fR(bc.exp || 0)}/lệnh so với ${fR(SU.B ? SU.B.exp : 0)}.`],
      ['Swing Failure Pattern — "bí mật cú quét"', 'Cú quét hợp lệ = râu vượt swing nhưng đóng nến quay lại', L.sfp_both, '<b class="neg">Không dùng riêng</b> (đã test ở đợt trước, walk-forward ≤ 0). Ý đúng "quét rồi đóng lại" đã nằm trong setup A và B.'],
      ['R.Z.Y — Bollinger Bands "đơn giản đến nhàm chán"', 'Sau lực đẩy mạnh: nhịp hồi (trendline nhỏ) chạm dải dưới/giữa Bollinger → nến đảo chiều → vào thuận xu hướng, TP = biên độ đối xứng', F.bb, `<b class="neg">BỎ.</b> Đã thử nến chạm dải ngoài rồi đóng lại thuận hướng EMA21 (M5/M15/H1, TP dải giữa/dải đối diện/1–3R): chỉ ${F.bb ? F.bb.pct_pos : '—'}% tổ hợp có lãi, walk-forward ${F.bb ? fR(F.bb.wf.oos_exp) : '—'}. Phần "đo biên độ đối xứng" mang tính vẽ tay, không có quy tắc rõ để kiểm chứng.`],
      ['Video "AI BOT" BTCUSD', 'Quay màn hình lệnh BTC + "đang thua thì vào nhóm Telegram để gỡ"', null, '<b class="neg">Không có phương pháp.</b> Dấu hiệu lừa đảo kinh điển (bot "thần thánh", nhóm "gỡ lỗ"). Tuyệt đối không nạp tiền/không đưa tài khoản.'],
      ['Ảnh JPG — link nhóm Zalo', 'Trang link mời vào nhóm cộng đồng của kênh', null, 'Không phải nội dung giao dịch. Nếu tham gia nhóm: không theo "kèo" ai gọi, không chuyển tiền cho người lạ.'],
    ];
    const rows = V.map(v => `<tr><td><b>${v[0]}</b><div class="muted" style="font-size:12px">${v[1]}</div></td>${fw(v[2])}<td style="font-size:13px">${v[3]}</td></tr>`).join('');
    return `<h2>6B. Kiểm chứng 10 file mới (thư mục "Trade For Beginer")</h2>
    <div class="card"><p style="margin:0 0 8px">Đã mô phỏng thêm <b>${G.n_combos.toLocaleString()} tổ hợp</b> (${G.n_trades_total.toLocaleString()} lệnh) trên tick Exness XAUUSDm 2021–2026, cùng chi phí như trên. Mỗi mô hình được thử nhiều cách hiểu (khung M5/M15, kiểu xác nhận close/CISD/MSS/IFVG, vào ngay hay limit tại FVG, R:R 1–3 hoặc mục tiêu của video, lọc xu hướng, phiên).</p>
      <div class="tblwrap"><table class="tbl"><tr><th>Video / ý tưởng</th><th>Tổ hợp</th><th>% có lãi</th><th>Walk-forward</th><th>Kết luận</th></tr>${rows}</table></div>
      <div class="note" style="font-size:13px"><b>Rút ra:</b> 2 mô hình mới qua được kiểm chứng đều có chung công thức với setup A: <b>vùng thanh khoản/POI khung lớn (H1/H4)</b> + <b>xác nhận đảo chiều khung nhỏ</b> + <b>thuận xu hướng</b> + <b>R:R ≥ 2.5</b>. Mọi mô hình "đảo chiều ngược xu hướng" (Bollinger, Daily Bias, quét phiên Á) đều thua sau phí.</div></div>`;
  },

  // ---------------------------------------------------------------- máy tính lot
  calc() {
    const bal = +($('#dyBal') || {}).value || 0, risk = +($('#dyRisk') || {}).value || 1, sl = +($('#dySL') || {}).value || 3.1, out = $('#dyLot'); if (!out) return;
    Store.set('dyCalc', { bal, risk, sl });
    const usd = bal * risk / 100, std = usd / (sl * 100), cent = usd / sl;
    out.innerHTML = `Rủi ro ${f2(usd)}$ / lệnh → <b>Standard:</b> ${std >= 0.01 ? `<b>${(Math.floor(std * 100) / 100).toFixed(2)} lot</b>` : `<span class="neg">cần ${std.toFixed(4)} lot &lt; 0.01 tối thiểu → 0.01 lot = rủi ro ${(sl / bal * 100).toFixed(1)}% (QUÁ LỚN)</span>`} · <b>Standard Cent:</b> <b>${(Math.floor(cent * 100) / 100).toFixed(2)} lot</b> (1 lot cent = 1$ mỗi 1$ giá chạy)`;
  },

  // ---------------------------------------------------------------- trang
  render() {
    const el = $('#dyOut'); if (!el) return;
    const L = window.LIQ; if (!L || !L.pin) { el.innerHTML = '<div class="note bad">Chưa có dữ liệu backtest (data/liq.js).</div>'; return; }
    const P = L.pin, F = L.fam, c = this.cls, wf = F.pivot_M5 ? F.pivot_M5.wf : null;
    const yrs = Object.entries(P.ys).map(([y, v]) => `<span class="pill ${v[1] > 0 ? 'up' : 'down'}">${y}: ${v[0]} lệnh, ${v[1] >= 0 ? '+' : ''}${v[1]}R</span>`).join(' ');
    const RRN = { 1: '1 : 1', 1.5: '1 : 1.5', 2: '1 : 2', 3: '1 : 3', opp: 'TP = swing H1 đối diện (TB ≈ 1 : 3)' };
    const best = P.rr_table.reduce((a, b) => b.exp > a.exp ? b : a, P.rr_table[0]);
    const rrRows = P.rr_table.map(r => `<tr${r.rr === best.rr ? ' style="background:rgba(232,184,74,.08)"' : ''}><td><b>${RRN[r.rr] || r.rr}</b></td><td class="mono">${r.n}</td><td class="mono"><b>${r.wr}%</b></td><td class="mono">${r.avgw ? '+' + r.avgw + 'R' : '—'}</td><td class="mono ${c(r.exp)}"><b>${fR(r.exp)}</b></td><td class="mono">${r.tot >= 0 ? '+' : ''}${r.tot}R</td><td class="mono">${r.pos_years}/6</td><td class="mono">${r.ms}</td><td class="mono">${r.dd}R</td></tr>`).join('');
    const VID = [
      ['Sneaky Pivot — đảo chiều tại biên', 'Đỉnh/đáy ngày trước (mốc 20h30 VN) + đỉnh/đáy ngoài biên, mô hình 3 nến M15, TP biên đối diện, ưu tiên lúc sideway', 'pivot_pd_both', 'Bản gốc (mức ngày trước) <b>không ổn định</b>. Nhưng <b>mô hình 3 nến</b> đặt tại <b>swing H1</b> + thuận xu hướng H1 + phiên NY = <b>phương pháp tốt nhất</b> (xem trên).'],
      ['Fabio Valentini — CVD + Volume Profile', 'Xu hướng → vùng volume cao → phân kỳ CVD → nến nhấn chìm vào lệnh, RR 1.2–2', 'cvd_both', 'Vàng giao ngay không có khối lượng thật (chỉ tick volume) → CVD chỉ ước lượng. Lọc CVD không cải thiện kết quả. <b>Không dùng làm tín hiệu chính.</b>'],
      ['ICT cơ bản — đặt lệnh trước khi giá chạy', 'Phá đỉnh/đáy gần nhất (BOS) → lệnh chờ tại Order Block, SL dưới OB', 'ob_both', `<b>Tệ nhất trên M5/M15</b>: 0–1% tổ hợp có lãi — lệnh chờ ở OB bị "quét" liên tục. Thử thêm khung H1: ${F.ob_H1 ? F.ob_H1.pct_pos + '% tổ hợp có lãi, walk-forward ' + fR(F.ob_H1.wf.oos_exp) : 'không khá hơn'} → không có lợi thế. <b>Bỏ.</b>`],
      ['Swing Failure Pattern — quét thanh khoản', 'Giá vượt đỉnh/đáy swing rồi đóng nến quay lại → vào ngược', 'sfp_both', 'SFP vào ngay khi đóng nến: âm sau phí. Cần thêm <b>nến xác nhận</b> (= mô hình 3 nến) và <b>đúng xu hướng</b> mới có lãi.'],
      ['Day Trading 4 bước — thanh khoản → order flow → entry → setup', 'Quét đỉnh/đáy khung lớn → MSS khung nhỏ → vào ở OB/FVG, TP thanh khoản đối diện', 'mss_both', 'Ý tưởng đúng (TP ở thanh khoản đối diện cho kết quả tốt nhất), nhưng vào bằng MSS trên M5/M15 vẫn âm. Phần "TP = thanh khoản đối diện" được giữ trong phương pháp.'],
    ];
    const vrows = VID.map(v => { const f = F[v[2]]; return `<tr><td><b>${v[0]}</b><div class="muted" style="font-size:12px">${v[1]}</div></td><td class="mono">${f ? f.n_cfg.toLocaleString() : '—'}</td><td class="mono ${f && f.pct_pos >= 30 ? 'pos' : 'neg'}">${f ? f.pct_pos + '%' : '—'}</td><td class="mono ${f ? c(f.wf.oos_exp) : ''}">${f ? fR(f.wf.oos_exp) + ' <span class="muted">(' + f.wf.oos_n + ')</span>' : '—'}</td><td style="font-size:13px">${v[3]}</td></tr>`; }).join('');
    const VN_ = { tf: 'Khung vào lệnh', lv: 'Mức thanh khoản', ent: 'Nến 2 nhỏ', trend: 'Bộ lọc xu hướng', sess: 'Giờ giao dịch', hold: 'Giữ tối đa' };
    const VV = { M15: 'M15 (thay M5)', pd: 'Đỉnh/đáy ngày trước (17h NY)', pdny: 'Đỉnh/đáy ngày trước (20h30 VN)', h4: 'Swing H4', 's0.8': '≤ 0.8 thân nến 1 (nới)', none: 'Không lọc xu hướng', d1: 'Chỉ theo D1', d1h1: 'D1 và H1 cùng hướng', fade: 'Ngược xu hướng D1', range: 'Chỉ khi D1 đi ngang', all: 'Cả ngày', asia: 'Phiên Á 7–14h', ldn: 'London 14–19h', ldnny: 'London + NY 14–24h', swing: '72 giờ' };
    const varRows = P.variants.filter(v => v.chg !== 'hold').map(v => `<tr><td>${VN_[v.chg]}</td><td>${VV[v.val] || v.val}</td><td class="mono">${v.n}</td><td class="mono">${v.wr}%</td><td class="mono ${c(v.exp)}"><b>${fR(v.exp)}</b></td><td class="mono">${v.pos_years}/6</td><td class="mono">${v.dd}R</td></tr>`).join('');
    const bh = P.by_hour_all || {}, mx = Math.max(1, ...Object.values(bh).map(v => Math.abs(v[1])));
    const hours = Array.from({ length: 24 }, (_, h) => { const v = bh[h] || [0, 0, 0], w = Math.abs(v[1]) / mx * 100, on = h >= 19; return `<div style="display:flex;align-items:center;gap:8px;font-size:12px;${on ? 'font-weight:600' : ''}"><span class="mono" style="width:34px">${String(h).padStart(2, '0')}h</span><div style="flex:1;height:12px;position:relative"><div style="position:absolute;${v[1] >= 0 ? 'left:50%' : 'right:50%'};width:${w / 2}%;height:100%;background:${v[1] >= 0 ? 'var(--up)' : 'var(--down)'};opacity:${on ? 1 : .45};border-radius:2px"></div><div style="position:absolute;left:50%;top:-2px;bottom:-2px;border-left:1px solid var(--line)"></div></div><span class="mono ${c(v[1] / Math.max(1, v[0]))}" style="width:110px;text-align:right">${v[0] ? (v[1] >= 0 ? '+' : '') + v[1].toFixed(1) + 'R · ' + v[0] + ' lệnh' : ''}</span></div>`; }).join('');
    const cc = Store.get('dyCalc', { bal: 57, risk: 1, sl: P.risk_usd });
    const G = window.BEG || null, SU = G ? G.setups || {} : {}, PF = G ? G.portfolio : null;
    const rrTbl = (S, oppName) => { if (!S || !S.rr_table) return ''; const bb = S.rr_table.reduce((a, b) => b.exp > a.exp ? b : a, S.rr_table[0]);
      return `<div class="tblwrap"><table class="tbl"><tr><th>R:R</th><th>Lệnh</th><th>Thắng</th><th>TB/lệnh</th><th>Tổng</th><th>Năm lãi</th><th>Thua liền</th><th>Sụt giảm</th></tr>${S.rr_table.map(r => `<tr${r.rr === S.rr ? ' style="background:rgba(232,184,74,.08)"' : ''}><td><b>${r.rr === 'opp' ? oppName : '1 : ' + r.rr}</b>${r.rr === S.rr ? ' ✔' : ''}</td><td class="mono">${r.n}</td><td class="mono"><b>${r.wr}%</b></td><td class="mono ${c(r.exp)}"><b>${fR(r.exp)}</b></td><td class="mono">${r.tot >= 0 ? '+' : ''}${r.tot}R</td><td class="mono">${r.pos_years}/6</td><td class="mono">${r.ms}</td><td class="mono">${r.dd}R</td></tr>`).join('')}</table></div><p class="muted" style="font-size:12px;margin:4px 0 0">✔ = mức đang dùng. Lợi nhuận/lệnh cao nhất ở ${bb.rr === 'opp' ? oppName : '1:' + bb.rr} (${fR(bb.exp)}).</p>`; };
    const VNV = { none: 'Không lọc xu hướng', d1: 'Chỉ D1', h1: 'Chỉ H1', d1h1: 'D1 + H1', bias: 'Daily Bias (video)', biash4: 'H4 Bias', all: 'Cả ngày', asia: 'Phiên Á 7–14h', ldn: 'London 14–19h', ny: 'New York 19–24h', ldnny: 'London + NY 14–24h', close: 'đóng lại vào range', cisd: 'CISD', mss: 'MSS', ifvg: 'IFVG (vào ngay)', 'cisd/fvg': 'CISD → limit FVG', 'ifvg/fvg': 'IFVG → limit FVG', M5: 'M5', M15: 'M15', H1: 'Range = nến H1' };
    const VNC = { trend: 'Xu hướng', sess: 'Giờ', conf: 'Xác nhận', tf: 'Khung vào', htf: 'Khung range' };
    const varTbl = S => S && S.variants ? `<div class="tblwrap"><table class="tbl"><tr><th>Đổi</th><th>Thành</th><th>Lệnh</th><th>Thắng</th><th>TB/lệnh</th><th>Năm lãi</th></tr><tr style="background:rgba(232,184,74,.08)"><td colspan="2"><b>Luật đang dùng</b></td><td class="mono">${S.n}</td><td class="mono">${S.wr}%</td><td class="mono pos"><b>${fR(S.exp)}</b></td><td class="mono">${S.pos_years}/6</td></tr>${S.variants.map(v => `<tr><td>${VNC[v.chg] || v.chg}</td><td>${VNV[v.val] || v.val}</td><td class="mono">${v.n}</td><td class="mono">${v.wr}%</td><td class="mono ${c(v.exp)}">${fR(v.exp)}</td><td class="mono">${v.pos_years}/6</td></tr>`).join('')}</table></div>` : '';
    const suRow = (k, name, idea, when) => { const S = SU[k]; if (!S) return ''; return `<tr><td><b>${k}</b></td><td><b>${name}</b><div class="muted" style="font-size:12px">${idea}</div></td><td>${when}</td><td class="mono">${S.n}</td><td class="mono">${S.wr}%</td><td class="mono ${c(S.exp)}"><b>${fR(S.exp)}</b></td><td class="mono">${S.pos_years}/6</td><td class="mono ${S.cost2 ? c(S.cost2.exp) : ''}">${S.cost2 ? fR(S.cost2.exp) : '—'}</td><td class="mono ${S.wf ? c(S.wf.oos_exp) : ''}">${S.wf ? fR(S.wf.oos_exp) + ' <span class="muted">(' + S.wf.oos_n + ')</span>' : (wf ? fR(wf.oos_exp) + ' <span class="muted">(' + wf.oos_n + ')</span>' : '—')}</td><td class="mono">${S.risk_usd}$</td></tr>`; };
    const pfYears = PF ? Object.entries(PF.ys).map(([y, v]) => `<span class="pill ${v[1] > 0 ? 'up' : 'down'}">${y}: ${v[0]} lệnh, ${v[1] >= 0 ? '+' : ''}${v[1]}R</span>`).join(' ') : '';
    el.innerHTML = `
    ${G ? `<div class="card" style="margin-bottom:12px"><h3 style="margin:0 0 6px">Hệ thống 3 setup (cập nhật ${G.updated}) — dùng chung 1 tài khoản</h3>
      <div class="tblwrap"><table class="tbl"><tr><th></th><th>Setup</th><th>Khi nào</th><th>Lệnh 6 năm</th><th>Thắng</th><th>TB/lệnh</th><th>Năm lãi</th><th>Phí ×2</th><th>Walk-forward</th><th>SL trung vị</th></tr>
        ${suRow('A', 'Sneaky Pivot M5 tại swing H1', '5 video đợt trước · mô hình 3 nến, lệnh STOP', '19–24h')}
        ${suRow('B', 'CRT H4 + CISD M15', 'video CRT · nến H4 quét range nến H4 trước, M15 đóng qua CISD', '19–24h')}
        ${suRow('C', 'FVG H4 + IFVG M15 → limit tại FVG', 'video top-down / A+ setup · hồi về FVG H4, M15 đảo IFVG', 'mọi giờ (nhiều nhất 6–14h)')}
        ${PF ? `<tr style="background:rgba(232,184,74,.10)"><td></td><td colspan="2"><b>Cả 3 setup cùng lúc</b> <span class="muted">(tối đa ${PF.max_open} lệnh mở song song)</span></td><td class="mono"><b>${PF.n}</b> <span class="muted">≈${PF.per_month}/tháng</span></td><td class="mono">${PF.wr}%</td><td class="mono pos"><b>${fR(PF.exp)}</b></td><td class="mono"><b>${PF.pos_years}/6</b></td><td colspan="3" class="mono">tổng +${PF.tot}R · sụt giảm tối đa ${PF.dd}R · thua liền ${PF.ms}</td></tr>` : ''}
      </table></div><div style="margin-top:6px">${pfYears}</div>
      <p class="muted" style="font-size:12px;margin:6px 0 0">3 setup gần như không trùng nhau (B trùng A ~8% lệnh, C không trùng). Mỗi setup chỉ 1 lệnh/lúc. Rủi ro gợi ý: 0.5%/lệnh khi chạy cả 3 (2 lệnh cùng mở = 1%).</p></div>` : ''}
    <h3 style="margin:4px 0 8px">Setup A — Sneaky Pivot M5 (chi tiết)</h3>

    <div class="grid g4">
      <div class="card kpi"><div class="l">Kết quả 2021–2026 (tick Exness, đã trừ spread + trượt giá + swap)</div><div class="v pos">${fR(P.exp)}</div><div class="l">mỗi lệnh · ${P.n} lệnh · thắng ${P.wr}% · tổng ${P.tot >= 0 ? '+' : ''}${P.tot}R</div></div>
      <div class="card kpi"><div class="l">Walk-forward (chọn bằng dữ liệu cũ, thử năm sau)</div><div class="v ${wf ? c(wf.oos_exp) : ''}">${wf ? fR(wf.oos_exp) : '—'}</div><div class="l">${wf ? wf.oos_n + ' lệnh 2023–2026 chưa từng dùng để chọn' : ''}</div></div>
      <div class="card kpi"><div class="l">Phí gấp đôi (spread +0.1$, trượt 0.15$)</div><div class="v ${P.cost2 ? c(P.cost2.exp) : ''}">${P.cost2 ? fR(P.cost2.exp) : '—'}</div><div class="l">vẫn có lãi → không phụ thuộc phí thấp</div></div>
      <div class="card kpi"><div class="l">SL trung vị · thời gian giữ lệnh trung vị</div><div class="v">${P.risk_usd}$</div><div class="l">≈ ${Math.round(P.risk_usd * 10)} pip · giữ ${P.hold_med_h} giờ · thua liền tối đa ${P.ms}</div></div>
    </div>
    <div style="margin-top:8px">${yrs}</div>

    <h2>1. Máy quét tín hiệu trực tiếp</h2>
    <div class="card">
      <div class="row" style="gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:10px">
        <button class="btn pri sm" onclick="Day.scan()">🔄 Quét ngay</button>
        <button class="btn sm" id="dyNoti" onclick="Day.notify()">🔔 Bật thông báo khi có tín hiệu</button>
        <label class="muted" style="font-size:12.5px">Giá XAUUSD trên sàn của bạn lúc này (để bù chênh lệch): <input type="number" step="0.01" style="width:110px" value="${Store.get('dayOff', '') || ''}" onchange="Day.setOff(this.value)"></label>
      </div>
      <h4 style="margin:0 0 6px">Setup A — Sneaky Pivot M5</h4>
      <div id="dyLive"><div class="muted">Bấm "Quét ngay"…</div></div>
      <h4 style="margin:16px 0 6px;border-top:1px solid var(--line);padding-top:12px">Setup B (CRT) và Setup C (FVG H4)</h4>
      <div id="dyLive2"><div class="muted">Đang chờ dữ liệu M15…</div></div>
    </div>

    <h2>2. Luật giao dịch (bắt buộc đủ cả 5 điều kiện)</h2>
    <div class="grid g2">
      <div class="card"><ol style="margin:0;padding-left:20px;line-height:1.85">
        <li><b>Hướng (H1):</b> nến H1 vừa đóng nằm <b>trên EMA21</b> và EMA21 cao hơn 3 nến trước → <b>chỉ MUA</b>. Dưới EMA21 và EMA21 dốc xuống → <b>chỉ BÁN</b>. Lẫn lộn → <b>không giao dịch</b>.</li>
        <li><b>Mức thanh khoản (H1):</b> đánh dấu <b>đỉnh/đáy swing H1</b> gần nhất (fractal 3 nến mỗi bên: cao/thấp hơn 3 nến trái và 3 nến phải). MUA chờ ở <b>đáy swing H1</b>; BÁN chờ ở <b>đỉnh swing H1</b>.</li>
        <li><b>Giờ:</b> chỉ khi nến tín hiệu đóng trong <b>19:00–24:00 giờ VN</b> (phiên New York).</li>
        <li><b>Mô hình 3 nến M5 (Sneaky Pivot):</b> <br>• <b>Nến 1</b> giảm (MUA) / tăng (BÁN) và nến 1 hoặc nến 2 <b>chạm/xuyên qua mức swing H1</b>. <br>• <b>Nến 2</b> thân ≤ <b>½ thân nến 1</b>, là nến ngược màu hoặc doji, còn râu phía trên (MUA) / dưới (BÁN). <br>• <b>Nến 3</b>: đặt <b>BUY STOP tại đỉnh nến 2</b> (SELL STOP tại đáy nến 2). Chỉ hiệu lực trong nến 3 — giá không phá qua thì <b>hủy</b>.</li>
        <li><b>Còn chỗ chạy:</b> khoảng cách tới swing H1 đối diện ≥ 1 lần SL. Không đủ → bỏ.</li>
      </ol></div>
      <div class="card"><h4 style="margin-top:0">Quản lý lệnh</h4><ul style="margin:0;padding-left:20px;line-height:1.85">
        <li><b>SL</b> = đáy thấp nhất của nến 1–2 − 0.1×ATR(14) M5 (BÁN: đỉnh cao nhất + 0.1×ATR). Nếu SL gần hơn <b>0.5×ATR M5</b> → nới ra đúng 0.5×ATR. Trung vị ≈ ${P.risk_usd}$.</li>
        <li><b>TP</b> = <b>swing H1 đối diện</b> (lệnh MUA: đỉnh swing H1 gần nhất), tối đa 5R. Thắng trung bình ≈ +${P.rr_table.find(r => r.rr === 'opp')?.avgw || 3}R.</li>
        <li><b>Không dời SL về hòa vốn, không chốt tay sớm</b> — phần lớn lợi nhuận đến từ các lệnh chạy hết tới TP.</li>
        <li>Đóng lệnh nếu sau <b>24 giờ</b> chưa chạm SL/TP (hiếm, trung vị chỉ giữ ${P.hold_med_h} giờ).</li>
        <li>Mỗi lúc <b>chỉ 1 lệnh</b>. Lệnh đang mở thì bỏ qua tín hiệu mới.</li>
        <li><b>Tin đỏ USD</b> (CPI, NFP, FOMC…): không vào lệnh trong 15 phút trước và sau giờ ra tin (xem lịch ở trang Kế hoạch tuần). <span class="muted">(quy tắc an toàn, chưa backtest)</span></li>
      </ul></div>
    </div>

    ${G ? `<h2>2B. Luật Setup B — CRT H4 + CISD M15 <span class="muted" style="font-size:14px">(video "Cách giao dịch với chiến lược CRT")</span></h2>
    <div class="grid g2">
      <div class="card"><ol style="margin:0;padding-left:20px;line-height:1.85">
        <li><b>Hướng:</b> D1 tăng (giá đóng trên EMA50 D1 và EMA50 cao hơn 5 ngày trước) <b>và</b> H1 tăng (như setup A) → <b>chỉ MUA</b>. Cả hai giảm → <b>chỉ BÁN</b>. Lệch nhau → bỏ. <span class="muted">(bỏ lọc D1+H1 → ${fR((SU.B.variants.find(v => v.chg === 'trend' && v.val === 'none') || {}).exp || 0)}/lệnh)</span></li>
        <li><b>Range CRT:</b> đỉnh và đáy của <b>nến H4 vừa đóng</b> (nến H4 tính theo MT5: 05h, 09h, 13h, 17h, 21h, 01h giờ VN mùa đông; sớm 1 tiếng mùa hè).</li>
        <li><b>Quét:</b> trong lúc nến H4 kế tiếp đang chạy, giá M15 thủng <b>đáy range</b> (để MUA) / vượt <b>đỉnh range</b> (để BÁN). Mỗi phía chỉ tính <b>lần quét đầu tiên</b> trong nến H4 đó.</li>
        <li><b>CISD trên M15</b> (trong vòng 8 nến M15 sau khi quét): tìm chuỗi nến giảm liên tiếp đẩy giá xuống đáy quét → khi một nến M15 <b>đóng cửa trên giá mở của nến giảm đầu tiên</b> trong chuỗi đó → <b>MUA ngay</b> khi nến đóng. (BÁN: ngược lại, đóng dưới giá mở của nến tăng đầu chuỗi.)</li>
        <li><b>Giờ:</b> nến xác nhận đóng trong <b>19:00–24:00</b> giờ VN.</li>
      </ol></div>
      <div class="card"><h4 style="margin-top:0">Quản lý lệnh</h4><ul style="margin:0;padding-left:20px;line-height:1.85">
        <li><b>SL</b> = đáy thấp nhất của cú quét − 0.1×ATR(14) M15 (tối thiểu 0.5×ATR M15). Trung vị ≈ <b>${SU.B.risk_usd}$</b> (lớn hơn setup A → lot nhỏ hơn).</li>
        <li><b>TP = 3R</b> cố định. Video chốt ở đỉnh range CRT nhưng thường chưa tới 1R → backtest cho thấy TP 3R tốt hơn hẳn (bảng mục 4).</li>
        <li>Giữ tối đa 24h (trung vị ${SU.B.hold_med_h} giờ). Không dời SL, không chốt sớm.</li>
        <li>Kết quả: ${SU.B.n} lệnh, thắng ${SU.B.wr}%, ${fR(SU.B.exp)}/lệnh, ${SU.B.pos_years}/6 năm lãi (lỗ năm 2021). Lệnh MUA ${fR(SU.B.long)}, BÁN ${fR(SU.B.short)}.</li>
        <li class="muted">Video vào lệnh ở vùng BPR (FVG chồng IFVG). Thử "CISD → chờ limit tại FVG M15": ${fR((SU.B.variants.find(v => v.val === 'cisd/fvg') || {}).exp || 0)}/lệnh với chỉ ${(SU.B.variants.find(v => v.val === 'cisd/fvg') || {}).n || 0} lệnh → kém hơn, nên vào ngay khi nến CISD đóng.</li>
      </ul></div>
    </div>

    <h2>2C. Luật Setup C — FVG H4 + IFVG M15 → limit tại FVG <span class="muted" style="font-size:14px">(video top-down D1→H4→M15, "A+ setup")</span></h2>
    <div class="grid g2">
      <div class="card"><ol style="margin:0;padding-left:20px;line-height:1.85">
        <li><b>Hướng H1</b> như setup A (giá vs EMA21 H1 dốc). Chỉ MUA khi H1 tăng, chỉ BÁN khi H1 giảm.</li>
        <li><b>POI = FVG H4 mới nhất còn hiệu lực:</b> FVG tăng = đáy nến H4 thứ 3 cao hơn đỉnh nến H4 thứ 1, khoảng trống ≥ 0.1×ATR H4. Hết hiệu lực khi nến M15 <b>đóng xuyên qua cạnh kia</b> của FVG hoặc sau 12 nến H4 (2 ngày).</li>
        <li><b>Giá hồi vào FVG H4</b> (MUA: giá chạm mép trên FVG tăng). Theo dõi tối đa 24 nến M15 (6 giờ).</li>
        <li><b>IFVG M15:</b> trong nhịp giảm vào vùng có một <b>FVG giảm M15</b>; khi nến M15 <b>đóng trên mép trên</b> của FVG giảm đó (FVG bị đảo chiều) → xác nhận.</li>
        <li><b>Điểm vào:</b> đặt <b>BUY LIMIT tại mép trên của FVG tăng M15</b> gần nhất vừa tạo ra trong nhịp bật lên (≤8 nến). Không có FVG như vậy → bỏ. Lệnh chờ <b>12 nến M15 (3 giờ)</b>; giá chạm TP trước khi khớp → hủy.</li>
      </ol></div>
      <div class="card"><h4 style="margin-top:0">Quản lý lệnh</h4><ul style="margin:0;padding-left:20px;line-height:1.85">
        <li><b>SL</b> = đáy thấp nhất của nhịp hồi vào FVG H4 − 0.1×ATR M15 (tối thiểu 0.5×ATR). Trung vị ≈ <b>${SU.C.risk_usd}$</b>.</li>
        <li><b>TP = 2.5R</b>. Bảng mục 4: mọi mức 1.5R–3R đều có lãi tương đương → mô hình không phụ thuộc 1 con số "may mắn".</li>
        <li>Chạy <b>mọi giờ</b> nhưng phần lớn tín hiệu rơi vào <b>06:00–14:00 VN</b> (phiên Á) — khung giờ bạn rảnh buổi sáng. Giữ trung vị ${SU.C.hold_med_h} giờ.</li>
        <li>Kết quả: ${SU.C.n} lệnh, thắng ${SU.C.wr}%, ${fR(SU.C.exp)}/lệnh, ${SU.C.pos_years}/6 năm lãi. MUA ${fR(SU.C.long)}, BÁN ${fR(SU.C.short)} — cả hai chiều đều lãi.</li>
        <li class="neg"><b>Chỉ dùng M15.</b> Cùng luật trên M5 thì thua (${fR((SU.C.variants.find(v => v.chg === 'tf') || {}).exp || 0)}/lệnh).</li>
      </ul></div>
    </div>` : ''}

    <h2>3. Lộ trình mỗi ngày (giờ Việt Nam)</h2>
    <div class="card"><div class="tblwrap"><table class="tbl">
      <tr><th style="width:120px">Giờ</th><th>Việc cần làm</th></tr>
      <tr><td class="mono">09:00–10:00</td><td>Mở <a href="#week">Kế hoạch tuần & ngày</a>: xem xu hướng D1, lịch tin đỏ trong ngày. Ghi ra giấy: hôm nay ưu tiên MUA hay BÁN, giờ nào có tin.</td></tr>
      <tr><td class="mono">06:00–14:00</td><td><b>Setup C (nếu rảnh).</b> Mở trang này hoặc chart H4: có <b>FVG H4</b> đúng hướng H1 không? Nếu giá đang hồi vào FVG → mở M15 chờ IFVG rồi đặt BUY/SELL LIMIT. Không rảnh thì bỏ qua — trang tự báo khi có tín hiệu (bật thông báo).</td></tr>
      <tr><td class="mono">17:30–18:30</td><td>Mở chart <b>H1</b>: kẻ ngang <b>đỉnh swing H1</b> và <b>đáy swing H1</b> gần nhất, thêm EMA21. Xác định hướng H1. Đặt cảnh báo giá (alert) ở 2 mức swing trên MT5/TradingView.</td></tr>
      <tr><td class="mono">19:00–24:00</td><td><b>Cửa sổ vào lệnh A + B.</b> Đầu mỗi nến H4 (21h, 01h mùa đông) ghi đỉnh/đáy nến H4 vừa đóng = range CRT cho setup B. Chỉ mở chart <b>M5</b> khi giá tới gần mức swing H1 đúng hướng (alert kêu, hoặc trang này báo). Chờ đủ mô hình 3 nến → đặt lệnh STOP + SL + TP ngay một lần. 19:30/20:30 thường có tin Mỹ → tránh 15 phút quanh tin đỏ.</td></tr>
      <tr><td class="mono">Sau khi vào lệnh</td><td>Không ngồi nhìn. Lệnh tự chạm SL/TP (trung vị ${P.hold_med_h} giờ). Ghi nhật ký: ảnh chụp 3 nến, lý do, kết quả.</td></tr>
      <tr><td class="mono">24:00</td><td>Không vào lệnh mới. Lệnh đang mở để SL/TP tự xử lý (tối đa 24h).</td></tr>
      <tr><td class="mono">Cuối tuần</td><td>Tổng kết: số lệnh, tỷ lệ thắng, R. So với backtest (≈ ${P.wr}% thắng, ${fR(P.exp)}/lệnh). Thua 9 lệnh liền vẫn nằm trong thống kê — không đổi luật giữa chừng.</td></tr>
    </table></div>
    <div class="note warn" style="font-size:13px">Tần suất thấp: <b>khoảng ${Math.round(P.n / 6)} lệnh/năm (~2 lệnh/tháng)</b>. Đây là cái giá của việc chỉ giữ những setup có lợi thế thật. Muốn nhiều lệnh hơn bằng cách nới điều kiện đều làm kết quả xấu đi (bảng mục 5). Có thể kết hợp với <a href="#method">phương pháp swing H1</a> đang dùng (khác thời điểm, ít trùng nhau).</div></div>

    <h2>4. R:R tối ưu và win rate — cùng luật, chỉ đổi TP</h2>
    <div class="card"><div class="tblwrap"><table class="tbl"><tr><th>Tỷ lệ R:R</th><th>Lệnh</th><th>Tỷ lệ thắng</th><th>Thắng TB</th><th>TB/lệnh</th><th>Tổng 6 năm</th><th>Năm có lãi</th><th>Thua liền</th><th>Sụt giảm</th></tr>${rrRows}</table></div>
      <div class="grid g2" style="margin-top:10px">
        <div class="note ok" style="margin:0;font-size:13.5px"><b>R:R tối ưu = TP ở swing H1 đối diện</b> (trung bình ≈ 1:3): lợi nhuận/lệnh cao nhất ${fR(best.exp)}, sụt giảm thấp. Nếu muốn <b>thắng nhiều hơn để dễ giữ tâm lý</b>: <b>1:2</b> (thắng ~${(P.rr_table.find(r => r.rr === 2) || {}).wr}%) vẫn tốt. Không nên dùng 1:1 — thắng ${(P.rr_table.find(r => r.rr === 1) || {}).wr}% nhưng lợi nhuận gần như bị phí ăn hết.</div>
        <div class="note warn" style="margin:0;font-size:13.5px"><b>Về "win rate cao nhất":</b> trong ${L.n_combos.toLocaleString()} tổ hợp đã thử, tổ hợp <b>có lãi</b> có tỷ lệ thắng cao nhất chỉ ≈ ${L.best_wr_profitable[0].wr}% (chính là luật này với TP 1R). Win rate cao và R:R cao luôn đánh đổi nhau — mục tiêu đúng là <b>lợi nhuận trung bình mỗi lệnh</b>, không phải % thắng. Ai hứa "win rate 80–90% với R:R 1:3" trên M5 là không thực tế.</div>
      </div></div>

    ${G ? `<div class="grid g2" style="margin-top:12px">
      <div class="card"><h4 style="margin-top:0">Setup B — CRT: R:R</h4>${rrTbl(SU.B, 'TP = đỉnh/đáy range CRT (video)')}</div>
      <div class="card"><h4 style="margin-top:0">Setup C — FVG H4: R:R</h4>${rrTbl(SU.C, 'TP = đỉnh/đáy ngày trước')}</div>
    </div>` : ''}

    <h2>5. Vì sao chọn đúng các điều kiện này — đổi 1 điều kiện thì sao?</h2>
    <div class="grid g2">
      <div class="card"><div class="tblwrap"><table class="tbl"><tr><th>Đổi</th><th>Thành</th><th>Lệnh</th><th>Thắng</th><th>TB/lệnh</th><th>Năm lãi</th><th>Sụt giảm</th></tr>
        <tr style="background:rgba(232,184,74,.08)"><td colspan="2"><b>Luật đang dùng</b></td><td class="mono">${P.n}</td><td class="mono">${P.wr}%</td><td class="mono pos"><b>${fR(P.exp)}</b></td><td class="mono">${P.pos_years}/6</td><td class="mono">${P.dd}R</td></tr>${varRows}</table></div>
        <p class="muted" style="font-size:12px;margin:6px 0 0">Bộ lọc xu hướng H1 và giờ New York là 2 điều kiện quan trọng nhất: bỏ lọc xu hướng → ${fR((P.variants.find(v => v.chg === 'trend' && v.val === 'none') || {}).exp || 0)}/lệnh; giao dịch cả ngày → ${fR((P.variants.find(v => v.chg === 'sess' && v.val === 'all') || {}).exp || 0)}/lệnh. "D1 + H1 cùng hướng" tốt hơn nữa nhưng chỉ ~11 lệnh/năm.</p></div>
      <div class="card"><h4 style="margin-top:0">Cùng luật nhưng mọi giờ trong ngày (tổng R theo giờ VN)</h4>${hours}<p class="muted" style="font-size:12px;margin:8px 0 0">Đậm = giờ được phép vào lệnh. Phiên Á và London âm rõ rệt; lợi thế tập trung sau 18h khi Mỹ mở cửa (thanh khoản và biến động lớn nhất).</p></div>
    </div>

    ${G ? `<div class="grid g2" style="margin-top:12px">
      <div class="card"><h4 style="margin-top:0">Setup B — đổi 1 điều kiện</h4>${varTbl(SU.B)}</div>
      <div class="card"><h4 style="margin-top:0">Setup C — đổi 1 điều kiện</h4>${varTbl(SU.C)}</div>
    </div>` : ''}

    ${G ? this.vid10(G, c) : ''}

    <h2>6. Kiểm chứng 5 video đợt trước</h2>
    <div class="card"><p style="margin:0 0 8px">Đã mô phỏng <b>${L.n_combos.toLocaleString()} tổ hợp</b> (${L.n_trades_total.toLocaleString()} lệnh) trên M5/M15 từ ý tưởng của 5 video, với spread thật của Exness XAUUSDm, trượt giá 0.05$, swap qua đêm; SL và TP cùng nến tính là thua.</p>
      <div class="tblwrap"><table class="tbl"><tr><th>Video / ý tưởng</th><th>Tổ hợp</th><th>% có lãi</th><th>Walk-forward</th><th>Kết luận</th></tr>${vrows}</table></div>
      <div class="note" style="font-size:13px"><b>Bài học chung:</b> (1) đa số cách vào lệnh M5/M15 "đẹp trên video" <b>thua sau phí</b> khi chạy đủ 6 năm; (2) phần có giá trị là <b>chờ giá chạm thanh khoản khung lớn (swing H1)</b>, <b>vào thuận xu hướng</b>, <b>có nến xác nhận</b>, <b>TP ở thanh khoản đối diện</b>; (3) đúng như video Sneaky Pivot nói: "điều chỉnh riêng phải được kiểm chứng riêng" — tự ý nới luật khi trade thật là cách nhanh nhất làm mất lợi thế.</div></div>

    <h2>7. Tính khối lượng lệnh</h2>
    <div class="card"><div class="row" style="gap:10px;flex-wrap:wrap;align-items:center">
      <label>Vốn ($) <input id="dyBal" type="number" style="width:90px" value="${cc.bal}" oninput="Day.calc()"></label>
      <label>Rủi ro (%) <input id="dyRisk" type="number" step="0.1" style="width:70px" value="${cc.risk}" oninput="Day.calc()"></label>
      <label>Khoảng SL ($) <input id="dySL" type="number" step="0.01" style="width:80px" value="${cc.sl}" oninput="Day.calc()"></label></div>
      <p id="dyLot" style="margin:10px 0 0"></p>
      <p class="muted" style="font-size:12px;margin:6px 0 0">Vàng: 0.01 lot Standard = 1 oz → giá chạy 1$ = 1$ lãi/lỗ. Tài khoản Standard Cent: 0.01 lot = 1 cent mỗi 1$ giá chạy. SL của phương pháp này nhỏ (≈ ${P.risk_usd}$) nên vốn nhỏ vẫn chia được lot hợp lý trên Cent.</p></div>

    <h2>8. Kế hoạch tuân thủ 6 tuần</h2>
    <div class="card"><div class="tblwrap"><table class="tbl"><tr><th>Tuần</th><th>Việc</th><th>Điều kiện qua bước</th></tr>
      <tr><td>1–2</td><td>Backtest tay trong <a href="#lab">Backtest Lab</a> (M5, phát lại từng nến, giờ 19–24h): tìm <b>30 mẫu</b> đúng 5 điều kiện, ghi ảnh + kết quả.</td><td>Nhận ra mô hình &lt; 1 phút, không nhầm hướng H1. Kết quả gần bảng mục 4.</td></tr>
      <tr><td>3–5</td><td>Demo (hoặc Cent 0.01): trade thật theo máy quét + alert, <b>đúng luật 100%</b>. Ghi <a href="#journal">nhật ký</a> mỗi lệnh.</td><td>≥ 10 lệnh, không lệnh nào phá luật. (10 lệnh quá ít để đánh giá thắng/thua — chỉ đánh giá kỷ luật.)</td></tr>
      <tr><td>6+</td><td>Tiền thật, rủi ro <b>0.5–1%/lệnh</b>. Dừng 1 tuần để xem lại nếu sụt &gt; 10R hoặc thua liền &gt; 12 lệnh (vượt mức tệ nhất của backtest).</td><td>Định kỳ so sánh với số liệu backtest — trang này tự cập nhật khi train lại mỗi Chủ nhật.</td></tr>
    </table></div>
    <div class="note bad" style="font-size:13px"><b>Thận trọng:</b> luật được chọn từ ${L.n_combos.toLocaleString()} tổ hợp nên kết quả thật nhiều khả năng <b>thấp hơn</b> ${fR(P.exp)}. Walk-forward ${wf ? fR(wf.oos_exp) : ''} và phí gấp đôi vẫn dương là dấu hiệu tốt, nhưng mới ~${P.n} lệnh. Lệnh MUA mạnh hơn hẳn lệnh BÁN (${fR(P.long)} so với ${fR(P.short)}) do vàng tăng mạnh 2021–2026 — khi vàng vào xu hướng giảm dài, kết quả có thể khác.</div></div>
    <p class="muted" style="font-size:12px">Cập nhật backtest: ${L.updated || '—'} · Tham số bắt chước đúng mô tả trong video, mô phỏng trên từng nến M5 thật.</p>`;
    this.calc(); this.scan();
  },
};
