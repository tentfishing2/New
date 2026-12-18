//+------------------------------------------------------------------+
//|                                                ClusterLevels.mq5 |
//|  Автоматические уровни S/R (горизонтальные и косые) + кластерный |
//|  анализ объёма. Для каждого уровня показывает вероятность пробоя |
//|  или отбоя. Строит профиль объёма (POC, VA), дельту и оценку     |
//|  вероятности движения вверх/вниз.                                |
//|                                                                  |
//|  Установка: MetaEditor -> Открыть папку данных -> MQL5/Indicators|
//|  -> скопировать файл -> компиляция (F7) -> перетащить на график. |
//|  Для точного кластерного анализа нужна тиковая история (в свойствах|
//|  символа, вкладка "Тики"). Без тиков используется оценка по барам.|
//+------------------------------------------------------------------+
#property copyright "Cluster Levels"
#property version   "1.00"
#property indicator_chart_window
#property indicator_plots 0

input group "=== Уровни поддержки/сопротивления ==="
input int    InpPivotPeriod    = 5;       // Период пивота (сила разворота)
input int    InpLookbackBars   = 400;     // Глубина поиска уровней, баров
input double InpLevelTolATR    = 0.35;    // Допуск уровня, доли ATR
input int    InpMinTouches     = 2;       // Минимум касаний для уровня
input int    InpMaxLevels      = 14;      // Максимум уровней на графике
input group "=== Кластерный анализ ==="
input bool   InpUseRealTicks   = true;    // Использовать реальные тики (точнее)
input int    InpClusterBars    = 60;      // Баров в кластерном профиле
input int    InpClusterRows    = 26;      // Строк профиля по цене
input group "=== Отображение ==="
input color  InpColorSupport   = clrDodgerBlue;   // Поддержка
input color  InpColorResist    = clrTomato;       // Сопротивление
input color  InpColorSlant     = clrOrange;       // Косые уровни
input color  InpColorBuy       = clrTeal;         // Кластер покупок
input color  InpColorSell      = clrMagenta;      // Кластер продаж
input color  InpColorPOC       = clrGold;         // Зона максимального объёма
input color  InpColorText      = clrWhite;        // Текст панели
input bool   InpShowPanel      = true;    // Показывать кластерную панель
input int    InpPanelXOffset   = 14;      // Отступ панели справа, px
input bool   InpAlerts         = false;   // Алерты у уровней
input double InpAlertDistATR   = 0.25;    // Дистанция алерта, доли ATR

#define PFX "CLUS_"

struct SLevel
  {
   double            price;
   int               type;        // 1 - поддержка, -1 - сопротивление
   int               touches;
   datetime          lastTouch;
   double            breakProb;   // вероятность пробоя 0..1
   bool              isSlant;
   double            slope;       // наклон косого уровня, цена/бар
   int               anchorIdx;   // серия-индекс опорного бара
  };

struct SCluster
  {
   double            rowLo[];
   double            buyV[];
   double            sellV[];
   int               rows;
   double            rowSize;
   double            poc;
   double            vah;
   double            val;
   double            delta;
   double            totalVol;
   double            barDelta[];  // дельта по барам
   int               bars;
   double            probUp;
   bool              fromTicks;
  };

SLevel   g_levels[];
int      g_levelCount = 0;
SCluster g_cluster;
double   g_atr = 0.0;
datetime g_lastBarTime = 0;
datetime g_lastRun = 0;

//+------------------------------------------------------------------+
int OnInit()
  {
   IndicatorSetString(INDICATOR_SHORTNAME, "ClusterLevels");
   return(INIT_SUCCEEDED);
  }
//+------------------------------------------------------------------+
void OnDeinit(const int reason)
  {
   ObjectsDeleteAll(0, PFX);
   ChartRedraw();
  }
