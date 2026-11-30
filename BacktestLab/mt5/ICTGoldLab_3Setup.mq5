//+------------------------------------------------------------------+
//| ICTGoldLab_3Setup.mq5  -  Expert Advisor cho XAUUSD (Exness MT5)  |
//| 3 setup da backtest tren tick Exness 2021-2026 (ICT Gold Lab):    |
//|  A = Sneaky Pivot M5 tai dinh/day swing H1 (fractal 3), thuan     |
//|      xu huong H1 (gia vs EMA21 doc), 19-24h VN, lenh STOP tai     |
//|      dinh/day nen 2, chi hieu luc trong nen 3, TP = swing H1      |
//|      doi dien (>=1R, toi da 5R)                                   |
//|  B = CRT: nen H4 truoc lam range, nen H4 hien tai quet dinh/day,  |
//|      M15 dong qua CISD, xu huong D1 (EMA50) + H1 cung huong,      |
//|      19-24h VN, vao market, TP 3R                                 |
//|  C = FVG H4 con hieu luc + M15 IFVG -> BUY/SELL LIMIT tai mep FVG |
//|      M15, xu huong H1, moi gio, TP 2.5R, lenh cho 12 nen M15      |
//| Nen H4/D1 duoc gop tu H1 theo gio New York (ngay bat dau 17:00 NY)|
//| giong du lieu backtest. Gan EA vao chart XAUUSD bat ky khung nao. |
//| KHONG phai loi khuyen dau tu. Chay tren tai khoan DEMO truoc.     |
//+------------------------------------------------------------------+
#property copyright "ICT Gold Lab"
#property link      "https://anvo2004.github.io/Trading/"
#property version   "1.00"
#property description "3 setup A/B/C (Sneaky Pivot M5, CRT H4+CISD M15, FVG H4+IFVG M15) - backtest tick Exness 2021-2026"

#include <Trade\Trade.mqh>
CTrade trade;

input group "=== Chung ==="
input double InpRiskPct        = 0.5;   // Rui ro moi lenh (% so du)
input int    InpServerUTC      = 0;     // Gio server so voi UTC (Exness MT5 = 0)
input double InpMaxSpread      = 0.80;  // Spread toi da ($) - lon hon thi bo tin hieu
input bool   InpAllowMinLot    = true;  // Cho phep lot toi thieu khi lot tinh ra nho hon
input double InpMaxRiskMinLot  = 3.0;   // Neu dung lot toi thieu: rui ro toi da (%)
input int    InpTPMode         = 0;     // 0 = 100% tai TP3 (khuyen dung) | 1 = chia 1/3 TP1-TP2-TP3
input int    InpMaxHoldHours   = 24;    // Dong lenh sau so gio nay neu chua cham SL/TP
input long   InpMagic          = 20261130; // Magic number goc (A=+1, B=+2, C=+3)
input bool   InpDebug          = false; // In log chi tiet

input group "=== Setup A - Sneaky Pivot M5 ==="
input bool   InpUseA   = true;  // Bat setup A
input int    InpAStart = 19;    // Gio VN bat dau
input int    InpAEnd   = 24;    // Gio VN ket thuc

input group "=== Setup B - CRT H4 + CISD M15 ==="
input bool   InpUseB   = true;  // Bat setup B
input int    InpBStart = 19;    // Gio VN bat dau (14 = them phien Au)
input int    InpBEnd   = 24;    // Gio VN ket thuc
input double InpBRR    = 3.0;   // TP = R:R

input group "=== Setup C - FVG H4 + IFVG M15 ==="
input bool   InpUseC   = true;  // Bat setup C
input double InpCRR    = 2.5;   // TP = R:R
input int    InpCExpiry = 12;   // Lenh limit het han sau so nen M15

//--------------------------------------------------------------------
struct Bar { datetime t; double o, h, l, c; };          // t = gio UTC mo nen
struct HB  { long id; datetime t; datetime end; double o, h, l, c; };
struct Piv { double lv; datetime conf; };
struct Fire { int k; int d; double ext; };

