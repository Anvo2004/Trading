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
    if (!silent) box.innerHTML = '<div class="muted">Đang tải nến M5 + H1 …</div>';
    try {
      const [m5, h1] = await Promise.all([Plan.fetchK('5m', 1500), Plan.fetchK('1h', 1000)]);
      this.S = this.compute(m5, h1); this.lastScan = Date.now(); this.paintLive();
    } catch (e) { box.innerHTML = `<div class="note bad">Không tải được dữ liệu Binance: ${esc(String(e.message || e))}. Thử lại sau.</div>`; }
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
    el.innerHTML = `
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
      <div id="dyLive"><div class="muted">Bấm "Quét ngay"…</div></div>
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

    <h2>3. Lộ trình mỗi ngày (giờ Việt Nam)</h2>
    <div class="card"><div class="tblwrap"><table class="tbl">
      <tr><th style="width:120px">Giờ</th><th>Việc cần làm</th></tr>
      <tr><td class="mono">09:00–10:00</td><td>Mở <a href="#week">Kế hoạch tuần & ngày</a>: xem xu hướng D1, lịch tin đỏ trong ngày. Ghi ra giấy: hôm nay ưu tiên MUA hay BÁN, giờ nào có tin.</td></tr>
      <tr><td class="mono">17:30–18:30</td><td>Mở chart <b>H1</b>: kẻ ngang <b>đỉnh swing H1</b> và <b>đáy swing H1</b> gần nhất, thêm EMA21. Xác định hướng H1. Đặt cảnh báo giá (alert) ở 2 mức swing trên MT5/TradingView.</td></tr>
      <tr><td class="mono">19:00–24:00</td><td><b>Cửa sổ vào lệnh.</b> Chỉ mở chart <b>M5</b> khi giá tới gần mức swing H1 đúng hướng (alert kêu, hoặc trang này báo). Chờ đủ mô hình 3 nến → đặt lệnh STOP + SL + TP ngay một lần. 19:30/20:30 thường có tin Mỹ → tránh 15 phút quanh tin đỏ.</td></tr>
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

    <h2>5. Vì sao chọn đúng các điều kiện này — đổi 1 điều kiện thì sao?</h2>
    <div class="grid g2">
      <div class="card"><div class="tblwrap"><table class="tbl"><tr><th>Đổi</th><th>Thành</th><th>Lệnh</th><th>Thắng</th><th>TB/lệnh</th><th>Năm lãi</th><th>Sụt giảm</th></tr>
        <tr style="background:rgba(232,184,74,.08)"><td colspan="2"><b>Luật đang dùng</b></td><td class="mono">${P.n}</td><td class="mono">${P.wr}%</td><td class="mono pos"><b>${fR(P.exp)}</b></td><td class="mono">${P.pos_years}/6</td><td class="mono">${P.dd}R</td></tr>${varRows}</table></div>
        <p class="muted" style="font-size:12px;margin:6px 0 0">Bộ lọc xu hướng H1 và giờ New York là 2 điều kiện quan trọng nhất: bỏ lọc xu hướng → ${fR((P.variants.find(v => v.chg === 'trend' && v.val === 'none') || {}).exp || 0)}/lệnh; giao dịch cả ngày → ${fR((P.variants.find(v => v.chg === 'sess' && v.val === 'all') || {}).exp || 0)}/lệnh. "D1 + H1 cùng hướng" tốt hơn nữa nhưng chỉ ~11 lệnh/năm.</p></div>
      <div class="card"><h4 style="margin-top:0">Cùng luật nhưng mọi giờ trong ngày (tổng R theo giờ VN)</h4>${hours}<p class="muted" style="font-size:12px;margin:8px 0 0">Đậm = giờ được phép vào lệnh. Phiên Á và London âm rõ rệt; lợi thế tập trung sau 18h khi Mỹ mở cửa (thanh khoản và biến động lớn nhất).</p></div>
    </div>

    <h2>6. Kiểm chứng 5 video mới</h2>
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