//+------------------------------------------------------------------+
int OnCalculate(const int rates_total,
                const int prev_calculated,
                const datetime &time[],
                const double &open[],
                const double &high[],
                const double &low[],
                const double &close[],
                const long &tick_volume[],
                const long &volume[],
                const int &spread[])
  {
   if(rates_total < InpPivotPeriod * 2 + 20)
      return(rates_total);

   datetime bt = (datetime)SeriesInfoInteger(_Symbol, _Period, SERIES_LASTBAR_DATE);
   datetime now = TimeCurrent();
   if(bt != g_lastBarTime || now - g_lastRun >= 3)
     {
      g_lastBarTime = bt;
      g_lastRun = now;
      UpdateAll(rates_total, time, high, low, close, tick_volume);
     }
   return(rates_total);
  }
//+------------------------------------------------------------------+
void UpdateAll(const int rates_total,
               const datetime &time[],
               const double &high[],
               const double &low[],
               const double &close[],
               const long &tick_volume[])
  {
   int need = MathMin(rates_total, InpLookbackBars + InpPivotPeriod + 60);

   double h[], l[], c[];
   long   tv[];
   datetime t[];
   ArraySetAsSeries(h, true);
   ArraySetAsSeries(l, true);
   ArraySetAsSeries(c, true);
   ArraySetAsSeries(t, true);
   ArraySetAsSeries(tv, true);

   if(CopyHigh(_Symbol, _Period, 0, need, h) < need) return;
   if(CopyLow(_Symbol, _Period, 0, need, l)  < need) return;
   if(CopyClose(_Symbol, _Period, 0, need, c) < need) return;
   if(CopyTime(_Symbol, _Period, 0, need, t) < need) return;
   if(CopyTickVolume(_Symbol, _Period, 0, need, tv) < need) return;

   g_atr = 0.0;
   int atrBars = MathMin(14, need - 1);
   for(int i = 1; i <= atrBars; i++)
      g_atr += (h[i] - l[i]);
   if(atrBars > 0) g_atr /= atrBars;
   if(g_atr <= 0) g_atr = (h[0] - l[0]);
   if(g_atr <= 0) return;

   BuildCluster(need, h, l, c, t, tv);
   BuildHorizontalLevels(need, h, l, t);
   BuildSlantLevels(need, h, l, t);
   AssessLevels(need, h, l, c);
   DrawAll(need, h, l, c, t, tv);
   CheckAlerts(c[0]);
   ChartRedraw();
  }