datetime gLastM5 = 0, gLastM15 = 0;

//--------------------------------------------------------------------
int OnInit()
{
   if(StringFind(_Symbol, "XAU") < 0 && StringFind(_Symbol, "GOLD") < 0)
      Print("Canh bao: EA duoc thiet ke cho XAUUSD, dang chay tren ", _Symbol);
   trade.SetDeviationInPoints(50);
   trade.SetTypeFillingBySymbol(_Symbol);
   Print("ICTGoldLab 3 setup khoi dong. Rui ro ", InpRiskPct, "%/lenh, TP mode ", InpTPMode, ", server UTC", (InpServerUTC >= 0 ? "+" : ""), InpServerUTC);
   return(INIT_SUCCEEDED);
}

//------------------------------------------------------------------ thoi gian
datetime ToUTC(datetime srv)   { return srv - InpServerUTC * 3600; }
datetime ToSrv(datetime utc)   { return utc + InpServerUTC * 3600; }
int VNHour(datetime utc)       { return (int)(((long)utc + 7 * 3600) / 3600 % 24); }

datetime NthSunday(int y, int m, int n)
{
   MqlDateTime d; ZeroMemory(d); d.year = y; d.mon = m; d.day = 1;
   datetime t = StructToTime(d); TimeToStruct(t, d);
   int first = (7 - d.day_of_week) % 7;
   return t + (first + 7 * (n - 1)) * 86400;
}
int NYOff(datetime utc)   // -4 mua he (DST) / -5 mua dong
{
   MqlDateTime d; TimeToStruct(utc, d);
   datetime st = NthSunday(d.year, 3, 2) + 7 * 3600, en = NthSunday(d.year, 11, 1) + 6 * 3600;
   return (utc >= st && utc < en) ? -4 : -5;
}

//------------------------------------------------------------------ du lieu
int LoadBars(ENUM_TIMEFRAMES tf, int n, Bar &B[])
{
   MqlRates r[]; ArraySetAsSeries(r, false);
   int got = CopyRates(_Symbol, tf, 1, n, r);          // bo nen dang chay -> chi nen da dong
   if(got <= 0) { ArrayResize(B, 0); return 0; }
   ArrayResize(B, got);
   for(int i = 0; i < got; i++) { B[i].t = ToUTC(r[i].time); B[i].o = r[i].open; B[i].h = r[i].high; B[i].l = r[i].low; B[i].c = r[i].close; }
   return got;
}
int Bucket(const Bar &H[], int P, HB &O[])               // gop H1 -> H4/D1 theo gio New York
{
   int n = ArraySize(H), m = 0; ArrayResize(O, n);
   for(int i = 0; i < n; i++)
   {
      int off = NYOff(H[i].t);
      long id = ((long)H[i].t + (off + 7) * 3600) / P;
      if(m > 0 && O[m - 1].id == id) { O[m - 1].h = MathMax(O[m - 1].h, H[i].h); O[m - 1].l = MathMin(O[m - 1].l, H[i].l); O[m - 1].c = H[i].c; }
      else { O[m].id = id; O[m].t = H[i].t; O[m].o = H[i].o; O[m].h = H[i].h; O[m].l = H[i].l; O[m].c = H[i].c; O[m].end = (datetime)((id + 1) * P - (off + 7) * 3600); m++; }
   }
   ArrayResize(O, m); return m;
}
void EmaArr(const double &x[], int n, int p, double &e[])
{
   ArrayResize(e, n); double a = 2.0 / (p + 1);
   for(int i = 0; i < n; i++) e[i] = (i == 0) ? x[0] : x[i] * a + e[i - 1] * (1 - a);
}
void AtrBars(const Bar &B[], double &a[])
{
   int n = ArraySize(B); ArrayResize(a, n);
   for(int i = 0; i < n; i++)
   {
      double tr = (i == 0) ? B[i].h - B[i].l : MathMax(B[i].h - B[i].l, MathMax(MathAbs(B[i].h - B[i - 1].c), MathAbs(B[i].l - B[i - 1].c)));
      a[i] = (i == 0) ? tr : (a[i - 1] * 13 + tr) / 14;
   }
}
void AtrHB(const HB &B[], double &a[])
{
   int n = ArraySize(B); ArrayResize(a, n);
   for(int i = 0; i < n; i++)
   {
      double tr = (i == 0) ? B[i].h - B[i].l : MathMax(B[i].h - B[i].l, MathMax(MathAbs(B[i].h - B[i - 1].c), MathAbs(B[i].l - B[i - 1].c)));
      a[i] = (i == 0) ? tr : (a[i - 1] * 13 + tr) / 14;
   }
}