//+------------------------------------------------------------------+
void BuildCluster(const int need,
                  const double &h[], const double &l[], const double &c[],
                  const datetime &t[], const long &tv[])
  {
   int bars = MathMin(InpClusterBars, need - 2);
   g_cluster.bars = bars;
   g_cluster.rows = MathMax(5, InpClusterRows);
   g_cluster.delta = 0;
   g_cluster.totalVol = 0;
   g_cluster.poc = 0;
   g_cluster.vah = 0;
   g_cluster.val = 0;
   g_cluster.probUp = 0.5;
   g_cluster.fromTicks = false;

   ArrayResize(g_cluster.barDelta, bars + 1);
   ArrayInitialize(g_cluster.barDelta, 0);

   ArrayResize(g_cluster.rowLo, g_cluster.rows);
   ArrayResize(g_cluster.buyV, g_cluster.rows);
   ArrayResize(g_cluster.sellV, g_cluster.rows);
   ArrayInitialize(g_cluster.buyV, 0);
   ArrayInitialize(g_cluster.sellV, 0);

   double pmin = DBL_MAX, pmax = -DBL_MAX;
   for(int b = 0; b <= bars; b++)
     {
      if(h[b] > pmax) pmax = h[b];
      if(l[b] < pmin) pmin = l[b];
     }
   if(pmax <= pmin) { pmax = pmin + Point(); }
   g_cluster.rowSize = (pmax - pmin) / g_cluster.rows;
   for(int r = 0; r < g_cluster.rows; r++)
      g_cluster.rowLo[r] = pmin + r * g_cluster.rowSize;

   bool done = false;
   if(InpUseRealTicks)
     {
      datetime from = t[MathMin(bars, need - 1)];
      MqlTick ticks[];
      int n = CopyTicksRange(_Symbol, ticks, COPY_TICKS_ALL, (ulong)from * 1000, (ulong)TimeCurrent() * 1000);
      if(n > 0)
        {
         done = true;
         g_cluster.fromTicks = true;
         int bi = bars;
         double prevPrice = (ticks[0].bid + ticks[0].ask) * 0.5;
         for(int k = 0; k < n; k++)
           {
            double price = ticks[k].last;
            if(price <= 0) price = (ticks[k].bid + ticks[k].ask) * 0.5;
            if(price <= 0) price = prevPrice;
            bool buy = ((ticks[k].flags & TICK_FLAG_BUY) != 0);
            bool sell = ((ticks[k].flags & TICK_FLAG_SELL) != 0);
            if(!buy && !sell)
              {
               if(price > prevPrice) buy = true;
               else if(price < prevPrice) sell = true;
               else { buy = true; }
              }
            prevPrice = price;

            while(bi > 0 && (ulong)ticks[k].time >= (ulong)t[bi - 1]) bi--;
            if(bi < 0) bi = 0;

            double vol = (ticks[k].volume > 0) ? (double)ticks[k].volume : 1.0;
            int r = (int)((price - pmin) / g_cluster.rowSize);
            if(r < 0) r = 0;
            if(r >= g_cluster.rows) r = g_cluster.rows - 1;
            if(buy) g_cluster.buyV[r] += vol;
            else    g_cluster.sellV[r] += vol;
            g_cluster.totalVol += vol;
            double d = buy ? vol : -vol;
            g_cluster.delta += d;
            if(bi <= bars) g_cluster.barDelta[bi] += d;
           }
        }
     }

   if(!done)
     {
      for(int b = 0; b <= bars; b++)
        {
         double vol = (double)tv[b];
         if(vol <= 0) continue;
         int rLo = (int)((l[b] - pmin) / g_cluster.rowSize);
         int rHi = (int)((h[b] - pmin) / g_cluster.rowSize);
         if(rLo < 0) rLo = 0;
         if(rHi >= g_cluster.rows) rHi = g_cluster.rows - 1;
         if(rHi < rLo) rHi = rLo;
         int cnt = rHi - rLo + 1;
         double buyShare = (c[b] >= ((h[b] + l[b]) * 0.5)) ? 0.6 : 0.4;
         double per = vol / cnt;
         for(int r = rLo; r <= rHi; r++)
           {
            g_cluster.buyV[r]  += per * buyShare;
            g_cluster.sellV[r] += per * (1.0 - buyShare);
           }
         g_cluster.totalVol += vol;
         double d = vol * (buyShare - (1.0 - buyShare));
         g_cluster.delta += d;
         g_cluster.barDelta[b] += d;
        }
     }

   int pocRow = 0;
   double maxRow = 0;
   for(int r = 0; r < g_cluster.rows; r++)
     {
      double v = g_cluster.buyV[r] + g_cluster.sellV[r];
      if(v > maxRow) { maxRow = v; pocRow = r; }
     }
   g_cluster.poc = g_cluster.rowLo[pocRow] + g_cluster.rowSize * 0.5;

   double target = g_cluster.totalVol * 0.70;
   double acc = maxRow;
   int hi = pocRow, lo = pocRow;
   while(acc < target && (hi < g_cluster.rows - 1 || lo > 0))
     {
      double up = (hi < g_cluster.rows - 1) ? g_cluster.buyV[hi + 1] + g_cluster.sellV[hi + 1] : -1;
      double dn = (lo > 0) ? g_cluster.buyV[lo - 1] + g_cluster.sellV[lo - 1] : -1;
      if(up >= dn) { hi++; acc += up; }
      else         { lo--; acc += dn; }
     }
   g_cluster.vah = g_cluster.rowLo[hi] + g_cluster.rowSize;
   g_cluster.val = g_cluster.rowLo[lo];

   double dNorm = (g_cluster.totalVol > 0) ? g_cluster.delta / g_cluster.totalVol : 0;
   double up = 0.5 + 0.30 * dNorm;
   double ll = l[ArrayMinimum(l, 0, MathMin(10, need))];
   double hh = h[ArrayMaximum(h, 0, MathMin(10, need))];
   if(l[0] <= ll + g_atr * 0.05 && g_cluster.barDelta[0] > 0) up += 0.10;
   if(h[0] >= hh - g_atr * 0.05 && g_cluster.barDelta[0] < 0) up -= 0.10;
   if(c[0] > g_cluster.vah) up += 0.05;
   if(c[0] < g_cluster.val) up -= 0.05;
   if(up < 0.05) up = 0.05;
   if(up > 0.95) up = 0.95;
   g_cluster.probUp = up;
  }
//+------------------------------------------------------------------+
void BuildHorizontalLevels(const int need, const double &h[], const double &l[], const datetime &t[])
  {
   double tol = g_atr * InpLevelTolATR;

   int ph[], pl[];
   FindPivots(need, h, l, ph, pl);

   CollectLevels(ph, h, t, tol, -1);
   CollectLevels(pl, l, t, tol, 1);
  }
//+------------------------------------------------------------------+
void FindPivots(const int need, const double &h[], const double &l[], int &ph[], int &pl[])
  {
   ArrayResize(ph, 0);
   ArrayResize(pl, 0);
   int p = InpPivotPeriod;
   for(int i = p + 1; i < need - p; i++)
     {
      bool isH = true, isL = true;
      for(int k = 1; k <= p; k++)
        {
         if(h[i] < h[i - k] || h[i] <= h[i + k]) isH = false;
         if(l[i] > l[i + k] || l[i] >= l[i - k]) isL = false;
         if(!isH && !isL) break;
        }
      if(isH) { int n = ArraySize(ph); ArrayResize(ph, n + 1); ph[n] = i; }
      if(isL) { int n = ArraySize(pl); ArrayResize(pl, n + 1); pl[n] = i; }
     }
  }
//+------------------------------------------------------------------+
void CollectLevels(const int &pivots[], const double &price[], const datetime &t[],
                   const double tol, const int type)
  {
   int n = ArraySize(pivots);
   if(n == 0) return;
   int order[];
   ArrayResize(order, n);
   for(int i = 0; i < n; i++) order[i] = i;
   for(int i = 0; i < n - 1; i++)
      for(int j = i + 1; j < n; j++)
         if(price[pivots[order[j]]] < price[pivots[order[i]]])
           { int tmp = order[i]; order[i] = order[j]; order[j] = tmp; }

   int start = 0;
   while(start < n)
     {
      int end = start;
      double sum = price[pivots[order[start]]];
      int recent = pivots[order[start]];
      while(end + 1 < n && price[pivots[order[end + 1]]] - price[pivots[order[start]]] <= tol)
        {
         end++;
         sum += price[pivots[order[end]]];
         if(pivots[order[end]] < recent) recent = pivots[order[end]];
        }
      int count = end - start + 1;
      if(count >= InpMinTouches)
        {
         if(g_levelCount < 200)
           {
            ArrayResize(g_levels, g_levelCount + 1);
            g_levels[g_levelCount].price = sum / count;
            g_levels[g_levelCount].type = type;
            g_levels[g_levelCount].touches = count;
            g_levels[g_levelCount].lastTouch = t[recent];
            g_levels[g_levelCount].breakProb = 0.5;
            g_levels[g_levelCount].isSlant = false;
            g_levels[g_levelCount].slope = 0;
            g_levels[g_levelCount].anchorIdx = recent;
            g_levelCount++;
           }
        }
      start = end + 1;
     }
  }
//+------------------------------------------------------------------+
void BuildSlantLevels(const int need, const double &h[], const double &l[], const datetime &t[])
  {
   double tol = g_atr * InpLevelTolATR;
   int ph[], pl[];
   FindPivots(need, h, l, ph, pl);

   SlantFromPivots(ph, h, tol, need, t, -1);
   SlantFromPivots(pl, l, tol, need, t, 1);
  }