//------------------------------------------------------------------ xu huong
int TrendH1(const Bar &H[], const double &e21[], datetime T)
{
   int i = ArraySize(H) - 1;
   while(i >= 0 && H[i].t + 3600 > T) i--;
   if(i < 3) return 0;
   double c = H[i].c, e = e21[i], e3 = e21[i - 3];
   return (c > e && e > e3) ? 1 : (c < e && e < e3) ? -1 : 0;
}
int TrendD1(const HB &D[], const double &e50[], datetime T)
{
   int i = ArraySize(D) - 1;
   while(i >= 0 && D[i].end > T) i--;
   if(i < 55) return 0;
   double c = D[i].c, e = e50[i], e5 = e50[i - 5];
   return (c > e && e > e5) ? 1 : (c < e && e < e5) ? -1 : 0;
}

//------------------------------------------------------------------ quet muc + xac nhan (giong gen_trig trong backtest)
double CisdRef(const Bar &M[], int kx, int side)
{
   int j = kx;
   if(side == -1) { while(j > 0 && !(M[j].c > M[j].o)) j--; while(j > 0 && M[j - 1].c > M[j - 1].o) j--; }
   else           { while(j > 0 && !(M[j].c < M[j].o)) j--; while(j > 0 && M[j - 1].c < M[j - 1].o) j--; }
   return M[j].o;
}
// conf: 1 = CISD, 3 = IFVG
int Trig(const Bar &M[], const double &hiL[], const long &hiID[], const double &loL[], const long &loID[], int conf, int W, int mlook, Fire &out[])
{
   int n = ArraySize(M), m = 0; ArrayResize(out, 0);
   long cur[2] = {-2, -2}; bool arm[2] = {false, false}; int st[2] = {0, 0}, ks[2] = {0, 0}, kx[2] = {0, 0}; double ex[2] = {0, 0};
   for(int k = mlook + 3; k < n; k++)
   {
      for(int s = 0; s < 2; s++)
      {
         int d = (s == 0) ? -1 : 1;
         long id = (d == -1) ? hiID[k] : loID[k]; double lev = (d == -1) ? hiL[k] : loL[k];
         if(id != cur[s]) { cur[s] = id; arm[s] = (id >= 0); st[s] = 0; }
         if(st[s] == 1)
         {
            if(k - ks[s] > W || id < 0) st[s] = 0;
            else if(d == -1 ? M[k].h > ex[s] : M[k].l < ex[s]) { ex[s] = (d == -1) ? M[k].h : M[k].l; kx[s] = k; }
         }
         else if(arm[s] && (d == -1 ? M[k].h > lev : M[k].l < lev)) { arm[s] = false; st[s] = 1; ks[s] = k; ex[s] = (d == -1) ? M[k].h : M[k].l; kx[s] = k; }
         if(st[s] != 1) continue;
         bool fire = false;
         if(conf == 1) { double r = CisdRef(M, kx[s], d); fire = (d == -1) ? M[k].c < r : M[k].c > r; }
         else
         {
            for(int j = k - 1; j >= ks[s] - mlook; j--)
            {
               if(j < 2) break;
               if(d == -1 && M[j].l > M[j - 2].h) { fire = M[k].c < M[j - 2].h; break; }
               if(d == 1 && M[j].h < M[j - 2].l)  { fire = M[k].c > M[j - 2].l; break; }
            }
         }
         if(fire) { ArrayResize(out, m + 1); out[m].k = k; out[m].d = d; out[m].ext = ex[s]; m++; st[s] = 0; }
      }
   }
   return m;
}