//+------------------------------------------------------------------+
void SlantFromPivots(const int &pivots[], const double &price[], const double tol,
                     const int need, const datetime &t[], const int type)
  {
   int n = ArraySize(pivots);
   int maxPairs = 2;
   for(int pr = 0; pr < maxPairs && pr + 1 < n; pr++)
     {
      int i1 = pivots[pr];
      int i2 = pivots[pr + 1];
      if(i2 - i1 < 3) continue;
      double slope = (price[i1] - price[i2]) / (double)(i2 - i1);
      if(MathAbs(slope) > g_atr * 0.6) continue;

      int touches = 0;
      for(int b = i2; b >= 0; b--)
        {
         double lv = price[i2] + slope * (double)(i2 - b);
         if(MathAbs(price[b] - lv) <= tol) touches++;
        }
      if(touches < MathMax(2, InpMinTouches - 1)) continue;

      if(g_levelCount < 200)
        {
         ArrayResize(g_levels, g_levelCount + 1);
         g_levels[g_levelCount].price = price[i2];
         g_levels[g_levelCount].type = type;
         g_levels[g_levelCount].touches = touches;
         g_levels[g_levelCount].lastTouch = t[i1];
         g_levels[g_levelCount].breakProb = 0.5;
         g_levels[g_levelCount].isSlant = true;
         g_levels[g_levelCount].slope = slope;
         g_levels[g_levelCount].anchorIdx = i2;
         g_levelCount++;
        }
     }
  }
//+------------------------------------------------------------------+
void AssessLevels(const int need, const double &h[], const double &l[], const double &c[])
  {
   double tol = g_atr * InpLevelTolATR;
   double dNorm = (g_cluster.totalVol > 0) ? g_cluster.delta / g_cluster.totalVol : 0;

   for(int i = 0; i < g_levelCount; i++)
     {
      int approaches = 0;
      int scan = MathMin(60, need - 1);
      for(int b = 1; b <= scan; b++)
        {
         if(g_levels[i].type == 1 && l[b] <= g_levels[i].price + tol) approaches++;
         if(g_levels[i].type == -1 && h[b] >= g_levels[i].price - tol) approaches++;
        }

      double strength = 0.50 + 0.05 * MathMin(g_levels[i].touches, 6);
      if(approaches >= 3) strength -= 0.03 * (approaches - 2);
      if(g_levels[i].type == 1) strength += 0.20 * dNorm;
      else                      strength -= 0.20 * dNorm;

      double dist = MathAbs(c[0] - g_levels[i].price);
      if(dist > 0 && dist < g_atr * 0.2)
         strength -= 0.05;

      if(strength < 0.05) strength = 0.05;
      if(strength > 0.95) strength = 0.95;
      g_levels[i].breakProb = 1.0 - strength;
     }

   int kept = 0;
   bool used[];
   ArrayResize(used, g_levelCount);
   for(int j = 0; j < g_levelCount; j++) used[j] = false;

   for(int k = 0; k < g_levelCount && kept < InpMaxLevels; k++)
     {
      double minDist = DBL_MAX;
      int best = -1;
      for(int j = 0; j < g_levelCount; j++)
        {
         if(used[j]) continue;
         double d = MathAbs(c[0] - g_levels[j].price);
         if(d < minDist) { minDist = d; best = j; }
        }
      if(best < 0) break;
      used[best] = true;
      SLevel tmp = g_levels[kept];
      g_levels[kept] = g_levels[best];
      g_levels[best] = tmp;
      kept++;
     }
   for(int i = kept; i < g_levelCount; i++) g_levels[i].touches = -1;
   g_levelCount = kept;
  }
//+------------------------------------------------------------------+
void DrawAll(const int need, const double &h[], const double &l[], const double &c[],
             const datetime &t[], const long &tv[])
  {
   ObjectsDeleteAll(0, PFX + "LVL_");
   ObjectsDeleteAll(0, PFX + "PANEL_");
   ObjectsDeleteAll(0, PFX + "CL_");
   ObjectsDeleteAll(0, PFX + "TXT_");

   datetime now = t[0];
   int ps = PeriodSeconds();

   for(int i = 0; i < g_levelCount; i++)
     {
      if(g_levels[i].touches < 0) continue;
      SLevel lv = g_levels[i];
      string nm = PFX + "LVL_" + IntegerToString(i);
      color col = (lv.type == 1) ? InpColorSupport : InpColorResist;
      ENUM_LINE_STYLE st = (lv.breakProb > 0.6) ? STYLE_DOT : STYLE_SOLID;
      int wd = (lv.breakProb < 0.4) ? 2 : 1;

      if(lv.isSlant)
        {
         int a = MathMin(lv.anchorIdx, need - 1);
         datetime t1 = t[a];
         double p1 = lv.price + lv.slope * (double)(lv.anchorIdx - a);
         datetime t2 = now + 6 * ps;
         double p2 = lv.price + lv.slope * (double)(lv.anchorIdx);
         ObjectCreate(0, nm, OBJ_TREND, 0, t1, p1, t2, p2);
         ObjectSetInteger(0, nm, OBJPROP_RAY_RIGHT, true);
         col = InpColorSlant;
        }
      else
        {
         ObjectCreate(0, nm, OBJ_HLINE, 0, 0, lv.price);
        }
      ObjectSetInteger(0, nm, OBJPROP_COLOR, col);
      ObjectSetInteger(0, nm, OBJPROP_STYLE, st);
      ObjectSetInteger(0, nm, OBJPROP_WIDTH, wd);
      ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
      ObjectSetInteger(0, nm, OBJPROP_BACK, true);

      string tag = (lv.type == 1) ? "S" : "R";
      string act = (lv.breakProb >= 0.5) ? "ПРОБОЙ" : "ОТБОЙ";
      double prob = (lv.breakProb >= 0.5) ? lv.breakProb : (1.0 - lv.breakProb);
      string txt = StringFormat("%s %.*f  x%d  %s %.0f%%",
                                tag, _Digits, lv.price, lv.touches, act, prob * 100);
      string tn = PFX + "TXT_" + IntegerToString(i);
      ObjectCreate(0, tn, OBJ_TEXT, 0, now + 1 * ps, lv.price);
      ObjectSetString(0, tn, OBJPROP_TEXT, txt);
      ObjectSetInteger(0, tn, OBJPROP_COLOR, col);
      ObjectSetInteger(0, tn, OBJPROP_FONTSIZE, 8);
      ObjectSetInteger(0, tn, OBJPROP_ANCHOR, ANCHOR_LEFT);
      ObjectSetInteger(0, tn, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, tn, OBJPROP_HIDDEN, true);
     }

   if(!InpShowPanel) return;

   int panelBars = 30;
   datetime left = now + 2 * ps;

   double maxRow = 0;
   for(int r = 0; r < g_cluster.rows; r++)
     {
      double v = g_cluster.buyV[r] + g_cluster.sellV[r];
      if(v > maxRow) maxRow = v;
     }

   for(int r = 0; r < g_cluster.rows; r++)
     {
      double v = g_cluster.buyV[r] + g_cluster.sellV[r];
      if(v <= 0 || maxRow <= 0) continue;
      double share = v / maxRow;
      int wBars = 2 + (int)(24 * share);
      string nm = PFX + "CL_" + IntegerToString(r);
      ObjectCreate(0, nm, OBJ_RECTANGLE, 0,
                   left, g_cluster.rowLo[r],
                   left + wBars * ps, g_cluster.rowLo[r] + g_cluster.rowSize);
      color col;
      if(g_cluster.rowLo[r] <= g_cluster.poc && g_cluster.poc < g_cluster.rowLo[r] + g_cluster.rowSize)
         col = InpColorPOC;
      else
         col = (g_cluster.buyV[r] >= g_cluster.sellV[r]) ? InpColorBuy : InpColorSell;
      ObjectSetInteger(0, nm, OBJPROP_COLOR, col);
      ObjectSetInteger(0, nm, OBJPROP_FILL, true);
      ObjectSetInteger(0, nm, OBJPROP_BACK, false);
      ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
     }

   string vaH = PFX + "PANEL_VAH";
   ObjectCreate(0, vaH, OBJ_TREND, 0, left, g_cluster.vah, left + panelBars * ps, g_cluster.vah);
   ObjectSetInteger(0, vaH, OBJPROP_COLOR, clrSilver);
   ObjectSetInteger(0, vaH, OBJPROP_STYLE, STYLE_DOT);
   ObjectSetInteger(0, vaH, OBJPROP_RAY_RIGHT, false);
   ObjectSetInteger(0, vaH, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, vaH, OBJPROP_HIDDEN, true);

   string vaL = PFX + "PANEL_VAL";
   ObjectCreate(0, vaL, OBJ_TREND, 0, left, g_cluster.val, left + panelBars * ps, g_cluster.val);
   ObjectSetInteger(0, vaL, OBJPROP_COLOR, clrSilver);
   ObjectSetInteger(0, vaL, OBJPROP_STYLE, STYLE_DOT);
   ObjectSetInteger(0, vaL, OBJPROP_RAY_RIGHT, false);
   ObjectSetInteger(0, vaL, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, vaL, OBJPROP_HIDDEN, true);

   string mode = g_cluster.fromTicks ? "тики" : "оценка по барам";
   PanelLabel(0, StringFormat("Кластерный анализ: %d баров (%s)", g_cluster.bars, mode));
   PanelLabel(1, StringFormat("POC: %.*f", _Digits, g_cluster.poc));
   PanelLabel(2, StringFormat("VA:  %.*f - %.*f", _Digits, g_cluster.val, _Digits, g_cluster.vah));
   PanelLabel(3, StringFormat("Дельта: %+.0f из %.0f", g_cluster.delta, g_cluster.totalVol));
   PanelLabel(4, StringFormat("Вероятность: ^%.0f%%  v%.0f%%",
                              g_cluster.probUp * 100, (1.0 - g_cluster.probUp) * 100));
   int nearIdx = -1;
   double nearDist = DBL_MAX;
   for(int i = 0; i < g_levelCount; i++)
     {
      if(g_levels[i].touches < 0) continue;
      double d = MathAbs(c[0] - g_levels[i].price);
      if(d < nearDist) { nearDist = d; nearIdx = i; }
     }
   if(nearIdx >= 0 && nearDist < g_atr * 2.0)
     {
      string act = (g_levels[nearIdx].breakProb >= 0.5) ? "пробой" : "отбой";
      double prob = (g_levels[nearIdx].breakProb >= 0.5)
                    ? g_levels[nearIdx].breakProb : (1.0 - g_levels[nearIdx].breakProb);
      PanelLabel(5, StringFormat("Ближний уровень: %s %.0f%%", act, prob * 100));
     }
  }