//------------------------------------------------------------------ quan ly lenh
bool Busy(long magic)
{
   for(int i = PositionsTotal() - 1; i >= 0; i--)
      if(PositionGetTicket(i) > 0 && PositionGetString(POSITION_SYMBOL) == _Symbol && PositionGetInteger(POSITION_MAGIC) == magic) return true;
   for(int i = OrdersTotal() - 1; i >= 0; i--)
      if(OrderGetTicket(i) > 0 && OrderGetString(ORDER_SYMBOL) == _Symbol && OrderGetInteger(ORDER_MAGIC) == magic) return true;
   return false;
}
double SpreadNow() { return SymbolInfoDouble(_Symbol, SYMBOL_ASK) - SymbolInfoDouble(_Symbol, SYMBOL_BID); }
double NormP(double p) { return NormalizeDouble(p, (int)SymbolInfoInteger(_Symbol, SYMBOL_DIGITS)); }
double LotFor(double dist)
{
   double tv = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE), ts = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   double mn = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN), mx = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX), stp = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   if(tv <= 0 || ts <= 0 || dist <= 0) return 0;
   double lossPerLot = dist / ts * tv, bal = AccountInfoDouble(ACCOUNT_BALANCE);
   double lot = MathFloor(bal * InpRiskPct / 100.0 / lossPerLot / stp) * stp;
   if(lot < mn)
   {
      if(InpAllowMinLot && mn * lossPerLot <= bal * InpMaxRiskMinLot / 100.0) lot = mn;
      else { PrintFormat("Bo lenh: lot toi thieu %.2f se rui ro %.1f%% von (> %.1f%%). Dung tai khoan Cent hoac tang von.", mn, mn * lossPerLot / bal * 100, InpMaxRiskMinLot); return 0; }
   }
   return MathMin(lot, mx);
}
// type: 0 market, 1 limit, 2 stop
void Place(string tag, long magic, int d, int type, double e, double sl, double rr3)
{
   if(SpreadNow() > InpMaxSpread) { PrintFormat("[%s] Bo tin hieu: spread %.2f > %.2f", tag, SpreadNow(), InpMaxSpread); return; }
   double dist = MathAbs(e - sl); if(dist <= 0) return;
   double tp3 = e + d * rr3 * dist, tp1 = e + d * MathMin(1.0, rr3) * dist, tp2 = e + d * (rr3 > 2.2 ? 2.0 : (1.0 + rr3) / 2.0) * dist;
   double lot = LotFor(dist); if(lot <= 0) return;
   double stp = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP), mn = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double vols[3]; double tps[3]; int parts = 1; vols[0] = lot; tps[0] = tp3;
   if(InpTPMode == 1)
   {
      double v = MathFloor(lot / 3.0 / stp) * stp;
      if(v >= mn) { parts = 3; vols[0] = v; vols[1] = v; vols[2] = NormalizeDouble(lot - 2 * v, 2); tps[0] = tp1; tps[1] = tp2; tps[2] = tp3; }
   }
   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK), bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   // lenh cho khong hop le (gia da vuot qua) -> vao market neu chua chay qua xa
   if(type == 2 && (d == 1 ? ask >= e : bid <= e)) { if(MathAbs((d == 1 ? ask : bid) - e) <= 0.25 * dist) type = 0; else { PrintFormat("[%s] Gia da chay qua diem STOP, bo.", tag); return; } }
   if(type == 1 && (d == 1 ? ask <= e : bid >= e)) type = 0;
   trade.SetExpertMagicNumber(magic);
   for(int i = 0; i < parts; i++)
   {
      string cm = StringFormat("ICT-%s%s", tag, parts > 1 ? "-TP" + IntegerToString(i + 1) : "");
      bool ok;
      if(type == 0) ok = (d == 1) ? trade.Buy(vols[i], _Symbol, 0, NormP(sl), NormP(tps[i]), cm) : trade.Sell(vols[i], _Symbol, 0, NormP(sl), NormP(tps[i]), cm);
      else if(type == 1) ok = (d == 1) ? trade.BuyLimit(vols[i], NormP(e), _Symbol, NormP(sl), NormP(tps[i]), ORDER_TIME_GTC, 0, cm) : trade.SellLimit(vols[i], NormP(e), _Symbol, NormP(sl), NormP(tps[i]), ORDER_TIME_GTC, 0, cm);
      else ok = (d == 1) ? trade.BuyStop(vols[i], NormP(e), _Symbol, NormP(sl), NormP(tps[i]), ORDER_TIME_GTC, 0, cm) : trade.SellStop(vols[i], NormP(e), _Symbol, NormP(sl), NormP(tps[i]), ORDER_TIME_GTC, 0, cm);
      PrintFormat("[%s] %s %s %.2f lot @ %.2f SL %.2f TP %.2f -> %s (%d)", tag, d == 1 ? "BUY" : "SELL", type == 0 ? "MARKET" : type == 1 ? "LIMIT" : "STOP",
                  vols[i], e, sl, tps[i], ok ? "OK" : "LOI", (int)trade.ResultRetcode());
   }
}
void Housekeeping()
{
   datetime now = TimeCurrent();
   for(int i = OrdersTotal() - 1; i >= 0; i--)
   {
      ulong tk = OrderGetTicket(i); if(tk == 0 || OrderGetString(ORDER_SYMBOL) != _Symbol) continue;
      long mg = OrderGetInteger(ORDER_MAGIC); if(mg < InpMagic + 1 || mg > InpMagic + 3) continue;
      datetime setup = (datetime)OrderGetInteger(ORDER_TIME_SETUP); long type = OrderGetInteger(ORDER_TYPE);
      double tp = OrderGetDouble(ORDER_TP), bid = SymbolInfoDouble(_Symbol, SYMBOL_BID), ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
      bool kill = false;
      if(mg == InpMagic + 1 && now >= (datetime)(((long)setup / 300) * 300 + 300)) kill = true;           // A: chi hieu luc trong nen 3
      if(mg == InpMagic + 3)
      {
         if(now >= setup + InpCExpiry * 900) kill = true;                                            // C: het han
         if(tp > 0 && ((type == ORDER_TYPE_BUY_LIMIT && bid >= tp) || (type == ORDER_TYPE_SELL_LIMIT && ask <= tp))) kill = true;   // cham TP truoc khi khop
      }
      if(kill) { trade.OrderDelete(tk); if(InpDebug) Print("Huy lenh cho ", tk); }
   }
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong tk = PositionGetTicket(i); if(tk == 0 || PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      long mg = PositionGetInteger(POSITION_MAGIC); if(mg < InpMagic + 1 || mg > InpMagic + 3) continue;
      if(now - (datetime)PositionGetInteger(POSITION_TIME) >= InpMaxHoldHours * 3600) { trade.PositionClose(tk); Print("Dong lenh sau ", InpMaxHoldHours, "h: ", tk); }
   }
}

//------------------------------------------------------------------ SETUP A
void RunA()
{
   long magic = InpMagic + 1; if(!InpUseA || Busy(magic)) return;
   Bar M[], H[]; if(LoadBars(PERIOD_M5, 600, M) < 100 || LoadBars(PERIOD_H1, 1000, H) < 100) return;
   int n = ArraySize(M), nh = ArraySize(H), k = n - 1;
   double atr[]; AtrBars(M, atr);
   double cl[]; ArrayResize(cl, nh); for(int i = 0; i < nh; i++) cl[i] = H[i].c; double e21[]; EmaArr(cl, nh, 21, e21);
   datetime T = M[k].t + 300;
   // swing H1 fractal 3 nen moi ben, da xac nhan truoc T
   double hiLv = EMPTY_VALUE, loLv = EMPTY_VALUE;
   for(int j = 3; j < nh - 3; j++)
   {
      if(H[j + 3].t + 3600 > T) break;
      bool isH = true, isL = true;
      for(int q = j - 3; q < j; q++) { if(H[q].h >= H[j].h) isH = false; if(H[q].l <= H[j].l) isL = false; }
      for(int q = j + 1; q <= j + 3; q++) { if(H[q].h > H[j].h) isH = false; if(H[q].l < H[j].l) isL = false; }
      if(isH) hiLv = H[j].h; if(isL) loLv = H[j].l;
   }
   if(hiLv == EMPTY_VALUE || loLv == EMPTY_VALUE) return;
   Bar a = M[k - 1], b = M[k];
   double b1 = MathAbs(a.c - a.o), b2 = MathAbs(b.c - b.o), r2 = b.h - b.l;
   if(b1 <= 0 || b2 > 0.5 * b1) return;
   bool doji = (r2 > 0) ? (b2 <= 0.15 * r2) : true;
   double lowP = MathMin(a.l, b.l), highP = MathMax(a.h, b.h);
   int d = 0; double e = 0, ext = 0;
   if(a.c < a.o && lowP <= loLv && (b.c >= b.o || doji) && b.h > b.c) { d = 1; e = b.h; ext = lowP; }
   else if(a.c > a.o && highP >= hiLv && (b.c <= b.o || doji) && b.l < b.c) { d = -1; e = b.l; ext = highP; }
   if(d == 0) return;
   int hr = VNHour(T); if(hr < InpAStart || hr >= InpAEnd) { if(InpDebug) Print("[A] mo hinh ngoai gio ", hr); return; }
   if(TrendH1(H, e21, T) != d) { if(InpDebug) Print("[A] nguoc xu huong H1"); return; }
   double sl = ext - d * 0.1 * atr[k]; double dist = MathMax(MathAbs(e - sl), 0.5 * atr[k]); sl = e - d * dist;
   double opp = (d == 1) ? hiLv : loLv, room = (opp - e) * d;
   if(room < dist) { if(InpDebug) Print("[A] TP < 1R, bo"); return; }
   double rr3 = MathMin(room, 5 * dist) / dist;
   Place("A", magic, d, 2, e, sl, rr3);
}