//+------------------------------------------------------------------+
void PanelLabel(const int line, const string text)
  {
   string nm = PFX + "PANEL_L" + IntegerToString(line);
   ObjectCreate(0, nm, OBJ_LABEL, 0, 0, 0);
   ObjectSetInteger(0, nm, OBJPROP_CORNER, CORNER_RIGHT_UPPER);
   ObjectSetInteger(0, nm, OBJPROP_ANCHOR, ANCHOR_RIGHT_UPPER);
   ObjectSetInteger(0, nm, OBJPROP_XDISTANCE, InpPanelXOffset + 36 * 15);
   ObjectSetInteger(0, nm, OBJPROP_YDISTANCE, 18 + line * 15);
   ObjectSetString(0, nm, OBJPROP_TEXT, text);
   ObjectSetInteger(0, nm, OBJPROP_COLOR, InpColorText);
   ObjectSetInteger(0, nm, OBJPROP_FONTSIZE, 9);
   ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
  }
//+------------------------------------------------------------------+
void CheckAlerts(const double price)
  {
   if(!InpAlerts) return;
   static datetime lastAlertTime = 0;
   if(TimeCurrent() - lastAlertTime < PeriodSeconds()) return;

   for(int i = 0; i < g_levelCount; i++)
     {
      if(g_levels[i].touches < 0) continue;
      double dist = MathAbs(price - g_levels[i].price);
      if(dist > g_atr * InpAlertDistATR) continue;
      string act = (g_levels[i].breakProb >= 0.5) ? "ПРОБОЙ" : "ОТБОЙ";
      double prob = (g_levels[i].breakProb >= 0.5)
                    ? g_levels[i].breakProb : (1.0 - g_levels[i].breakProb);
      Alert(StringFormat("%s: цена у уровня %.*f, ожидается %s (%.0f%%)",
                         _Symbol, _Digits, g_levels[i].price, act, prob * 100));
      lastAlertTime = TimeCurrent();
      break;
     }
  }
//+------------------------------------------------------------------+