//------------------------------------------------------------------ SETUP B & C (M15)
void RunBC()
{
   bool doB = InpUseB && !Busy(InpMagic + 2), doC = InpUseC && !Busy(InpMagic + 3);
   if(!doB && !doC) return;
   Bar M[], H[]; if(LoadBars(PERIOD_M15, 500, M) < 100 || LoadBars(PERIOD_H1, 3000, H) < 500) return;
   int n = ArraySize(M), nh = ArraySize(H), k = n - 1;
   HB H4[], D[]; int n4 = Bucket(H, 14400, H4), nd = Bucket(H, 86400, D);
   double a15[], a4[]; AtrBars(M, a15); AtrHB(H4, a4);
   double cl[]; ArrayResize(cl, nh); for(int i = 0; i < nh; i++) cl[i] = H[i].c; double e21[]; EmaArr(cl, nh, 21, e21);
   double dc[]; ArrayResize(dc, nd); for(int i = 0; i < nd; i++) dc[i] = D[i].c; double e50[]; EmaArr(dc, nd, 50, e50);
   datetime T = M[k].t + 900; int th = TrendH1(H, e21, T), td = TrendD1(D, e50, T), hr = VNHour(T);
   double hiL[], loL[]; long hiID[], loID[]; ArrayResize(hiL, n); ArrayResize(loL, n); ArrayResize(hiID, n); ArrayResize(loID, n);
   Fire F[];
   if(doB)       // ---- B: range CRT = nen H4 lien truoc nen H4 chua nen M15
   {
      int p4 = 0;
      for(int i = 0; i < n; i++)
      {
         long id = ((long)M[i].t + (NYOff(M[i].t) + 7) * 3600) / 14400;
         while(p4 < n4 && H4[p4].id < id) p4++;
         if(p4 >= 1) { hiL[i] = H4[p4 - 1].h; loL[i] = H4[p4 - 1].l; hiID[i] = id; loID[i] = id; }
         else { hiL[i] = 0; loL[i] = 0; hiID[i] = -1; loID[i] = -1; }
      }
      int m = Trig(M, hiL, hiID, loL, loID, 1, 8, 6, F);
      if(m > 0 && F[m - 1].k == k)
      {
         int d = F[m - 1].d;
         if(hr < InpBStart || hr >= InpBEnd) { if(InpDebug) Print("[B] tin hieu ngoai gio ", hr); }
         else if(td != d || th != d) { if(InpDebug) Print("[B] D1/H1 khong cung huong"); }
         else
         {
            double e = M[k].c, sl = F[m - 1].ext - d * 0.1 * a15[k]; double dist = MathMax(MathAbs(e - sl), 0.5 * a15[k]); sl = e - d * dist;
            Place("B", InpMagic + 2, d, 0, e, sl, InpBRR);
         }
      }
   }
   if(doC)       // ---- C: FVG H4 moi nhat con hieu luc
   {
      int q = 0; double bTop = 0, bBot = 0, sTop = 0, sBot = 0; long bId = -1, sId = -1;
      for(int i = 0; i < n; i++)
      {
         datetime Ti = M[i].t + 900;
         while(q < n4 && H4[q].end <= Ti)
         {
            if(q >= 2)
            {
               if(H4[q].l - H4[q - 2].h >= 0.1 * a4[q]) { bTop = H4[q].l; bBot = H4[q - 2].h; bId = q; }
               if(H4[q - 2].l - H4[q].h >= 0.1 * a4[q]) { sBot = H4[q].h; sTop = H4[q - 2].l; sId = q; }
            }
            q++;
         }
         if(bId >= 0 && (M[i].c < bBot || q - 1 - bId > 12)) bId = -1;
         if(sId >= 0 && (M[i].c > sTop || q - 1 - sId > 12)) sId = -1;
         hiL[i] = sBot; hiID[i] = sId; loL[i] = bTop; loID[i] = bId;
      }
      int m = Trig(M, hiL, hiID, loL, loID, 3, 24, 6, F);
      if(m > 0 && F[m - 1].k == k)
      {
         int d = F[m - 1].d; double ext = F[m - 1].ext, en = 0; bool found = false;
         for(int j = k; j >= MathMax(k - 8, 2); j--)
         {
            if(d == 1 && M[j].l > M[j - 2].h && M[j].l < M[k].c) { en = M[j].l; found = true; break; }
            if(d == -1 && M[j].h < M[j - 2].l && M[j].h > M[k].c) { en = M[j].h; found = true; break; }
         }
         if(!found || (en - ext) * d <= 0) { if(InpDebug) Print("[C] khong co FVG M15 de dat limit"); }
         else if(th != d) { if(InpDebug) Print("[C] nguoc xu huong H1"); }
         else
         {
            double sl = ext - d * 0.1 * a15[k]; double dist = MathMax(MathAbs(en - sl), 0.5 * a15[k]); sl = en - d * dist;
            Place("C", InpMagic + 3, d, 1, en, sl, InpCRR);
         }
      }
   }
}

//------------------------------------------------------------------
void OnTick()
{
   Housekeeping();
   datetime t5 = iTime(_Symbol, PERIOD_M5, 0), t15 = iTime(_Symbol, PERIOD_M15, 0);
   if(t5 != gLastM5)   { gLastM5 = t5;   if(gLastM5 > 0) RunA(); }
   if(t15 != gLastM15) { gLastM15 = t15; if(gLastM15 > 0) RunBC(); }
}
//+------------------------------------------------------------------+
