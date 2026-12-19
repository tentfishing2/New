//+------------------------------------------------------------------+
//|                                             ClusterLevelsPro.mq5 |
//|  Premium S/R + cluster analytics + entry signals, v3.00          |
//|                                                                  |
//|  - Автоматические горизонтальные уровни S/R по пивотам           |
//|  - Косые трендовые уровни                                        |
//|  - Психологические (круглые) уровни                              |
//|  - Вероятность ПРОБОЙ/ОТБОЙ для каждого уровня                   |
//|  - Пробитые уровни меняют роль (R<->S)                           |
//|  - Зоны спроса/предложения (тонкая подсветка под барами)         |
//|  - СТРЕЛКИ ВХОДА: отбой от сильного уровня с абсорбцией дельты,  |
//|    подтверждённый пробой. Тултип стрелки: причина + SL/TP        |
//|  - Кластерный анализ: профиль объёма, POC, VA, дельта            |
//|  - Премиальная текстовая панель                                  |
//|  - Алерты: подход, подтверждённый пробой, новый сигнал           |
//|                                                                  |
//|  Стили линий:                                                    |
//|   цельная толстая  - сильный уровень (ожидается отбой)           |
//|   цельная тонкая   - средний уровень                             |
//|   пунктир          - слабый уровень (вероятен пробой)            |
//|   серый штриховой  - пробитый уровень (роли поменялись)          |
//+------------------------------------------------------------------+
#property copyright "Cluster Levels Pro"
#property version   "6.20"
#property indicator_chart_window
#property indicator_plots 0

input group "=== Уровни поддержки/сопротивления ==="
input int    InpPivotPeriod    = 5;       // Период пивота (5-8: меньше = больше уровней)
input int    InpLookbackBars   = 400;     // Глубина поиска уровней, баров
input double InpLevelTolATR    = 0.35;    // Допуск уровня, доли ATR
input int    InpMinTouches     = 2;       // Минимум касаний для уровня
input int    InpMaxLevels      = 12;      // Максимум уровней
input bool   InpShowRound      = true;    // Психологические (круглые) уровни
input group "=== Косые уровни ==="
input bool   InpShowSlants     = true;    // Строить косые (трендовые) уровни
input double InpMaxSlopeATR    = 0.60;    // Максимальный наклон, ATR/бар
input group "=== Сигналы входа ==="
input bool   InpShowSignals    = true;    // Стрелки точек входа
input int    InpSignalLookback = 150;     // Глубина поиска сигналов, баров
input int    InpMaxSignals     = 25;      // Максимум стрелок на графике
input double InpSignalStrMin   = 0.48;    // Мин. сила уровня для отбоя (0..1)
input color  InpColorBuyArrow  = C'60,190,140';    // Стрелка покупки
input color  InpColorSellArrow = C'225,110,110';   // Стрелка продажи
input bool   InpShowZones      = true;    // Зоны спроса/предложения
input double InpZoneATR        = 0.25;    // Полутолщина зоны, доли ATR
input group "=== Структура рынка (SMC) ==="
input bool   InpShowBOS        = true;    // BOS / CHoCH разметка структуры
input bool   InpShowSweeps     = true;    // Снятия ликвидности (свипы)
input int    InpStructLookback = 200;     // Глубина разметки структуры, баров
input int    InpMaxStruct      = 8;       // Максимум меток BOS/CHoCH
input group "=== Старшие таймфреймы ==="
input bool   InpShowHTF        = true;    // Бейджи тренда старших ТФ (слева сверху)
input bool   InpFilterHTF      = true;    // Не брать сигналы против старшего ТФ
input group "=== Кластерный анализ ==="
input bool   InpUseRealTicks   = true;    // Реальные тики (точная дельта)
input int    InpClusterBars    = 60;      // Баров в профиле
input int    InpClusterRows    = 24;      // Строк профиля по цене
input group "=== Отображение ==="
input color  InpColorSupport   = C'70,115,185';    // Поддержка
input color  InpColorResist    = C'200,115,115';   // Сопротивление
input color  InpColorSlant     = C'175,155,105';   // Косые уровни
input color  InpColorRound     = C'90,105,135';    // Круглые уровни
input color  InpColorBroken    = C'85,95,115';     // Пробитые уровни
input color  InpColorText      = C'165,185,215';   // Основной текст
input color  InpColorBull      = C'75,185,135';    // Бычий акцент
input color  InpColorBear      = C'225,115,115';   // Медвежий акцент
input int    InpLabelFontSize  = 7;       // Размер подписей уровней
input bool   InpGradientBG     = true;    // Градиентный фон (премиум)
input group "=== Доп. анализ ==="
input bool   InpShowImbalance  = true;    // Дисбалансы (FVG)
input bool   InpShowDiverg     = true;    // Дивергенции дельты
input bool   InpShowReversals  = true;    // Мультифакторные развороты (золотые стрелки)
input int    InpRevScoreMin    = 2;       // Мин. число факторов разворота (2-4)
input group "=== Риск и торговля ==="
input double InpRiskPercent    = 1.0;     // Риск на сделку, % от депозита
input double InpDeposit        = 0;       // Депозит для расчёта (0 = баланс счёта)
input bool   InpSounds         = true;    // Звуковые уведомления
input string InpRadarSymbols   = "EURUSD,GBPUSD,XAUUSD,USDJPY"; // Радар инструментов
input group "=== Алерты ==="
input bool   InpAlerts         = false;   // Включить алерты
input double InpAlertDistATR   = 0.25;    // Дистанция подхода, доли ATR
input bool   InpAlertBreak     = true;    // Алерт на подтверждённый пробой
input bool   InpAlertSignal    = true;    // Алерт на новую точку входа

#define PFX "CLP_"
#define MAX_STORED 256

struct SLevel
  {
   double            price;
   int               type;        // 1 поддержка, -1 сопротивление
   int               origType;    // исходная роль до пробоя
   int               touches;
   datetime          lastTouch;
   double            strength;    // 0..1, вероятность удержать
   double            breakProb;   // 0..1, вероятность пробоя
   bool              isSlant;
   bool              broken;
   bool              isRound;
   double            slope;
   int               anchorIdx;
  };

struct SSignal
  {
   datetime          time;
   double            price;
   int               dir;         // 1 buy, -1 sell
   string            reason;
   double            sl;
   double            tp;
   int               bar;         // серия-индекс бара сигнала
  };

struct SCluster
  {
   double            poc;
   double            vah;
   double            val;
   double            delta;
   double            totalVol;
   double            lastDelta;
   double            avgBarVol;
   double            barDelta[];
   double            rowBuy[];
   double            rowSell[];
   double            rowLo[];
   int               rows;
   double            rowSize;
   double            pmin;
   int               bars;
   double            probUp;
   bool              fromTicks;
  };

struct SStruct
  {
   datetime          t0;
   double            p0;
   datetime          t1;
   double            p1;
   int               dir;         // 1 - бычий пробой, -1 - медвежий
   bool              choch;
  };

struct SSweep
  {
   datetime          time;
   double            price;
   int               dir;         // -1 - сняли хаи (медвежий свип), 1 - сняли лои
  };

struct SFVG
  {
   datetime          t1;
   datetime          t2;
   double            p1;
   double            p2;
   int               dir;         // 1 - бычий дисбаланс, -1 - медвежий
  };

SLevel   g_levels[];
int      g_levelCount = 0;
SSignal  g_signals[];
int      g_signalCount = 0;
SStruct  g_structEvents[];
int      g_structCount = 0;
SSweep   g_sweeps[];
int      g_sweepCount = 0;
SCluster g_cluster;
double   g_atr = 0.0;
datetime g_lastBarTime = 0;
datetime g_lastRun = 0;
string   g_breakAlert = "";
string   g_signalAlert = "";
datetime g_breakAlertBar = 0;
datetime g_signalAlertBar = 0;
datetime g_approachAlertBar = 0;

ENUM_TIMEFRAMES g_htfTf[4] = {PERIOD_M15, PERIOD_H1, PERIOD_H4, PERIOD_D1};
int      g_htfHandle[4];
bool     g_htfUse[4];
int      g_htfTrend[4];
SSignal  g_scalps[];
int      g_scalpCount = 0;
SSignal  g_hidden[];
int      g_hiddenCount = 0;
SFVG     g_fvg[];
int      g_fvgCount = 0;
SSignal  g_divs[];
int      g_divCount = 0;
string   g_newsText = "";
datetime g_newsAt = 0;
int      g_newsLevel = 0;
datetime g_busy[];
int      g_busyCount = 0;
SSignal  g_revs[];
int      g_revCount = 0;
double   g_normSpread = 0;
string   g_sessionStr = "";
bool     g_liquidOK = true;
int      g_statWin = 0;
int      g_statTotal = 0;
double   g_statRR = 0;
int      g_radarHandle[4];
string   g_radarNames[4];
int      g_radarCount = 0;
double   g_radarTrend[4];
double   g_radarCorr[4];
double   g_maxTickVol = 0;
int      g_tickCount = 0;
bool     g_bigTrade = false;
double   g_bigTradePrice = 0;
datetime g_bigTradeTime = 0;

double   g_pPrice[MAX_STORED];
int      g_pOrigType[MAX_STORED];
int      g_pCount = 0;

//+------------------------------------------------------------------+
int OnInit()
  {
   IndicatorSetString(INDICATOR_SHORTNAME, "ClusterLevels Pro");

   ChartSetInteger(0, CHART_MODE, CHART_CANDLES);
   ChartSetInteger(0, CHART_SHOW_GRID, false);
   ChartSetInteger(0, CHART_SHOW_PERIOD_SEP, true);
   ChartSetInteger(0, CHART_SHIFT, true);
   ChartSetInteger(0, CHART_SHOW_OBJECT_DESCR, false);
   ChartSetInteger(0, CHART_SHOW_VOLUMES, CHART_VOLUME_HIDE);
   ChartSetInteger(0, CHART_SCALE, 3);

   ChartSetInteger(0, CHART_COLOR_BACKGROUND, C'4,7,13');
   ChartSetInteger(0, CHART_COLOR_FOREGROUND, C'150,165,190');
   ChartSetInteger(0, CHART_COLOR_GRID, C'25,35,55');
   ChartSetInteger(0, CHART_COLOR_CHART_UP, C'0,200,120');
   ChartSetInteger(0, CHART_COLOR_CHART_DOWN, C'235,80,80');
   ChartSetInteger(0, CHART_COLOR_CANDLE_BULL, C'0,175,110');
   ChartSetInteger(0, CHART_COLOR_CANDLE_BEAR, C'220,85,85');
   ChartSetInteger(0, CHART_COLOR_CHART_LINE, C'120,140,170');
   ChartSetInteger(0, CHART_COLOR_BID, C'90,110,150');
   ChartSetInteger(0, CHART_COLOR_ASK, C'150,95,95');
   ChartSetInteger(0, CHART_COLOR_STOP_LEVEL, C'110,120,140');

   if(InpGradientBG) UpdateBackground();

   for(int i = 0; i < 4; i++)
     {
      g_htfHandle[i] = INVALID_HANDLE;
      g_htfUse[i] = false;
      g_htfTrend[i] = 0;
      if(PeriodSeconds(g_htfTf[i]) > PeriodSeconds(_Period))
        {
         g_htfHandle[i] = iMA(_Symbol, g_htfTf[i], 50, 0, MODE_EMA, PRICE_CLOSE);
         g_htfUse[i] = (g_htfHandle[i] != INVALID_HANDLE);
        }
     }

   g_radarCount = 0;
   string parts[];
   int np = StringSplit(InpRadarSymbols, ',', parts);
   for(int i = 0; i < np && g_radarCount < 4; i++)
     {
      string sym = parts[i];
      StringTrimLeft(sym);
      StringTrimRight(sym);
      if(sym == "" || sym == _Symbol) continue;
      int hnd = iMA(sym, PERIOD_CURRENT, 50, 0, MODE_EMA, PRICE_CLOSE);
      if(hnd == INVALID_HANDLE) continue;
      g_radarHandle[g_radarCount] = hnd;
      g_radarNames[g_radarCount] = sym;
      g_radarTrend[g_radarCount] = 0;
      g_radarCorr[g_radarCount] = 0;
      g_radarCount++;
     }
   return(INIT_SUCCEEDED);
  }
//+------------------------------------------------------------------+
void OnDeinit(const int reason)
  {
   ObjectsDeleteAll(0, PFX);
   for(int i = 0; i < 4; i++)
      if(g_htfHandle[i] != INVALID_HANDLE) IndicatorRelease(g_htfHandle[i]);
   for(int i = 0; i < g_radarCount; i++)
      if(g_radarHandle[i] != INVALID_HANDLE) IndicatorRelease(g_radarHandle[i]);
   ChartRedraw();
  }
//+------------------------------------------------------------------+
void OnChartEvent(const int id, const long &lparam, const double &dparam, const string &sparam)
  {
   if(id == CHARTEVENT_CHART_CHANGE && InpGradientBG) UpdateBackground();
  }
//+------------------------------------------------------------------+
//| Градиентный фон: ресурс-битмап на весь график, за барами         |
//+------------------------------------------------------------------+
void UpdateBackground()
  {
   int w = (int)ChartGetInteger(0, CHART_WIDTH_IN_PIXELS);
   int hpx = (int)ChartGetInteger(0, CHART_HEIGHT_IN_PIXELS);
   if(w <= 0 || hpx <= 0) return;

   static int lastW = 0;
   static int lastH = 0;
   if(w == lastW && hpx == lastH) return;
   lastW = w;
   lastH = hpx;

   uint pixels[];
   if(ArrayResize(pixels, w * hpx) != w * hpx) return;

   int rT = 13, gT = 23, bT = 42;
   int rB = 4,  gB = 7,  bB = 13;
   for(int y = 0; y < hpx; y++)
     {
      double k = (double)y / (double)hpx;
      double kk = 1.0 - (1.0 - k) * (1.0 - k);
      int r = (int)(rT + (rB - rT) * kk);
      int g = (int)(gT + (gB - gT) * kk);
      int b = (int)(bT + (bB - bT) * kk);
      uint row = (uint)((b << 16) | (g << 8) | r);
      for(int x = 0; x < w; x++)
         pixels[y * w + x] = row;
     }

   if(!ResourceCreate(PFX + "BG", pixels, w, hpx, 0, 0, w, (ENUM_COLOR_FORMAT)0)) return;

   string nm = PFX + "BGBMP";
   ObjectCreate(0, nm, OBJ_BITMAP_LABEL, 0, 0, 0);
   ObjectSetString(0, nm, OBJPROP_BMPFILE, 0, "::" + PFX + "BG");
   ObjectSetString(0, nm, OBJPROP_BMPFILE, 1, "::" + PFX + "BG");
   ObjectSetInteger(0, nm, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, nm, OBJPROP_XDISTANCE, 0);
   ObjectSetInteger(0, nm, OBJPROP_YDISTANCE, 0);
   ObjectSetInteger(0, nm, OBJPROP_BACK, true);
   ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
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
   if(rates_total < InpPivotPeriod * 2 + 30)
      return(rates_total);

   datetime bt = (datetime)SeriesInfoInteger(_Symbol, _Period, SERIES_LASTBAR_DATE);
   datetime now = TimeCurrent();
   if(bt != g_lastBarTime || now - g_lastRun >= 2)
     {
      g_lastBarTime = bt;
      g_lastRun = now;
      UpdateAll(rates_total, time, open, high, low, close, tick_volume);
     }
   return(rates_total);
  }
//+------------------------------------------------------------------+
void UpdateAll(const int rates_total,
               const datetime &time[],
               const double &open[],
               const double &high[],
               const double &low[],
               const double &close[],
               const long &tick_volume[])
  {
   int need = MathMin(rates_total, InpLookbackBars + InpPivotPeriod + 60);

   double h[], l[], c[], o[];
   long   tv[];
   datetime t[];
   ArraySetAsSeries(h, true);
   ArraySetAsSeries(l, true);
   ArraySetAsSeries(c, true);
   ArraySetAsSeries(o, true);
   ArraySetAsSeries(t, true);
   ArraySetAsSeries(tv, true);

   if(CopyHigh(_Symbol, _Period, 0, need, h) < need) return;
   if(CopyLow(_Symbol, _Period, 0, need, l)  < need) return;
   if(CopyClose(_Symbol, _Period, 0, need, c) < need) return;
   if(CopyOpen(_Symbol, _Period, 0, need, o) < need) return;
   if(CopyTime(_Symbol, _Period, 0, need, t) < need) return;
   if(CopyTickVolume(_Symbol, _Period, 0, need, tv) < need) return;

   g_atr = 0.0;
   int atrBars = MathMin(14, need - 1);
   for(int i = 1; i <= atrBars; i++)
      g_atr += (h[i] - l[i]);
   if(atrBars > 0) g_atr /= atrBars;
   if(g_atr <= 0) g_atr = (h[0] - l[0]);
   if(g_atr <= 0) return;

   g_levelCount = 0;
   ArrayResize(g_levels, 0);
   g_signalCount = 0;
   ArrayResize(g_signals, 0);
   g_structCount = 0;
   ArrayResize(g_structEvents, 0);
   g_sweepCount = 0;
   ArrayResize(g_sweeps, 0);
   g_scalpCount = 0;
   ArrayResize(g_scalps, 0);
   g_hiddenCount = 0;
   ArrayResize(g_hidden, 0);
   g_fvgCount = 0;
   ArrayResize(g_fvg, 0);
   g_divCount = 0;
   ArrayResize(g_divs, 0);
   g_revCount = 0;
   ArrayResize(g_revs, 0);
   g_maxTickVol = 0;
   g_tickCount = 0;
   g_bigTrade = false;

   if(InpGradientBG) UpdateBackground();

   BuildCluster(need, h, l, c, t, tv);
   BuildHorizontalLevels(need, h, l, t);
   if(InpShowSlants) BuildSlantLevels(need, h, l, t);
   if(InpShowRound)  BuildRoundLevels(need, h, l);
   AssessLevels(need, h, l, c, t);
   if(InpShowZones)  DrawZones(need, t);
   if(InpShowBOS || InpShowSweeps) FindStructure(need, h, l, c, t);
   if(InpShowSignals) FindSignals(need, o, h, l, c, t);
   FindHidden(need, h, l, c, t);
   FindScalps(need, o, h, l, c, t);
   if(InpShowImbalance) FindImbalance(need, h, l, t);
   if(InpShowDiverg) FindDivergence(need, h, l, t);
   if(InpShowReversals) FindReversals(need, o, h, l, c, t);
   FindFVGEntries(need, o, h, l, c, t);
   ComputeStats(h, l);
   UpdateSession();
   UpdateSpread();
   UpdateRadar(c);
   UpdateNews();
   DrawLevels(need, t);
   if(InpShowBOS || InpShowSweeps) DrawStructure(t, h, l);
   if(InpShowSignals) DrawSignals(t);
   if(InpShowImbalance) DrawImbalance(t);
   if(InpShowDiverg) DrawDivergence(t);
   if(InpShowReversals) DrawReversals(t);
   DrawHidden(t);
   DrawScalps(t);
   DrawAccum(c[0], t);
   DrawBigTrade(t);
   DrawAdvice(c[0]);
   if(InpShowHTF) DrawHTF();
   CheckAlerts(need, h, l, c);
   ChartRedraw();
  }
//+------------------------------------------------------------------+
//| Кластерный анализ: профиль объёма, POC, VA, дельта               |
//+------------------------------------------------------------------+
void BuildCluster(const int need,
                  const double &h[], const double &l[], const double &c[],
                  const datetime &t[], const long &tv[])
  {
   int bars = MathMin(InpClusterBars, need - 2);
   g_cluster.bars = bars;
   g_cluster.delta = 0;
   g_cluster.totalVol = 0;
   g_cluster.lastDelta = 0;
   g_cluster.avgBarVol = 0;
   g_cluster.poc = 0;
   g_cluster.vah = 0;
   g_cluster.val = 0;
   g_cluster.probUp = 0.5;
   g_cluster.fromTicks = false;

   int rows = MathMax(5, InpClusterRows);
   g_cluster.rows = rows;
   ArrayResize(g_cluster.rowBuy, rows);
   ArrayResize(g_cluster.rowSell, rows);
   ArrayResize(g_cluster.rowLo, rows);
   ArrayInitialize(g_cluster.rowBuy, 0);
   ArrayInitialize(g_cluster.rowSell, 0);

   ArrayResize(g_cluster.barDelta, bars + 1);
   ArrayInitialize(g_cluster.barDelta, 0);

   double pmin = DBL_MAX, pmax = -DBL_MAX;
   for(int b = 0; b <= bars; b++)
     {
      if(h[b] > pmax) pmax = h[b];
      if(l[b] < pmin) pmin = l[b];
     }
   if(pmax <= pmin) pmax = pmin + Point();
   g_cluster.pmin = pmin;
   g_cluster.rowSize = (pmax - pmin) / rows;
   for(int r = 0; r < rows; r++)
      g_cluster.rowLo[r] = pmin + r * g_cluster.rowSize;

   bool done = false;
   if(InpUseRealTicks)
     {
      datetime from = t[MathMin(bars, need - 1)];
      MqlTick ticks[];
      int n = CopyTicksRange(_Symbol, ticks, COPY_TICKS_ALL,
                             (ulong)from * 1000, (ulong)TimeCurrent() * 1000);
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
               else buy = true;
              }
            prevPrice = price;

            while(bi > 0 && (ulong)ticks[k].time >= (ulong)t[bi - 1]) bi--;
            if(bi < 0) bi = 0;

            double vol = (ticks[k].volume > 0) ? (double)ticks[k].volume : 1.0;
            if(vol > g_maxTickVol)
              {
               g_maxTickVol = vol;
               g_bigTradePrice = price;
               g_bigTradeTime = ticks[k].time;
              }
            g_tickCount++;
            int r = (int)((price - pmin) / g_cluster.rowSize);
            if(r < 0) r = 0;
            if(r >= rows) r = rows - 1;
            if(buy) g_cluster.rowBuy[r] += vol;
            else    g_cluster.rowSell[r] += vol;
            g_cluster.totalVol += vol;
            double d = buy ? vol : -vol;
            g_cluster.delta += d;
            if(bi <= bars) g_cluster.barDelta[bi] += d;
           }

         if(g_tickCount > 50 && g_maxTickVol > 15.0 * (g_cluster.totalVol / g_tickCount))
            g_bigTrade = true;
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
         if(rHi >= rows) rHi = rows - 1;
         if(rHi < rLo) rHi = rLo;
         int cnt = rHi - rLo + 1;
         double buyShare = (c[b] >= ((h[b] + l[b]) * 0.5)) ? 0.6 : 0.4;
         double per = vol / cnt;
         for(int r = rLo; r <= rHi; r++)
           {
            g_cluster.rowBuy[r]  += per * buyShare;
            g_cluster.rowSell[r] += per * (1.0 - buyShare);
           }
         g_cluster.totalVol += vol;
         double d = vol * (buyShare - (1.0 - buyShare));
         g_cluster.delta += d;
         g_cluster.barDelta[b] += d;
        }
     }

   int pocRow = 0;
   double maxRow = 0;
   for(int r = 0; r < rows; r++)
     {
      double v = g_cluster.rowBuy[r] + g_cluster.rowSell[r];
      if(v > maxRow) { maxRow = v; pocRow = r; }
     }
   g_cluster.poc = g_cluster.rowLo[pocRow] + g_cluster.rowSize * 0.5;

   double target = g_cluster.totalVol * 0.70;
   double acc = maxRow;
   int hi = pocRow, lo = pocRow;
   while(acc < target && (hi < rows - 1 || lo > 0))
     {
      double up = (hi < rows - 1) ? g_cluster.rowBuy[hi + 1] + g_cluster.rowSell[hi + 1] : -1;
      double dn = (lo > 0) ? g_cluster.rowBuy[lo - 1] + g_cluster.rowSell[lo - 1] : -1;
      if(up >= dn) { hi++; acc += up; }
      else         { lo--; acc += dn; }
     }
   g_cluster.vah = g_cluster.rowLo[hi] + g_cluster.rowSize;
   g_cluster.val = g_cluster.rowLo[lo];

   g_cluster.lastDelta = g_cluster.barDelta[0];
   g_cluster.avgBarVol = (bars > 0) ? g_cluster.totalVol / (bars + 1) : g_cluster.totalVol;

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
//| Поиск пивотов                                                    |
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
void AddLevel(double price, int type, int touches, datetime lastTouch,
              bool isSlant, bool isRound, double slope, int anchorIdx)
  {
   if(g_levelCount >= MAX_STORED) return;
   ArrayResize(g_levels, g_levelCount + 1);
   g_levels[g_levelCount].price = price;
   g_levels[g_levelCount].type = type;
   g_levels[g_levelCount].origType = type;
   g_levels[g_levelCount].touches = touches;
   g_levels[g_levelCount].lastTouch = lastTouch;
   g_levels[g_levelCount].strength = 0.5;
   g_levels[g_levelCount].breakProb = 0.5;
   g_levels[g_levelCount].isSlant = isSlant;
   g_levels[g_levelCount].isRound = isRound;
   g_levels[g_levelCount].broken = false;
   g_levels[g_levelCount].slope = slope;
   g_levels[g_levelCount].anchorIdx = anchorIdx;
   g_levelCount++;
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
         AddLevel(sum / count, type, count, t[recent], false, false, 0, recent);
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
   for(int pr = 0; pr < 2 && pr + 1 < n; pr++)
     {
      int i1 = pivots[pr];
      int i2 = pivots[pr + 1];
      if(i2 - i1 < 3) continue;
      double slope = (price[i1] - price[i2]) / (double)(i2 - i1);
      if(MathAbs(slope) > g_atr * InpMaxSlopeATR) continue;

      int touches = 0;
      for(int b = i2; b >= 0; b--)
        {
         double lv = price[i2] + slope * (double)(i2 - b);
         if(MathAbs(price[b] - lv) <= tol) touches++;
        }
      if(touches < MathMax(2, InpMinTouches - 1)) continue;
      AddLevel(price[i2], type, touches, t[i1], true, false, slope, i2);
     }
  }
//+------------------------------------------------------------------+
//| Психологические круглые уровни                                   |
//+------------------------------------------------------------------+
void BuildRoundLevels(const int need, const double &h[], const double &l[])
  {
   double tol = g_atr * InpLevelTolATR;
   double pmax = h[ArrayMaximum(h, 0, need)];
   double pmin = l[ArrayMinimum(l, 0, need)];
   double base = MathPow(10.0, MathFloor(MathLog10((pmin + pmax) * 0.5)) - 2.0);
   double steps[2];
   steps[0] = base;
   steps[1] = base * 0.5;

   for(int s = 0; s < 2; s++)
     {
      double step = steps[s];
      if(step <= 0) continue;
      double first = MathCeil(pmin / step) * step;
      for(double lv = first; lv <= pmax; lv += step)
        {
         bool nearExisting = false;
         for(int i = 0; i < g_levelCount; i++)
            if(MathAbs(g_levels[i].price - lv) < tol * 0.6) { nearExisting = true; break; }
         if(nearExisting) continue;
         int type = (lv < (pmin + pmax) * 0.5) ? 1 : -1;
         AddLevel(NormalizeDouble(lv, _Digits), type, 1, 0, false, true, 0, 0);
        }
     }
  }
//+------------------------------------------------------------------+
//| Восстановление пробитых уровней из памяти сессии                 |
//+------------------------------------------------------------------+
void LoadBrokenState(const double tol)
  {
   for(int i = 0; i < g_levelCount; i++)
     {
      if(g_levels[i].isRound) continue;
      for(int p = 0; p < g_pCount; p++)
        {
         if(MathAbs(g_pPrice[p] - g_levels[i].price) < tol * 0.4)
           {
            g_levels[i].origType = g_pOrigType[p];
            g_levels[i].type = -g_pOrigType[p];
            g_levels[i].broken = true;
            break;
           }
        }
     }
  }
//+------------------------------------------------------------------+
void SaveBrokenState(const SLevel &lv)
  {
   if(g_pCount >= MAX_STORED) return;
   for(int p = 0; p < g_pCount; p++)
      if(MathAbs(g_pPrice[p] - lv.price) < Point()) return;
   g_pPrice[g_pCount] = lv.price;
   g_pOrigType[g_pCount] = lv.origType;
   g_pCount++;
  }
//+------------------------------------------------------------------+
//| Оценка силы уровней, пробои, отбор                               |
//+------------------------------------------------------------------+
void AssessLevels(const int need, const double &h[], const double &l[],
                  const double &c[], const datetime &t[])
  {
   double tol = g_atr * InpLevelTolATR;
   LoadBrokenState(tol);

   double dNorm = (g_cluster.totalVol > 0) ? g_cluster.delta / g_cluster.totalVol : 0;
   double localSum = 0;
   int localBars = MathMin(10, g_cluster.bars);
   for(int b = 0; b < localBars; b++) localSum += g_cluster.barDelta[b];
   double localNorm = (g_cluster.avgBarVol > 0) ? (localSum / localBars) / g_cluster.avgBarVol : 0;

   g_breakAlert = "";

   for(int i = 0; i < g_levelCount; i++)
     {
      SLevel lv = g_levels[i];

      if(lv.broken)
        {
         g_levels[i].strength = 0.55;
         g_levels[i].breakProb = 0.45;
         continue;
        }

      bool freshBreak = false;
      if(!lv.isSlant && !lv.isRound)
        {
         for(int b = 1; b <= 14 && b < need - 2; b++)
           {
            if(lv.type == -1 && c[b] > lv.price && c[b + 1] <= lv.price) { freshBreak = true; break; }
            if(lv.type == 1  && c[b] < lv.price && c[b + 1] >= lv.price) { freshBreak = true; break; }
           }
        }
      if(freshBreak)
        {
         g_levels[i].broken = true;
         g_levels[i].type = -g_levels[i].type;
         SaveBrokenState(g_levels[i]);
         g_levels[i].strength = 0.55;
         g_levels[i].breakProb = 0.45;
         if(InpAlerts && InpAlertBreak)
           {
            string role = (g_levels[i].type == 1) ? "теперь поддержка" : "теперь сопротивление";
            g_breakAlert = StringFormat("%s: уровень %s ПРОБИТ (%s). Возможна отработка новой роли.",
                                        _Symbol, DoubleToString(g_levels[i].price, _Digits), role);
           }
         continue;
        }

      int approaches = 0;
      int barsNear = 0;
      int scan = MathMin(60, need - 1);
      for(int b = 1; b <= scan; b++)
        {
         if(lv.type == 1 && l[b] <= lv.price + tol) approaches++;
         if(lv.type == -1 && h[b] >= lv.price - tol) approaches++;
         if(MathAbs(c[b] - lv.price) < g_atr * 0.5) barsNear++;
        }

      int age = lv.anchorIdx;
      double strength;
      if(lv.isRound)
         strength = 0.48;
      else
         strength = 0.45 + 0.05 * MathMin(lv.touches, 7);
      if(approaches >= 3) strength -= 0.02 * (approaches - 2);
      if(barsNear >= 12)  strength -= 0.08;
      if(!lv.isSlant && !lv.isRound)
        {
         if(age > 30)      strength -= 0.05 * MathMin((age - 30) / 50.0, 1.0);
         else if(age < 10) strength += 0.04;
        }
      if(lv.type == 1) strength += 0.15 * dNorm + 0.10 * localNorm;
      else             strength -= 0.15 * dNorm + 0.10 * localNorm;

      if(strength < 0.05) strength = 0.05;
      if(strength > 0.95) strength = 0.95;
      g_levels[i].strength = strength;
      g_levels[i].breakProb = 1.0 - strength;
     }

   SelectNearest(c[0], tol);
  }
//+------------------------------------------------------------------+
//| Отбор ближайших уровней со слиянием близких                      |
//+------------------------------------------------------------------+
void SelectNearest(const double price, const double tol)
  {
   int kept = 0;
   bool used[];
   ArrayResize(used, g_levelCount);
   for(int j = 0; j < g_levelCount; j++) used[j] = false;

   while(kept < InpMaxLevels)
     {
      double minDist = DBL_MAX;
      int best = -1;
      for(int j = 0; j < g_levelCount; j++)
        {
         if(used[j]) continue;
         double d = MathAbs(price - g_levels[j].price);
         if(g_levels[j].isRound) d += tol * 1.5;
         if(d < minDist) { minDist = d; best = j; }
        }
      if(best < 0) break;
      used[best] = true;

      bool merged = false;
      for(int k = 0; k < kept; k++)
        {
         if(MathAbs(g_levels[k].price - g_levels[best].price) < tol * 0.6)
           {
            g_levels[k].touches += g_levels[best].touches;
            merged = true;
            break;
           }
        }
      if(merged) continue;

      if(kept != best)
        {
         SLevel tmp = g_levels[kept];
         g_levels[kept] = g_levels[best];
         g_levels[best] = tmp;
        }
      kept++;
     }
   g_levelCount = kept;
   ArrayResize(g_levels, kept);
  }
//+------------------------------------------------------------------+
//| Стрелки входа: отбои от сильных уровней и подтверждённые пробои  |
//+------------------------------------------------------------------+
void FindSignals(const int need,
                 const double &o[], const double &h[], const double &l[],
                 const double &c[], const datetime &t[])
  {
   double tol = g_atr * InpLevelTolATR;
   int lastSigBar[];
   ArrayResize(lastSigBar, g_levelCount);
   for(int i = 0; i < g_levelCount; i++) lastSigBar[i] = -100000;

   int htfFilter = 0;
   if(InpFilterHTF)
     {
      for(int i = 0; i < 4; i++)
        {
         if(g_htfUse[i]) { htfFilter = g_htfTrend[i]; break; }
        }
     }

   int scanFrom = MathMin(InpSignalLookback, need - InpPivotPeriod - 2);

   for(int b = scanFrom; b >= 1; b--)
     {
      for(int i = 0; i < g_levelCount; i++)
        {
         SLevel lv = g_levels[i];
         if(lv.isRound) continue;

         double L = lv.price;
         if(lv.isSlant) L = lv.price + lv.slope * (double)(lv.anchorIdx - b);

         int bDelta = MathMin(b, g_cluster.bars);
         double dBar = g_cluster.barDelta[bDelta];
         bool hasDelta = (b <= g_cluster.bars);

         if(lastSigBar[i] > -50000 && b - lastSigBar[i] < 4) continue;

         if(lv.type == 1 && !lv.broken)
           {
            bool touched = (l[b] <= L + tol * 1.0) && (c[b] > L);
            bool bullish = (c[b] > o[b]) && ((MathMin(o[b], c[b]) - l[b]) >= 0.35 * (h[b] - l[b]));
            bool absorb = !hasDelta || (dBar > 0);
            bool htfOk = (htfFilter >= 0);
            if(touched && bullish && absorb && htfOk && lv.strength >= InpSignalStrMin)
              {
               AddSignal(t[b], l[b], 1,
                         StringFormat("Отбой от поддержки %s: сила %.0f%%, покупки поглотили продажи",
                                      DoubleToString(L, _Digits), lv.strength * 100),
                         L - g_atr * 1.0, L + g_atr * 2.0, b);
               lastSigBar[i] = b;
               continue;
              }
           }

         if(lv.type == -1 && !lv.broken)
           {
            bool touched = (h[b] >= L - tol * 1.0) && (c[b] < L);
            bool bearish = (c[b] < o[b]) && ((h[b] - MathMax(o[b], c[b])) >= 0.35 * (h[b] - l[b]));
            bool absorb = !hasDelta || (dBar < 0);
            bool htfOk = (htfFilter <= 0);
            if(touched && bearish && absorb && htfOk && lv.strength >= InpSignalStrMin)
              {
               AddSignal(t[b], h[b], -1,
                         StringFormat("Отбой от сопротивления %s: сила %.0f%%, продажи поглотили покупки",
                                      DoubleToString(L, _Digits), lv.strength * 100),
                         L + g_atr * 1.0, L - g_atr * 2.0, b);
               lastSigBar[i] = b;
               continue;
              }
           }

         if(!lv.isSlant && !lv.broken)
           {
            bool brokeUp = (lv.type == -1) && (c[b] > L) && (c[b + 1] <= L) && (!hasDelta || dBar > 0);
            bool brokeDn = (lv.type == 1) && (c[b] < L) && (c[b + 1] >= L) && (!hasDelta || dBar < 0);
            if(brokeUp)
              {
               AddSignal(t[b], L, 1,
                         StringFormat("Пробой R %s вверх, дельта подтверждает", DoubleToString(L, _Digits)),
                         L - g_atr * 1.5, L + g_atr * 3.0, b);
               lastSigBar[i] = b;
              }
            else if(brokeDn)
              {
               AddSignal(t[b], L, -1,
                         StringFormat("Пробой S %s вниз, дельта подтверждает", DoubleToString(L, _Digits)),
                         L + g_atr * 1.5, L - g_atr * 3.0, b);
               lastSigBar[i] = b;
              }
           }
        }
     }

   if(g_signalCount > 0 && g_signals[g_signalCount - 1].time == t[1] && InpAlerts && InpAlertSignal)
     {
      string side = (g_signals[g_signalCount - 1].dir == 1) ? "BUY" : "SELL";
      g_signalAlert = StringFormat("%s: сигнал %s @ %s. %s. SL %s / TP %s",
                                   _Symbol, side,
                                   DoubleToString(g_signals[g_signalCount - 1].price, _Digits),
                                   g_signals[g_signalCount - 1].reason,
                                   DoubleToString(g_signals[g_signalCount - 1].sl, _Digits),
                                   DoubleToString(g_signals[g_signalCount - 1].tp, _Digits));
     }
  }
//+------------------------------------------------------------------+
void AddSignal(const datetime time, const double price, const int dir,
               const string reason, const double sl, const double tp, const int bar)
  {
   if(g_signalCount >= InpMaxSignals) return;
   ArrayResize(g_signals, g_signalCount + 1);
   g_signals[g_signalCount].time = time;
   g_signals[g_signalCount].price = price;
   g_signals[g_signalCount].dir = dir;
   g_signals[g_signalCount].reason = reason;
   g_signals[g_signalCount].sl = sl;
   g_signals[g_signalCount].tp = tp;
   g_signals[g_signalCount].bar = bar;
   g_signalCount++;
  }
//+------------------------------------------------------------------+
//| Отрисовка зон спроса/предложения                                 |
//+------------------------------------------------------------------+
void DrawZones(const int need, const datetime &t[])
  {
   ObjectsDeleteAll(0, PFX + "ZONE_");
   datetime now = t[0];
   int ps = PeriodSeconds();
   double half = g_atr * InpZoneATR;

   for(int i = 0; i < g_levelCount && i < 6; i++)
     {
      SLevel lv = g_levels[i];
      if(lv.isSlant) continue;

      color base = (lv.type == 1) ? InpColorSupport : InpColorResist;
      if(lv.broken) base = InpColorBroken;
      if(lv.isRound) base = InpColorRound;

      string nm = PFX + "ZONE_" + IntegerToString(i);
      datetime t1 = (lv.anchorIdx > 0 && lv.anchorIdx < need) ? t[lv.anchorIdx] : t[need - 1];
      ObjectCreate(0, nm, OBJ_RECTANGLE, 0, t1, lv.price - half, now + ps, lv.price + half);
      ObjectSetInteger(0, nm, OBJPROP_COLOR, Darken(base));
      ObjectSetInteger(0, nm, OBJPROP_FILL, true);
      ObjectSetInteger(0, nm, OBJPROP_BACK, true);
      ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
     }
  }
//+------------------------------------------------------------------+
color Darken(const color c)
  {
   int cc = (int)c;
   int r = (cc & 0xFF) / 6;
   int g = ((cc >> 8) & 0xFF) / 6;
   int b = ((cc >> 16) & 0xFF) / 6;
   return((color)((b << 16) | (g << 8) | r));
  }
//+------------------------------------------------------------------+
//| Отрисовка уровней                                                |
//+------------------------------------------------------------------+
void DrawLevels(const int need, const datetime &t[])
  {
   ObjectsDeleteAll(0, PFX + "LVL_");
   ObjectsDeleteAll(0, PFX + "TXT_");

   datetime now = t[0];
   int ps = PeriodSeconds();

   double labelPrice[];
   ArrayResize(labelPrice, g_levelCount);

   for(int i = 0; i < g_levelCount; i++)
     {
      SLevel lv = g_levels[i];
      string tip = WrapText(LevelTooltip(lv));
      string nm = PFX + "LVL_" + IntegerToString(i);
      color col;
      ENUM_LINE_STYLE st;
      int wd;

      if(lv.broken)
        {
         col = InpColorBroken;
         st = STYLE_DASH;
         wd = 1;
        }
      else if(lv.isRound)
        {
         col = InpColorRound;
         st = STYLE_DASHDOT;
         wd = 1;
        }
      else
        {
         col = (lv.type == 1) ? InpColorSupport : InpColorResist;
         if(lv.isSlant) col = InpColorSlant;
         if(lv.breakProb > 0.60)     { st = STYLE_DOT;   wd = 1; }
         else if(lv.breakProb > 0.40){ st = STYLE_SOLID; wd = 1; }
         else                        { st = STYLE_SOLID; wd = 2; }
        }
      if(lv.isSlant) wd = 1;

      double curPrice = lv.price;
      if(lv.isSlant)
        {
         int a = MathMin(lv.anchorIdx, need - 1);
         datetime t1 = t[a];
         double p1 = lv.price + lv.slope * (double)(lv.anchorIdx - a);
         datetime t2 = now + 6 * ps;
         double p2 = lv.price + lv.slope * (double)(lv.anchorIdx);
         ObjectCreate(0, nm, OBJ_TREND, 0, t1, p1, t2, p2);
         ObjectSetInteger(0, nm, OBJPROP_RAY_RIGHT, true);
         curPrice = p2;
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

      labelPrice[i] = curPrice;
     }

   double pmax = ChartGetDouble(0, CHART_PRICE_MAX, 0);
   double pmin = ChartGetDouble(0, CHART_PRICE_MIN, 0);
   double chartH = (double)ChartGetInteger(0, CHART_HEIGHT_IN_PIXELS, 0);
   double pxPerUnit = (pmax > pmin) ? chartH / (pmax - pmin) : 0;
   double minGap = (pxPerUnit > 0) ? 17.0 / pxPerUnit : g_atr * 0.6;

   int ord[];
   ArrayResize(ord, g_levelCount);
   for(int i = 0; i < g_levelCount; i++) ord[i] = i;
   for(int i = 0; i < g_levelCount - 1; i++)
      for(int j = i + 1; j < g_levelCount; j++)
         if(labelPrice[ord[j]] > labelPrice[ord[i]])
           { int tmp = ord[i]; ord[i] = ord[j]; ord[j] = tmp; }

   double prev = pmax - minGap * 0.4;
   for(int k = 0; k < g_levelCount; k++)
     {
      int i = ord[k];
      double y = MathMin(labelPrice[i], prev - minGap);
      if(y < pmin + minGap * 0.3) y = pmin + minGap * 0.3;
      prev = y;

      SLevel lv = g_levels[i];
      string tip = WrapText(LevelTooltip(lv));
      double curPrice = labelPrice[i];
      color col = (lv.type == 1) ? InpColorSupport : InpColorResist;
      if(lv.isSlant) col = InpColorSlant;
      if(lv.broken) col = InpColorBroken;
      if(lv.isRound) col = InpColorRound;

      if(MathAbs(y - curPrice) > minGap * 0.35)
        {
         string cn = PFX + "TXT_C" + IntegerToString(i);
         ObjectCreate(0, cn, OBJ_TREND, 0, now + 1 * ps, curPrice, now + 2 * ps, y);
         ObjectSetInteger(0, cn, OBJPROP_COLOR, col);
         ObjectSetInteger(0, cn, OBJPROP_STYLE, STYLE_DOT);
         ObjectSetInteger(0, cn, OBJPROP_WIDTH, 1);
         ObjectSetInteger(0, cn, OBJPROP_RAY_RIGHT, false);
         ObjectSetInteger(0, cn, OBJPROP_SELECTABLE, false);
         ObjectSetInteger(0, cn, OBJPROP_HIDDEN, true);
         ObjectSetInteger(0, cn, OBJPROP_BACK, false);
        }

      string txt = LevelText(lv, curPrice);
      string tn = PFX + "TXT_" + IntegerToString(i);
      ObjectCreate(0, tn, OBJ_TEXT, 0, now + 1 * ps, y);
      ObjectSetString(0, tn, OBJPROP_TEXT, txt);
      ObjectSetString(0, tn, OBJPROP_TOOLTIP, tip);
      ObjectSetString(0, tn, OBJPROP_FONT, "Segoe UI");
      ObjectSetInteger(0, tn, OBJPROP_COLOR, col);
      ObjectSetInteger(0, tn, OBJPROP_FONTSIZE, InpLabelFontSize);
      ObjectSetInteger(0, tn, OBJPROP_ANCHOR, ANCHOR_LEFT);
      ObjectSetInteger(0, tn, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, tn, OBJPROP_HIDDEN, true);
     }
  }
//+------------------------------------------------------------------+
//| Отрисовка стрелок входа                                          |
//+------------------------------------------------------------------+
void DrawSignals(const datetime &t[])
  {
   ObjectsDeleteAll(0, PFX + "SIG_");
   g_busyCount = 0;
   ArrayResize(g_busy, 0);

   for(int i = 0; i < g_signalCount; i++)
     {
      SSignal sg = g_signals[i];
      string nm = PFX + "SIG_" + IntegerToString(i);

      double offset = g_atr * 0.4;
      ObjectCreate(0, nm, OBJ_ARROW, 0, sg.time, sg.price);
      ObjectSetInteger(0, nm, OBJPROP_ARROWCODE, (sg.dir == 1) ? 233 : 234);
      ObjectSetInteger(0, nm, OBJPROP_COLOR, (sg.dir == 1) ? InpColorBuyArrow : InpColorSellArrow);
      ObjectSetInteger(0, nm, OBJPROP_WIDTH, 2);
      if(sg.dir == 1)
        {
         ObjectSetDouble(0, nm, OBJPROP_PRICE, sg.price - offset);
         ObjectSetInteger(0, nm, OBJPROP_ANCHOR, ANCHOR_TOP);
        }
      else
        {
         ObjectSetDouble(0, nm, OBJPROP_PRICE, sg.price + offset);
         ObjectSetInteger(0, nm, OBJPROP_ANCHOR, ANCHOR_BOTTOM);
        }
      string risk = RiskText(sg.price, sg.sl, sg.tp);
      string tipSig = StringFormat("%s\nSL %s   TP %s", WrapText(sg.reason, 52),
                                   DoubleToString(sg.sl, _Digits),
                                   DoubleToString(sg.tp, _Digits));
      if(risk != "") tipSig = tipSig + "\n" + risk;
      ObjectSetString(0, nm, OBJPROP_TOOLTIP, tipSig);
      ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
      ObjectSetInteger(0, nm, OBJPROP_BACK, false);

      ArrayResize(g_busy, g_busyCount + 1);
      g_busy[g_busyCount] = sg.time;
      g_busyCount++;
     }
  }
//+------------------------------------------------------------------+
bool TimeBusy(const datetime tm)
  {
   int span = 2 * PeriodSeconds();
   for(int i = 0; i < g_busyCount; i++)
      if((long)MathAbs((long)tm - (long)g_busy[i]) < span) return(true);
   return(false);
  }
//+------------------------------------------------------------------+
string LevelText(const SLevel &lv, const double curPrice)
  {
   string tag;
   if(lv.broken)
      tag = (lv.type == 1) ? "S<-R" : "R<-S";
   else if(lv.isRound)
      tag = "PSY";
   else
      tag = (lv.type == 1) ? "S" : "R";

   string act;
   double prob;
   if(lv.broken)
     {
      act = "пробит";
      prob = 100.0;
     }
   else
     {
      if(lv.breakProb >= 0.5) { act = "ПРОБОЙ"; prob = lv.breakProb; }
      else                    { act = "ОТБОЙ";  prob = lv.strength; }
     }

   string res = StringFormat("%s %s · %s %.0f%%",
                             tag, DoubleToString(curPrice, _Digits), act, prob * 100.0);
   return(res);
  }
//+------------------------------------------------------------------+
string LevelTooltip(const SLevel &lv)
  {
   string what;
   if(lv.broken)
      what = (lv.type == 1) ? "Пробитое сопротивление — теперь работает как поддержка"
                            : "Пробитая поддержка — теперь работает как сопротивление";
   else if(lv.isRound)
      what = "Круглый психологический уровень: вокруг много отложенных ордеров и стопов, возможны ложные проколы";
   else if(lv.isSlant)
      what = (lv.type == 1) ? "Косая поддержка (трендовая линия по минимумам)"
                            : "Косое сопротивление (трендовая линия по максимумам)";
   else
      what = (lv.type == 1) ? "Поддержка: цена здесь разворачивалась вверх"
                            : "Сопротивление: цена здесь разворачивалась вниз";

   string act;
   if(lv.broken)
      act = "Уровень пробит — цена будет от него отбиваться уже в новой роли.";
   else if(lv.breakProb >= 0.5)
      act = StringFormat("Проценты = вероятность. ПРОБОЙ %.0f%% — не ловите отбой: ждите закрытие бара за уровнем и входите на возврате к нему (ретест).",
                         lv.breakProb * 100.0);
   else
      act = StringFormat("Проценты = вероятность. ОТБОЙ %.0f%% — ждите зелёную/красную стрелку у уровня и входите по ней; стоп ставьте сразу за уровень.",
                         lv.strength * 100.0);
   return(what + ". " + act);
  }
//+------------------------------------------------------------------+
//| Старшие таймфреймы: тренд по EMA50, аккуратные бейджи слева      |
//+------------------------------------------------------------------+
void DrawHTF()
  {
   for(int i = 0; i < 4; i++)
     {
      if(!g_htfUse[i] || g_htfHandle[i] == INVALID_HANDLE) continue;
      double ema[];
      ArraySetAsSeries(ema, true);
      if(CopyBuffer(g_htfHandle[i], 0, 1, 1, ema) < 1) continue;
      double htfClose = iClose(_Symbol, g_htfTf[i], 1);
      if(htfClose <= 0) continue;
      g_htfTrend[i] = (htfClose > ema[0]) ? 1 : -1;
     }

   ObjectsDeleteAll(0, PFX + "HTF_");
   int line = 0;
   string names[4];
   names[0] = "M15"; names[1] = "H1"; names[2] = "H4"; names[3] = "D1";
   for(int i = 0; i < 4; i++)
     {
      if(!g_htfUse[i] || g_htfTrend[i] == 0) continue;
      string nm = PFX + "HTF_" + IntegerToString(i);
      string arrow = (g_htfTrend[i] == 1) ? "▲" : "▼";
      color col = (g_htfTrend[i] == 1) ? InpColorBull : InpColorBear;
      ObjectCreate(0, nm, OBJ_LABEL, 0, 0, 0);
      ObjectSetInteger(0, nm, OBJPROP_CORNER, CORNER_LEFT_UPPER);
      ObjectSetInteger(0, nm, OBJPROP_ANCHOR, ANCHOR_LEFT_UPPER);
      ObjectSetInteger(0, nm, OBJPROP_XDISTANCE, 10);
      ObjectSetInteger(0, nm, OBJPROP_YDISTANCE, 20 + line * 18);
      ObjectSetString(0, nm, OBJPROP_TEXT, names[i] + " " + arrow);
      ObjectSetInteger(0, nm, OBJPROP_COLOR, col);
      ObjectSetInteger(0, nm, OBJPROP_FONTSIZE, 10);
      ObjectSetString(0, nm, OBJPROP_FONT, "Arial Black");
      ObjectSetString(0, nm, OBJPROP_TOOLTIP,
                      WrapText("Тренд старшего таймфрейма по EMA50. Сигналы против этого направления отфильтрованы — торгуйте в сторону бейджа."));
      ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
      line++;
     }
  }
//+------------------------------------------------------------------+
//| Структура рынка: BOS, CHoCH, свипы ликвидности                   |
//+------------------------------------------------------------------+
void FindStructure(const int need, const double &h[], const double &l[],
                   const double &c[], const datetime &t[])
  {
   int p = InpPivotPeriod;
   int ph[], pl[];
   FindPivots(need, h, l, ph, pl);
   int look = MathMin(InpStructLookback, need - p - 2);

   int ptrH = ArraySize(ph) - 1;
   int ptrL = ArraySize(pl) - 1;
   int shIdx = -1, slIdx = -1;
   bool shSwept = false, slSwept = false;
   int dir = 0;

   for(int b = look; b >= 1; b--)
     {
      while(ptrH >= 0 && ph[ptrH] - p >= b) { shIdx = ph[ptrH]; shSwept = false; ptrH--; }
      while(ptrL >= 0 && pl[ptrL] - p >= b) { slIdx = pl[ptrL]; slSwept = false; ptrL--; }

      if(shIdx >= 0 && shIdx - p >= b)
        {
         if(c[b] > h[shIdx])
           {
            AddStruct(t[shIdx], h[shIdx], t[b], c[b], 1, (dir == -1));
            dir = 1;
            shIdx = -1;
           }
         else if(InpShowSweeps && !shSwept && h[b] > h[shIdx] + g_atr * 0.05 && c[b] < h[shIdx])
           {
            AddSweep(t[b], h[b], -1);
            shSwept = true;
           }
        }

      if(slIdx >= 0 && slIdx - p >= b)
        {
         if(c[b] < l[slIdx])
           {
            AddStruct(t[slIdx], l[slIdx], t[b], c[b], -1, (dir == 1));
            dir = -1;
            slIdx = -1;
           }
         else if(InpShowSweeps && !slSwept && l[b] < l[slIdx] - g_atr * 0.05 && c[b] > l[slIdx])
           {
            AddSweep(t[b], l[b], 1);
            slSwept = true;
           }
        }
     }
  }
//+------------------------------------------------------------------+
void AddStruct(const datetime t0, const double p0, const datetime t1,
               const double p1, const int dir, const bool choch)
  {
   if(g_structCount > 0)
     {
      SStruct prev = g_structEvents[g_structCount - 1];
      if((long)t1 - (long)prev.t1 < 3 * PeriodSeconds() && prev.dir == dir) return;
     }
   if(g_structCount >= MAX_STORED) return;
   ArrayResize(g_structEvents, g_structCount + 1);
   g_structEvents[g_structCount].t0 = t0;
   g_structEvents[g_structCount].p0 = p0;
   g_structEvents[g_structCount].t1 = t1;
   g_structEvents[g_structCount].p1 = p1;
   g_structEvents[g_structCount].dir = dir;
   g_structEvents[g_structCount].choch = choch;
   g_structCount++;
  }
//+------------------------------------------------------------------+
void AddSweep(const datetime time, const double price, const int dir)
  {
   if(g_sweepCount >= MAX_STORED) return;
   ArrayResize(g_sweeps, g_sweepCount + 1);
   g_sweeps[g_sweepCount].time = time;
   g_sweeps[g_sweepCount].price = price;
   g_sweeps[g_sweepCount].dir = dir;
   g_sweepCount++;
  }
//+------------------------------------------------------------------+
//| Отрисовка структуры: аккуратные сегменты и подписи               |
//+------------------------------------------------------------------+
void DrawStructure(const datetime &t[], const double &h[], const double &l[])
  {
   ObjectsDeleteAll(0, PFX + "STR_");
   ObjectsDeleteAll(0, PFX + "SWP_");
   double atr = g_atr;

   int startEv = MathMax(0, g_structCount - InpMaxStruct);
   for(int i = startEv; i < g_structCount; i++)
     {
      SStruct ev = g_structEvents[i];
      color col = (ev.dir == 1) ? InpColorBull : InpColorBear;
      if(ev.choch) col = clrGold;

      string nm = PFX + "STR_" + IntegerToString(i);
      ObjectCreate(0, nm, OBJ_TREND, 0, ev.t0, ev.p0, ev.t1, ev.p0);
      ObjectSetInteger(0, nm, OBJPROP_COLOR, col);
      ObjectSetInteger(0, nm, OBJPROP_STYLE, ev.choch ? STYLE_DASH : STYLE_SOLID);
      ObjectSetInteger(0, nm, OBJPROP_WIDTH, 1);
      ObjectSetInteger(0, nm, OBJPROP_RAY_RIGHT, false);
      ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
      ObjectSetInteger(0, nm, OBJPROP_BACK, true);

      string tn = PFX + "STRT_" + IntegerToString(i);
      double y = (ev.dir == 1) ? ev.p0 + atr * 0.3 : ev.p0 - atr * 0.3;
      ObjectCreate(0, tn, OBJ_TEXT, 0, ev.t1, y);
      ObjectSetString(0, tn, OBJPROP_TEXT, ev.choch ? "СМЕНА ХАРАКТЕРА" : "ПРОБОЙ СТРУКТУРЫ");
      ObjectSetString(0, nm, OBJPROP_TOOLTIP,
                      ev.choch
                      ? WrapText("СМЕНА ХАРАКТЕРА: первый пробой против текущего тренда — ранний признак разворота. Не входите сразу: ждите стрелку или следующий пробой в новую сторону.")
                      : WrapText("ПРОБОЙ СТРУКТУРЫ: цена пробила предыдущий максимум/минимум — тренд продолжается. Работайте по направлению пробоя, откат к линии — точка входа."));
      ObjectSetString(0, tn, OBJPROP_TOOLTIP,
                      ev.choch
                      ? WrapText("СМЕНА ХАРАКТЕРА: первый пробой против текущего тренда — ранний признак разворота. Не входите сразу: ждите стрелку или следующий пробой в новую сторону.")
                      : WrapText("ПРОБОЙ СТРУКТУРЫ: цена пробила предыдущий максимум/минимум — тренд продолжается. Работайте по направлению пробоя, откат к линии — точка входа."));
      ObjectSetInteger(0, tn, OBJPROP_COLOR, col);
      ObjectSetInteger(0, tn, OBJPROP_FONTSIZE, 7);
      ObjectSetInteger(0, tn, OBJPROP_ANCHOR, (ev.dir == 1) ? ANCHOR_LEFT_LOWER : ANCHOR_LEFT_UPPER);
      ObjectSetInteger(0, tn, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, tn, OBJPROP_HIDDEN, true);
     }

   int startSw = MathMax(0, g_sweepCount - InpMaxStruct);
   for(int i = startSw; i < g_sweepCount; i++)
     {
      SSweep sw = g_sweeps[i];
      string tn = PFX + "SWP_" + IntegerToString(i);
      double y = (sw.dir == -1) ? sw.price + atr * 0.25 : sw.price - atr * 0.25;
      ObjectCreate(0, tn, OBJ_TEXT, 0, sw.time, y);
      ObjectSetString(0, tn, OBJPROP_TEXT, "СНЯТИЕ СТОПОВ");
      ObjectSetString(0, tn, OBJPROP_TOOLTIP,
                      WrapText("СНЯТИЕ СТОПОВ: цена проколола уровень и закрылась обратно. Крупный игрок собрал стопы — здесь часто начинается разворот. Ищите вход от уровня в обратную сторону."));
      ObjectSetInteger(0, tn, OBJPROP_COLOR, C'170,130,200');
      ObjectSetInteger(0, tn, OBJPROP_FONTSIZE, 6);
      ObjectSetInteger(0, tn, OBJPROP_ANCHOR, (sw.dir == -1) ? ANCHOR_LOWER : ANCHOR_UPPER);
      ObjectSetInteger(0, tn, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, tn, OBJPROP_HIDDEN, true);
     }
  }
//+------------------------------------------------------------------+
//| Скрытые развороты: экстремум против потока = поглощение          |
//+------------------------------------------------------------------+
void FindHidden(const int need, const double &h[], const double &l[],
                const double &c[], const datetime &t[])
  {
   int scan = MathMin(100, need - 12);
   double thr = g_cluster.fromTicks ? 0.5 : 0.12;
   int lastB = 100000;

   for(int b = scan; b >= 1; b--)
     {
      if(lastB != 100000 && b - lastB < 5) continue;
      int w0 = b + 1;
      int w1 = MathMin(b + 10, need - 1);
      if(w1 <= w0) continue;
      double ll = l[ArrayMinimum(l, w0, w1 - w0 + 1)];
      double hh = h[ArrayMaximum(h, w0, w1 - w0 + 1)];
      int bD = MathMin(b, g_cluster.bars);
      double dBar = g_cluster.barDelta[bD];

      if(l[b] < ll && dBar > thr * g_cluster.avgBarVol)
        {
         AddHidden(t[b], l[b], 1);
         lastB = b;
        }
      else if(h[b] > hh && dBar < -thr * g_cluster.avgBarVol)
        {
         AddHidden(t[b], h[b], -1);
         lastB = b;
        }
     }
  }
//+------------------------------------------------------------------+
void AddHidden(const datetime time, const double price, const int dir)
  {
   if(g_hiddenCount >= 12) return;
   ArrayResize(g_hidden, g_hiddenCount + 1);
   g_hidden[g_hiddenCount].time = time;
   g_hidden[g_hiddenCount].price = price;
   g_hidden[g_hiddenCount].dir = dir;
   g_hiddenCount++;
  }
//+------------------------------------------------------------------+
void DrawHidden(const datetime &t[])
  {
   ObjectsDeleteAll(0, PFX + "HID_");
   for(int i = 0; i < g_hiddenCount; i++)
     {
      SSignal hg = g_hidden[i];
      string nm = PFX + "HID_" + IntegerToString(i);
      double y = (hg.dir == 1) ? hg.price - g_atr * 0.2 : hg.price + g_atr * 0.2;
      ObjectCreate(0, nm, OBJ_TEXT, 0, hg.time, y);
      ObjectSetString(0, nm, OBJPROP_TEXT, (hg.dir == 1) ? "СКРЫТАЯ ПОКУПКА" : "СКРЫТАЯ ПРОДАЖА");
      string tip = (hg.dir == 1)
                   ? WrapText("СКРЫТАЯ ПОКУПКА: цена обновила минимум, но объёмные покупки поглотили продажи — крупный участник набирает лонг. Вероятен разворот вверх.")
                   : WrapText("СКРЫТАЯ ПРОДАЖА: цена обновила максимум, но объёмные продажи поглотили покупки — крупный участник набирает шорт. Вероятен разворот вниз.");
      ObjectSetString(0, nm, OBJPROP_TOOLTIP, tip);
      if(!TimeBusy(hg.time))
        {
         string an = PFX + "HIDA_" + IntegerToString(i);
         ObjectCreate(0, an, OBJ_ARROW, 0, hg.time, hg.price);
         ObjectSetInteger(0, an, OBJPROP_ARROWCODE, (hg.dir == 1) ? 233 : 234);
         ObjectSetInteger(0, an, OBJPROP_COLOR, (hg.dir == 1) ? clrMediumSeaGreen : clrIndianRed);
         ObjectSetInteger(0, an, OBJPROP_WIDTH, 1);
         double aoff = g_atr * 0.3;
         ObjectSetDouble(0, an, OBJPROP_PRICE, (hg.dir == 1) ? hg.price - aoff : hg.price + aoff);
         ObjectSetInteger(0, an, OBJPROP_ANCHOR, (hg.dir == 1) ? ANCHOR_TOP : ANCHOR_BOTTOM);
         ObjectSetString(0, an, OBJPROP_TOOLTIP, tip);
         ObjectSetInteger(0, an, OBJPROP_SELECTABLE, false);
         ObjectSetInteger(0, an, OBJPROP_HIDDEN, true);
        }
      ObjectSetInteger(0, nm, OBJPROP_COLOR, (hg.dir == 1) ? clrMediumSeaGreen : clrIndianRed);
      ObjectSetInteger(0, nm, OBJPROP_FONTSIZE, 7);
      ObjectSetInteger(0, nm, OBJPROP_ANCHOR, (hg.dir == 1) ? ANCHOR_UPPER : ANCHOR_LOWER);
      ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
     }
  }
//+------------------------------------------------------------------+
//| Скальп-сигналы: отбой от границ стоимостной зоны                 |
//+------------------------------------------------------------------+
void FindScalps(const int need, const double &o[], const double &h[], const double &l[],
                const double &c[], const datetime &t[])
  {
   int scan = MathMin(40, g_cluster.bars);
   int lastB = 100000;
   int htfFilter = 0;
   if(InpFilterHTF)
      for(int i = 0; i < 4; i++)
         if(g_htfUse[i]) { htfFilter = g_htfTrend[i]; break; }

   for(int b = scan; b >= 1; b--)
     {
      if(lastB != 100000 && b - lastB < 3) continue;
      double dBar = g_cluster.barDelta[b];

      if(h[b] >= g_cluster.vah - g_atr * 0.15 && c[b] < g_cluster.vah &&
         c[b] < o[b] && dBar < 0 && htfFilter <= 0)
        {
         AddScalp(t[b], h[b], -1,
                  "Скальп: отбой от верхней границы зоны стоимости, продажи давят",
                  h[b] + g_atr, h[b] - 2.0 * g_atr);
         lastB = b;
         continue;
        }
      if(l[b] <= g_cluster.val + g_atr * 0.15 && c[b] > g_cluster.val &&
         c[b] > o[b] && dBar > 0 && htfFilter >= 0)
        {
         AddScalp(t[b], l[b], 1,
                  "Скальп: отбой от нижней границы зоны стоимости, покупки давят",
                  l[b] - g_atr, l[b] + 2.0 * g_atr);
         lastB = b;
        }
     }
  }
//+------------------------------------------------------------------+
void AddScalp(const datetime time, const double price, const int dir,
              const string reason, const double sl, const double tp)
  {
   if(g_scalpCount >= 8) return;
   ArrayResize(g_scalps, g_scalpCount + 1);
   g_scalps[g_scalpCount].time = time;
   g_scalps[g_scalpCount].price = price;
   g_scalps[g_scalpCount].dir = dir;
   g_scalps[g_scalpCount].reason = reason;
   g_scalps[g_scalpCount].sl = sl;
   g_scalps[g_scalpCount].tp = tp;
   g_scalpCount++;
  }
//+------------------------------------------------------------------+
void DrawScalps(const datetime &t[])
  {
   ObjectsDeleteAll(0, PFX + "SCP_");
   for(int i = 0; i < g_scalpCount; i++)
     {
      SSignal sg = g_scalps[i];
      if(TimeBusy(sg.time)) continue;
      string nm = PFX + "SCP_" + IntegerToString(i);
      double offset = g_atr * 0.25;
      ObjectCreate(0, nm, OBJ_ARROW, 0, sg.time, sg.price);
      ObjectSetInteger(0, nm, OBJPROP_ARROWCODE, (sg.dir == 1) ? 233 : 234);
      ObjectSetInteger(0, nm, OBJPROP_COLOR, (sg.dir == 1) ? C'110,190,205' : C'175,140,205');
      ObjectSetInteger(0, nm, OBJPROP_WIDTH, 1);
      if(sg.dir == 1)
        {
         ObjectSetDouble(0, nm, OBJPROP_PRICE, sg.price - offset);
         ObjectSetInteger(0, nm, OBJPROP_ANCHOR, ANCHOR_TOP);
        }
      else
        {
         ObjectSetDouble(0, nm, OBJPROP_PRICE, sg.price + offset);
         ObjectSetInteger(0, nm, OBJPROP_ANCHOR, ANCHOR_BOTTOM);
        }
      string riskS = RiskText(sg.price, sg.sl, sg.tp);
      string tipS = StringFormat("%s\nSL %s   TP %s\nЭкспирация: 2-4 бара", WrapText(sg.reason, 52),
                                 DoubleToString(sg.sl, _Digits),
                                 DoubleToString(sg.tp, _Digits));
      if(riskS != "") tipS = tipS + "\n" + riskS;
      ObjectSetString(0, nm, OBJPROP_TOOLTIP, tipS);
      ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
      ObjectSetInteger(0, nm, OBJPROP_BACK, false);
     }
  }
//+------------------------------------------------------------------+
//| Скопления объёма: где трейдеры набирали позиции                  |
//+------------------------------------------------------------------+
void DrawAccum(const double price, const datetime &t[])
  {
   ObjectsDeleteAll(0, PFX + "ACC_");
   double maxRow = 0;
   for(int r = 0; r < g_cluster.rows; r++)
     {
      double v = g_cluster.rowBuy[r] + g_cluster.rowSell[r];
      if(v > maxRow) maxRow = v;
     }
   if(maxRow <= 0) return;

   int found = 0;
   for(int r = 0; r < g_cluster.rows && found < 4; r++)
     {
      double vol = g_cluster.rowBuy[r] + g_cluster.rowSell[r];
      if(vol < maxRow * 0.55) continue;
      double center = g_cluster.rowLo[r] + g_cluster.rowSize * 0.5;
      double dom = g_cluster.rowBuy[r] - g_cluster.rowSell[r];
      if(MathAbs(dom) < vol * 0.15) continue;
      bool isBuy = (dom > 0);
      if(isBuy && center >= price) continue;
      if(!isBuy && center <= price) continue;

      string nm = PFX + "ACC_" + IntegerToString(r);
      ObjectCreate(0, nm, OBJ_TEXT, 0, t[MathMin(8, ArraySize(t) - 1)], center);
      ObjectSetString(0, nm, OBJPROP_TEXT,
                      isBuy ? StringFormat("СКУПКА %.0f", vol)
                            : StringFormat("РАЗДАЧА %.0f", vol));
      ObjectSetInteger(0, nm, OBJPROP_COLOR, isBuy ? clrMediumSeaGreen : clrOrchid);
      ObjectSetInteger(0, nm, OBJPROP_FONTSIZE, 7);
      ObjectSetInteger(0, nm, OBJPROP_ANCHOR, ANCHOR_RIGHT);
      ObjectSetString(0, nm, OBJPROP_TOOLTIP,
                      isBuy
                      ? WrapText("СКУПКА: ценовая зона, где крупные участники набирали покупки — работает как поддержка, отсюда цена часто отскакивает.")
                      : WrapText("РАЗДАЧА: ценовая зона, где крупные участники раздавали позиции — работает как сопротивление, сюда цена часто упирается."));
      ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
      found++;
     }
  }
//+------------------------------------------------------------------+
//| Входы от дисбалансов: цена вернулась в незаполненный FVG         |
//+------------------------------------------------------------------+
void FindFVGEntries(const int need, const double &o[], const double &h[], const double &l[],
                    const double &c[], const datetime &t[])
  {
   int n = ArraySize(g_fvg);
   int startF = MathMax(0, n - 4);
   for(int f = startF; f < n; f++)
     {
      SFVG zg = g_fvg[f];
      double mid = (zg.p1 + zg.p2) * 0.5;
      for(int b = MathMin(30, need - 2); b >= 1; b--)
        {
         if(t[b] > zg.t2) continue;
         bool touch = (l[b] <= zg.p2 && h[b] >= zg.p1);
         if(!touch) continue;
         int bD = MathMin(b, g_cluster.bars);
         double dBar = g_cluster.barDelta[bD];
         if(zg.dir == 1 && c[b] > mid && dBar > 0)
           {
            AddSignal(t[b], mid, 1,
                      "Вход от дисбаланса (FVG): цена вернулась в зону неэффективности, покупки подтверждают",
                      zg.p1 - g_atr, mid + 2.0 * g_atr, b);
            break;
           }
         if(zg.dir == -1 && c[b] < mid && dBar < 0)
           {
            AddSignal(t[b], mid, -1,
                      "Вход от дисбаланса (FVG): цена вернулась в зону неэффективности, продажи подтверждают",
                      zg.p2 + g_atr, mid - 2.0 * g_atr, b);
            break;
           }
        }
     }
  }
//+------------------------------------------------------------------+
//| Дисбалансы (FVG): зоны неэффективности, куда цена возвращается   |
//+------------------------------------------------------------------+
void FindImbalance(const int need, const double &h[], const double &l[], const datetime &t[])
  {
   int scan = MathMin(80, need - 3);
   for(int b = scan; b >= 2; b--)
     {
      if(g_fvgCount >= 8) break;

      bool bullGap = (l[b - 1] > h[b + 1]);
      bool bearGap = (h[b - 1] < l[b + 1]);
      if(!bullGap && !bearGap) continue;

      double p1, p2;
      int dir;
      if(bullGap) { p1 = h[b + 1]; p2 = l[b - 1]; dir = 1; }
      else        { p1 = l[b + 1]; p2 = h[b - 1]; dir = -1; }

      bool filled = false;
      for(int k = b - 2; k >= 0; k--)
        {
         if(dir == 1 && l[k] <= p1) { filled = true; break; }
         if(dir == -1 && h[k] >= p1) { filled = true; break; }
        }
      if(filled) continue;

      ArrayResize(g_fvg, g_fvgCount + 1);
      g_fvg[g_fvgCount].t1 = t[b + 1];
      g_fvg[g_fvgCount].t2 = t[b - 1];
      g_fvg[g_fvgCount].p1 = p1;
      g_fvg[g_fvgCount].p2 = p2;
      g_fvg[g_fvgCount].dir = dir;
      g_fvgCount++;
     }
  }
//+------------------------------------------------------------------+
void DrawImbalance(const datetime &t[])
  {
   ObjectsDeleteAll(0, PFX + "FVG_");
   int maxDraw = MathMax(0, g_fvgCount - 6);
   for(int i = 0; i < g_fvgCount; i++)
     {
      if(i < maxDraw) continue;
      SFVG f = g_fvg[i];
      string nm = PFX + "FVG_" + IntegerToString(i);
      ObjectCreate(0, nm, OBJ_RECTANGLE, 0, f.t1, f.p1, f.t2, f.p2);
      ObjectSetInteger(0, nm, OBJPROP_COLOR, C'110,130,170');
      ObjectSetInteger(0, nm, OBJPROP_STYLE, STYLE_DOT);
      ObjectSetInteger(0, nm, OBJPROP_FILL, false);
      ObjectSetInteger(0, nm, OBJPROP_BACK, true);
      ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
      ObjectSetString(0, nm, OBJPROP_TOOLTIP, WrapText("Дисбаланс (FVG): зона неэффективности — цена часто возвращается и отбивается от неё. Усиление: если зона совпадает с уровнем S/R."));

      double mid = (f.p1 + f.p2) * 0.5;
      string tn = PFX + "FVGT_" + IntegerToString(i);
      ObjectCreate(0, tn, OBJ_TEXT, 0, f.t1, mid);
      ObjectSetString(0, tn, OBJPROP_TEXT, "ДИСБАЛАНС");
      ObjectSetInteger(0, tn, OBJPROP_COLOR, C'140,160,195');
      ObjectSetInteger(0, tn, OBJPROP_FONTSIZE, 6);
      ObjectSetInteger(0, tn, OBJPROP_ANCHOR, ANCHOR_RIGHT);
      ObjectSetInteger(0, tn, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, tn, OBJPROP_HIDDEN, true);
     }
  }
//+------------------------------------------------------------------+
//| Дивергенции дельты: цена обновляет экстремум, поток иссякает     |
//+------------------------------------------------------------------+
void FindDivergence(const int need, const double &h[], const double &l[], const datetime &t[])
  {
   int scan = MathMin(60, g_cluster.bars);
   if(scan < 25) return;
   int lastB = 100000;

   for(int b = scan; b >= 5; b--)
     {
      if(lastB != 100000 && b - lastB < 8) continue;
      if(b + 20 >= need) continue;

      double hh20 = h[ArrayMaximum(h, b + 1, 20)];
      double ll20 = l[ArrayMinimum(l, b + 1, 20)];
      double dSum = 0;
      for(int k = b - 4; k <= b; k++)
         dSum += g_cluster.barDelta[MathMin(k, g_cluster.bars)];

      bool newHigh = (h[b] >= hh20);
      bool newLow = (l[b] <= ll20);

      if(newHigh && dSum < -0.15 * g_cluster.avgBarVol * 5)
        {
         AddDiv(t[b], h[b], -1);
         lastB = b;
        }
      else if(newLow && dSum > 0.15 * g_cluster.avgBarVol * 5)
        {
         AddDiv(t[b], l[b], 1);
         lastB = b;
        }
     }
  }
//+------------------------------------------------------------------+
void AddDiv(const datetime time, const double price, const int dir)
  {
   if(g_divCount >= 6) return;
   ArrayResize(g_divs, g_divCount + 1);
   g_divs[g_divCount].time = time;
   g_divs[g_divCount].price = price;
   g_divs[g_divCount].dir = dir;
   g_divCount++;
  }
//+------------------------------------------------------------------+
void DrawDivergence(const datetime &t[])
  {
   ObjectsDeleteAll(0, PFX + "DIV_");
   for(int i = 0; i < g_divCount; i++)
     {
      SSignal dv = g_divs[i];
      string nm = PFX + "DIV_" + IntegerToString(i);
      double y = (dv.dir == 1) ? dv.price - g_atr * 0.55 : dv.price + g_atr * 0.55;
      ObjectCreate(0, nm, OBJ_TEXT, 0, dv.time, y);
      ObjectSetString(0, nm, OBJPROP_TEXT, "ДИВЕРГЕНЦИЯ");
      ObjectSetInteger(0, nm, OBJPROP_COLOR, clrGold);
      ObjectSetInteger(0, nm, OBJPROP_FONTSIZE, 7);
      ObjectSetInteger(0, nm, OBJPROP_ANCHOR, (dv.dir == 1) ? ANCHOR_UPPER : ANCHOR_LOWER);
      ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
      ObjectSetString(0, nm, OBJPROP_TOOLTIP,
                      WrapText((dv.dir == 1)
                      ? "Дивергенция: новый минимум цены при покупках в дельте — продавцы иссякают, вероятен разворот вверх"
                      : "Дивергенция: новый максимум цены при продажах в дельте — покупатели иссякают, вероятен разворот вниз"));
     }
  }
//+------------------------------------------------------------------+
//| Новости: экономический календарь MT5, важные события по валютам  |
//+------------------------------------------------------------------+
void UpdateNews()
  {
   static datetime lastCheck = 0;
   if(TimeCurrent() - lastCheck < 60) return;
   lastCheck = TimeCurrent();
   g_newsLevel = 0;
   g_newsText = "";
   g_newsAt = 0;

   string base = SymbolInfoString(_Symbol, SYMBOL_CURRENCY_BASE);
   string quote = SymbolInfoString(_Symbol, SYMBOL_CURRENCY_PROFIT);
   if(base == "" && quote == "") return;

   MqlCalendarValue vals[];
   if(!CalendarValueHistory(vals, TimeCurrent() - 30 * 60, TimeCurrent() + 48 * 3600)) return;
   int n = ArraySize(vals);

   datetime bestTime = 0;
   int bestLevel = 0;
   string bestName = "";
   string bestCur = "";
   for(int i = 0; i < n; i++)
     {
      MqlCalendarEvent ev;
      if(!CalendarEventById(vals[i].event_id, ev)) continue;
      if(ev.importance < CALENDAR_IMPORTANCE_MODERATE) continue;
      MqlCalendarCountry cn;
      if(!CalendarCountryById(ev.country_id, cn)) continue;
      if(cn.currency != base && cn.currency != quote) continue;
      if(bestTime == 0 || vals[i].time < bestTime)
        {
         bestTime = vals[i].time;
         bestLevel = (ev.importance == CALENDAR_IMPORTANCE_HIGH) ? 2 : 1;
         bestName = ev.name;
         bestCur = cn.currency;
        }
     }
   if(bestTime == 0) return;

   long diff = (long)(bestTime - TimeCurrent());
   g_newsAt = bestTime;
   g_newsLevel = bestLevel;
   if(diff > 0)
      g_newsText = StringFormat("НОВОСТЬ %s (%s) через %d мин — %s",
                                bestName, bestCur, (int)(diff / 60),
                                (bestLevel == 2) ? "НЕ ТОРГОВАТЬ" : "возможна волатильность");
   else
     {
      g_newsText = StringFormat("НОВОСТЬ %s (%s) вышла %d мин назад — выждите",
                                bestName, bestCur, (int)(-diff / 60));
      if(-diff < 15 * 60) g_newsLevel = 2;
     }
  }
//+------------------------------------------------------------------+
//| Торговый план: куда, сколько, когда (карточка слева сверху)      |
//+------------------------------------------------------------------+
double PlanLot(const double entry, const double sl, string &msg)
  {
   msg = "";
   double balance = (InpDeposit > 0) ? InpDeposit : AccountInfoDouble(ACCOUNT_BALANCE);
   double riskMoney = balance * InpRiskPercent / 100.0;
   double tickSize = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   double tickValue = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE);
   double slDist = MathAbs(entry - sl);
   if(tickSize <= 0 || tickValue <= 0 || slDist <= 0)
     {
      msg = "лот: н/д (нет данных символа)";
      return(0);
     }
   double lossPerLot = slDist / tickSize * tickValue;
   if(lossPerLot <= 0)
     {
      msg = "лот: н/д";
      return(0);
     }
   double lot = riskMoney / lossPerLot;
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double minLot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double maxLot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   if(step > 0) lot = MathFloor(lot / step) * step;
   if(lot < minLot)
     {
      msg = StringFormat("лот %.2f (минимальный; стоп широк — риск превысит %.1f%%, лучше подождать более близкий стоп)",
                         minLot, InpRiskPercent);
      return(minLot);
     }
   if(lot > maxLot) lot = maxLot;
   msg = StringFormat("лот %.2f · риск %.1f%% ≈ %.0f %s",
                      lot, InpRiskPercent, riskMoney,
                      AccountInfoString(ACCOUNT_CURRENCY));
   return(lot);
  }
//+------------------------------------------------------------------+
double NextLevelPrice(const double fromPrice, const int dirUp)
  {
   double best = 0;
   double bd = DBL_MAX;
   for(int i = 0; i < g_levelCount; i++)
     {
      double lp = g_levels[i].price;
      if(g_levels[i].isSlant)
         lp = lp + g_levels[i].slope * (double)g_levels[i].anchorIdx;
      if(dirUp == 1 && lp > fromPrice + Point() && lp - fromPrice < bd)
        { bd = lp - fromPrice; best = lp; }
      if(dirUp == -1 && lp < fromPrice - Point() && fromPrice - lp < bd)
        { bd = fromPrice - lp; best = lp; }
     }
   return(best);
  }
//+------------------------------------------------------------------+
void PlanLabel(const int line, const string text, const color col, const string tip = "")
  {
   string nm = PFX + "PLAN_L" + IntegerToString(line);
   ObjectCreate(0, nm, OBJ_LABEL, 0, 0, 0);
   ObjectSetInteger(0, nm, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, nm, OBJPROP_ANCHOR, ANCHOR_LEFT_UPPER);
   ObjectSetInteger(0, nm, OBJPROP_XDISTANCE, 10);
   ObjectSetInteger(0, nm, OBJPROP_YDISTANCE, 102 + line * 17);
   ObjectSetString(0, nm, OBJPROP_TEXT, text);
   ObjectSetInteger(0, nm, OBJPROP_COLOR, col);
   ObjectSetInteger(0, nm, OBJPROP_FONTSIZE, 9);
   ObjectSetString(0, nm, OBJPROP_FONT, "Segoe UI");
   if(tip != "") ObjectSetString(0, nm, OBJPROP_TOOLTIP, WrapText(tip));
   ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
  }
//+------------------------------------------------------------------+
void DrawPlan(const double price)
  {
   ObjectsDeleteAll(0, PFX + "PLAN_");
   int ps = PeriodSeconds();
   datetime bt = (datetime)SeriesInfoInteger(_Symbol, _Period, SERIES_LASTBAR_DATE);
   double sp = (double)SymbolInfoInteger(_Symbol, SYMBOL_SPREAD);

   double dNorm = (g_cluster.totalVol > 0) ? g_cluster.delta / g_cluster.totalVol : 0;
   int htfVote = 0;
   int htfSum = 0;
   int htfN = 0;
   for(int i = 0; i < 4; i++)
      if(g_htfUse[i] && g_htfTrend[i] != 0) { htfSum += g_htfTrend[i]; htfN++; }
   if(htfN > 0) htfVote = (htfSum > 0) ? 1 : ((htfSum < 0) ? -1 : 0);
   int structDir = 0;
   bool structChoch = false;
   if(g_structCount > 0)
     {
      structDir = g_structEvents[g_structCount - 1].dir;
      structChoch = g_structEvents[g_structCount - 1].choch;
     }
   bool spreadOK = !(g_normSpread > 0 && sp > g_normSpread * 2.0);

   int dir = 0;
   double entry = 0, sl = 0, tp = 0;
   string where = "", when = "", why = "", how = "";
   int expBars = 0;
   int score = 0;

   if(g_newsLevel == 2)
     {
      PlanLabel(0, "ПЛАН СДЕЛКИ: НЕ ТОРГОВАТЬ", C'235,110,110',
                "Важная новость рядом или только что вышла. За 30 минут до и 15 минут после новости спред расширяется, цена делает резкие выбросы в обе стороны — сигналы не работают.");
      PlanLabel(1, "Куда: сделки запрещены на время новости", C'235,110,110',
                "Календарь MT5 видит событие, поэтому план заблокирован. После окна новости план вернётся автоматически.");
      PlanLabel(2, g_newsText, clrGold,
                "Подробности события в экономическом календаре (вид снизу слева).");
      PlanLabel(3, "Когда: через 15 минут после выхода новости", clrGold,
                "Подождите, пока спред вернётся к норме, и торгуйте дальше по стрелкам и плану.");
      return;
     }

   bool haveFresh = false;
   if(g_signalCount > 0)
     {
      SSignal sg = g_signals[g_signalCount - 1];
      long age = (long)(bt - sg.time);
      if(age >= 0 && age < 2 * ps)
        {
         haveFresh = true;
         dir = sg.dir;
         entry = sg.price;
         sl = sg.sl;
         tp = sg.tp;
         where = StringFormat("%s по рынку после закрытия бара @ %s",
                              (dir == 1) ? "ПОКУПКА" : "ПРОДАЖА",
                              DoubleToString(entry, _Digits));
         when = StringFormat("сейчас · экспирация ~4 бара (%d мин)", 4 * ps / 60);
         expBars = 4;
        }
      else if(age >= 0 && age < 4 * ps)
        {
         haveFresh = true;
         dir = sg.dir;
         entry = sg.price;
         sl = sg.sl;
         tp = sg.tp;
         where = StringFormat("%s лимитом на возврате к %s",
                              (dir == 1) ? "ПОКУПКА" : "ПРОДАЖА",
                              DoubleToString(entry, _Digits));
         when = StringFormat("если цена вернётся к %s в течение 2 баров, иначе ждать новую стрелку · экспирация ~4 бара (%d мин)",
                             DoubleToString(entry, _Digits), 4 * ps / 60);
         expBars = 4;
        }
     }

   if(!haveFresh)
     {
      double bd = DBL_MAX;
      int bi = -1;
      for(int i = 0; i < g_levelCount; i++)
        {
         if(g_levels[i].broken) continue;
         double lp = g_levels[i].price;
         if(g_levels[i].isSlant)
            lp = lp + g_levels[i].slope * (double)g_levels[i].anchorIdx;
         double dd = MathAbs(price - lp);
         if(dd < bd) { bd = dd; bi = i; }
        }
      if(bi >= 0 && bd < g_atr * 0.5)
        {
         SLevel lv = g_levels[bi];
         double lp = lv.price;
         if(lv.isSlant)
            lp = lp + lv.slope * (double)lv.anchorIdx;
         bool isSup = (lv.type == 1);
         dir = isSup ? 1 : -1;
         if(lv.breakProb > 0.60)
           {
            dir = isSup ? -1 : 1;
            double trigger = lp;
            entry = trigger;
            sl = trigger + (isSup ? 1.0 : -1.0) * g_atr * 0.9;
            double nxt = NextLevelPrice(trigger, isSup ? -1 : 1);
            double risk0 = MathAbs(entry - sl);
            tp = (nxt > 0 && MathAbs(nxt - trigger) > 1.5 * risk0)
                 ? nxt : trigger + (isSup ? -1.0 : 1.0) * 2.0 * risk0;
            where = StringFormat("%s на ПРОБОЙ %s: закрытие бара %s %s, вход на возврате к %s",
                                 (dir == 1) ? "ПОКУПКА" : "ПРОДАЖА",
                                 DoubleToString(trigger, _Digits),
                                 (isSup) ? "ниже" : "выше",
                                 DoubleToString(trigger, _Digits),
                                 DoubleToString(trigger, _Digits));
            when = StringFormat("после закрытия бара за уровнем · экспирация ~5 бара (%d мин)",
                                5 * ps / 60);
            expBars = 5;
           }
         else if(lv.strength > 0.50)
           {
            entry = lp + (isSup ? 1.0 : -1.0) * g_atr * 0.08;
            sl = lp + (isSup ? -1.0 : 1.0) * g_atr * 0.8;
            double nxt = NextLevelPrice(entry, isSup ? 1 : -1);
            double risk0 = MathAbs(entry - sl);
            tp = (nxt > 0 && MathAbs(nxt - entry) > 1.2 * risk0)
                 ? nxt : entry + (isSup ? 1.0 : -1.0) * 2.0 * risk0;
            where = StringFormat("%s лимитом от %s (%s, сила %.0f%%)",
                                 (dir == 1) ? "ПОКУПКА" : "ПРОДАЖА",
                                 DoubleToString(entry, _Digits),
                                 (isSup) ? "поддержка" : "сопротивление",
                                 lv.strength * 100);
            when = StringFormat("когда цена дойдёт до уровня (~%d бар. ≈ %d мин) и покажет разворотный бар или золотую стрелку · экспирация ~4 бара (%d мин)",
                                (int)MathCeil(bd / MathMax(g_atr * 0.3, Point())),
                                (int)(MathCeil(bd / MathMax(g_atr * 0.3, Point())) * ps / 60),
                                4 * ps / 60);
            expBars = 4;
           }
         else
            dir = 0;
        }
     }

   if(dir != 0)
     {
      string lotMsg = "";
      PlanLot(entry, sl, lotMsg);
      how = lotMsg;
      if(htfVote == dir)      { score++; why += "старшие ТФ за · "; }
      else if(htfVote != 0)   { why += "старшие ТФ против · "; }
      if(dNorm * dir > 0.08)  { score++; why += "дельта за · "; }
      else                    { why += "дельта не подтверждает · "; }
      if(structDir == dir)    { score++; why += StringFormat("структура за (%s) · ", structChoch ? "CHoCH" : "BOS"); }
      if(g_liquidOK)          { score++; }
      else                    { why += "низкая ликвидность · "; }
      if(spreadOK)            { score++; }
      else                    { why += "спред высокий · "; }
      if(g_newsLevel == 0)    { score++; }
      string grade = (score >= 5) ? "A" : ((score >= 3) ? "B" : "C");
      color dc = (dir == 1) ? InpColorBull : InpColorBear;
      PlanLabel(0, StringFormat("ПЛАН СДЕЛКИ · качество %s", grade), dc,
                "Качество = сколько факторов совпало (старшие ТФ, дельта, структура, ликвидность, спред, новости). A — 5-6 факторов, торгуйте уверенно. B — 3-4, входите меньшим объёмом. C — меньше 3, лучше пропустить.");
      PlanLabel(1, "Куда: " + where, dc,
                "Точка входа. «По рынку» — вход сразу после закрытия сигнального бара. «Лимитом» — выставьте ордер на указанной цене и дождитесь, пока цена придёт к ней сама.");
      PlanLabel(2, "Объём: " + how, clrSilver,
                "Лот рассчитан так, чтобы при срабатывании стопа вы потеряли не больше заданного процента депозита (параметр «Риск на сделку»).");
      PlanLabel(3, StringFormat("Защита: стоп %s · цель %s · R:R 1:%.1f",
                                DoubleToString(sl, _Digits),
                                DoubleToString(tp, _Digits),
                                MathAbs(tp - entry) / MathMax(MathAbs(entry - sl), Point())),
                clrSilver,
                "Стоп — за уровень/экстремум, цель — ближайший следующий уровень. Если R:R ниже 1:1.5, сделка математически невыгодна.");
      PlanLabel(4, "Когда: " + when, clrGold,
                "Момент входа и время жизни сделки. Для бинарных опционов экспирация = указанные бары; для форекса — держите позицию до стопа или цели.");
      PlanLabel(5, "Почему: " + why, clrSilver,
                "Факторы, на которых построен план. Чем больше «за», тем выше качество.");
     }
   else
     {
      double bd2 = DBL_MAX;
      double np2 = 0;
      for(int i = 0; i < g_levelCount; i++)
        {
         if(g_levels[i].broken) continue;
         double lp = g_levels[i].price;
         if(g_levels[i].isSlant)
            lp = lp + g_levels[i].slope * (double)g_levels[i].anchorIdx;
         if(g_levels[i].strength < 0.5 && g_levels[i].breakProb < 0.6) continue;
         double dd = MathAbs(price - lp);
         if(dd < bd2) { bd2 = dd; np2 = lp; }
        }
      int barsW = (int)MathCeil(bd2 / MathMax(g_atr * 0.3, Point()));
      PlanLabel(0, "ПЛАН СДЕЛКИ: ВЫЖДАТЬ", clrGold,
               "Сейчас нет подтверждённого входа: цена в середине зоны, свежих стрелок нет. Ждать — тоже позиция: вход без плана и есть главная ошибка.");
      PlanLabel(1, "Куда: ждите стрелку или подход к уровню", clrSilver,
                "Стрелки появляются у уровней и границ зоны стоимости. Чем ближе цена к уровню, тем выше шанс сигнала.");
      if(np2 > 0)
         PlanLabel(2, StringFormat("Когда: цена идёт к %s (≈%d бар. ≈ %d мин)",
                                   DoubleToString(np2, _Digits), barsW, barsW * ps / 60),
                   clrGold,
                   "Расчётное время хода до ближайшего сильного уровня. Там и будет разворотная зона — готовьтесь заранее.");
      else
         PlanLabel(2, "Когда: сильных уровней рядом нет", clrSilver,
                   "Двигайтесь на старшем таймфрейме или дождитесь формирования новых уровней.");
      PlanLabel(3, StringFormat("Объём: %s", (spreadOK ? "обычный" : "спред высокий — не скальпить")),
                (spreadOK ? clrSilver : C'225,150,110'),
                "При высоком спреде быстрые сделки убыточны: вход должен перекрыть и спред.");
      PlanLabel(4, "Почему: " + (g_newsLevel == 1
                                 ? "рядом новость средней важности"
                                 : "нет подтверждённого сигнала · цена вне зон"),
                clrSilver,
                "План появится автоматически, как только совпадут факторы: стрелка + уровень + дельта.");
     }
  }
//+------------------------------------------------------------------+
//| Блок решений: режим, цель, выдержка, экспирация (снизу слева)    |
//+------------------------------------------------------------------+
void DrawAdvice(const double price)
  {
   ObjectsDeleteAll(0, PFX + "ADV_");

   double dNorm = (g_cluster.totalVol > 0) ? g_cluster.delta / g_cluster.totalVol : 0;
   double range = g_cluster.vah - g_cluster.val;
   bool inBalance = (range > 0 && price > g_cluster.val + 0.25 * range &&
                     price < g_cluster.vah - 0.25 * range);

   datetime bt = (datetime)SeriesInfoInteger(_Symbol, _Period, SERIES_LASTBAR_DATE);

   string verdict = "ВЕРДИКТ: выждать — свежих сигналов нет";
   color vc = clrSilver;
   string vTip = "Итог всей аналитики одной строкой. «Выждать» — торговать сейчас не рекомендуется. Наведите на стрелку входа — там точка, стоп, цель, лот и R:R.";
   if(g_signalCount > 0)
     {
      SSignal sg = g_signals[g_signalCount - 1];
      if((long)(bt - sg.time) < 4 * PeriodSeconds())
        {
         verdict = StringFormat("ВЕРДИКТ: %s @ %s · стоп %s · цель %s · экспирация ~4 бар.",
                                (sg.dir == 1) ? "ПОКУПКА" : "ПРОДАЖА",
                                DoubleToString(sg.price, _Digits),
                                DoubleToString(sg.sl, _Digits),
                                DoubleToString(sg.tp, _Digits));
         vc = (sg.dir == 1) ? InpColorBull : InpColorBear;
         string rt = RiskText(sg.price, sg.sl, sg.tp);
         if(rt != "") vTip = vTip + "\n" + rt;
        }
     }
   AdvLabel(0, verdict, vc, vTip);

   string regime;
   color rc;
   if(inBalance && MathAbs(dNorm) < 0.2)      { regime = "ФЛЕТ / РАВНОВЕСИЕ"; rc = clrSilver; }
   else if(g_cluster.probUp > 0.60)            { regime = "ДАВЛЕНИЕ ВВЕРХ";    rc = InpColorBull; }
   else if(g_cluster.probUp < 0.40)            { regime = "ДАВЛЕНИЕ ВНИЗ";    rc = InpColorBear; }
   else                                        { regime = "БОРЬБА У РАВНОВЕСИЯ"; rc = clrSilver; }

   string dDir = (g_cluster.delta >= 0) ? "покупки" : "продажи";
   string htfStr = "";
   string tfNames[4];
   tfNames[0] = "M15"; tfNames[1] = "H1"; tfNames[2] = "H4"; tfNames[3] = "D1";
   for(int i = 0; i < 4; i++)
     {
      if(g_htfUse[i] && g_htfTrend[i] != 0)
        {
         htfStr = StringFormat(" · %s %s", tfNames[i], (g_htfTrend[i] == 1) ? "▲" : "▼");
         break;
        }
     }
   AdvLabel(1, StringFormat("Режим: %s · Дельта %+.0f (%s давят)%s",
                            regime, g_cluster.delta, dDir, htfStr), rc,
            "Режим рынка: куда сейчас давит объём. Дельта = разница объёмов покупок и продаж по тикам. Плюс — покупатели сильнее, минус — продавцы.");

   int tgt = -1;
   double tgtDist = DBL_MAX;
   double tgtPrice = 0;
   for(int i = 0; i < g_levelCount; i++)
     {
      double lp = g_levels[i].price;
      if(g_levels[i].isSlant) lp = lp + g_levels[i].slope * (double)g_levels[i].anchorIdx;
      double d = MathAbs(price - lp);
      if(d < tgtDist) { tgtDist = d; tgt = i; tgtPrice = lp; }
     }

   int barsTo = 0;
   int mins = 0;
   if(tgt >= 0)
     {
      SLevel lv = g_levels[tgt];
      string role = lv.broken ? "Пробитый" : (lv.type == 1 ? "Поддержка" : "Сопротивление");
      string effect = (lv.breakProb > 0.6) ? "пропустит" :
                      (lv.strength > 0.6 ? "задержит" : "50/50");
      double align = (lv.type == 1) ? dNorm : -dNorm;
      double speed = g_atr * ((align > 0) ? 0.35 : 0.18);
      barsTo = (int)MathCeil(tgtDist / MathMax(speed, Point()));
      mins = barsTo * PeriodSeconds() / 60;
      AdvLabel(2, StringFormat("Цель: %s %s · %s (сил. %.0f%%) · ~%d бар. ≈ %d мин",
                               role, DoubleToString(tgtPrice, _Digits), effect,
                               MathMax(lv.strength, lv.breakProb) * 100, barsTo, mins),
               (lv.type == 1) ? InpColorSupport : InpColorResist,
               "Ближайший уровень-цель. «Задержит» — у уровня будет борьба, цена вряд ли пройдёт сразу. «Пропустит» — вероятен пробой. Время = расчёт хода до цели: ориентир, какую экспирацию выбирать.");

      string advice;
      color ac;
      if(tgtDist < g_atr * 0.3 && lv.breakProb > 0.6)
        { advice = "ЖДАТЬ ПРОБОЙ · вход только после ретеста"; ac = clrGold; }
      else if(tgtDist < g_atr * 0.3 && lv.strength > 0.6)
        { advice = "ГОТОВИТЬСЯ К ОТБОЮ · ждите разворотный бар"; ac = InpColorBull; }
      else if(inBalance)
        { advice = "ВЫЖДАТЬ · цена в равновесии, работайте от границ зоны"; ac = clrSilver; }
      else
        { advice = StringFormat("ДЕЙСТВОВАТЬ ПО СТРЕЛКАМ · экспирация ~%d бар. (%d мин)",
                                barsTo, mins); ac = InpColorText; }
      AdvLabel(3, "Совет: " + advice, ac,
               "Конкретное действие сейчас. «Ждать пробой» — не входите до закрытия бара за уровнем. «Готовиться к отбою» — входите только по стрелке. «Выждать» — рынок без чёткого движения, сделки рискованны.");
     }
   else
      AdvLabel(2, "Цель: уровни не найдены", clrSilver);

   if(g_scalpCount > 0)
     {
      SSignal sg = g_scalps[g_scalpCount - 1];
      AdvLabel(4, StringFormat("Скальп: %s @ %s · экспирация 2-4 бара",
                               (sg.dir == 1) ? "покупка" : "продажа",
                               DoubleToString(sg.price, _Digits)),
               (sg.dir == 1) ? C'110,190,205' : C'175,140,205',
               "Быстрая сделка для малой экспирации: отбой от границы зоны стоимости с подтверждением дельтой. Голубые стрелки — покупка, фиолетовые — продажа.");
     }
   else
      AdvLabel(4, "Скальп: ждите отбоя от границ зоны стоимости", clrGray,
               "Быстрые сделки появляются на отбое от верхней/нижней границы зоны стоимости (VA) с подтверждением дельтой.");

   if(g_newsLevel > 0)
      AdvLabel(8, g_newsText,
               (g_newsLevel == 2) ? C'235,110,110' : clrGold,
               "Экономический календарь MT5. За 30 минут до важной новости и 15 минут после не открывайте сделки: спред расширяется, цена делает резкие выбросы в обе стороны.");

   double sp = (double)SymbolInfoInteger(_Symbol, SYMBOL_SPREAD);
   string spStr = StringFormat("спред %.0f пт", sp);
   color spCol = clrSilver;
   if(g_normSpread > 0 && sp > g_normSpread * 2.0)
     {
      spStr = StringFormat("спред %.0f пт (норма %.0f) — ВЫСОКИЙ, не скальпить", sp, g_normSpread);
      spCol = C'225,150,110';
     }
   string liqStr = g_liquidOK ? "норма" : "низкая";
   AdvLabel(5, StringFormat("Сессия: %s · ликвидность %s · %s",
                            g_sessionStr, liqStr, spStr),
            (g_liquidOK && spCol == clrSilver) ? clrSilver : C'225,150,110',
            "Время по GMT определяет ликвидность. В азиатскую сессию и вечер движение слабое — скальп-сигналы ненадёжны. Высокий спред (в 2+ раза выше нормы) делает быстрые сделки убыточными: вход должен перекрыть и спред.");

   string radar = "Радар: ";
   int radarN = 0;
   for(int i = 0; i < g_radarCount; i++)
     {
      if(g_radarTrend[i] == 0) continue;
      if(radarN > 0) radar += " · ";
      radar += StringFormat("%s %s", g_radarNames[i], (g_radarTrend[i] == 1) ? "▲" : "▼");
      if(MathAbs(g_radarCorr[i]) >= 0.6)
         radar += StringFormat("(%+.0f%%)", g_radarCorr[i] * 100);
      radarN++;
     }
   if(radarN == 0) radar += "нет данных";
   AdvLabel(6, radar, clrSilver,
            "Быстрая сводка по другим инструментам: тренд по EMA50 текущего таймфрейма и корреляция с вашим символом (в скобках). Корреляция выше 60% — не открывайте одинаковые позиции по обоим инструментам: это удвоение риска, а не диверсификация.");

   if(g_statTotal > 0)
     {
      double wr = 100.0 * g_statWin / g_statTotal;
      color stCol = (wr >= 55) ? InpColorBull : ((wr < 45) ? InpColorBear : clrSilver);
      AdvLabel(7, StringFormat("Стрелки на истории: %d из %d в плюс (%.0f%%) · ср. R:R 1:%.1f",
                               g_statWin, g_statTotal, wr, g_statRR), stCol,
               "Проверка сигналов на вашем графике: сколько стрелок дошло бы до цели раньше стопа (горизонт 30 баров). Это история, а не гарантия: смотрите динамику и подтверждайте фильтрами.");
     }
   else
      AdvLabel(7, "Стрелки на истории: пока недостаточно сигналов", clrGray,
               "Как только на графике наберётся несколько отработанных стрелок, здесь появится их статистика: доля дошедших до цели и среднее соотношение риск/прибыль.");

   DrawPlan(price);
  }
//+------------------------------------------------------------------+
void AdvLabel(const int line, const string text, const color col, const string tip = "")
  {
   string nm = PFX + "ADV_L" + IntegerToString(line);
   ObjectCreate(0, nm, OBJ_LABEL, 0, 0, 0);
   ObjectSetInteger(0, nm, OBJPROP_CORNER, CORNER_LEFT_LOWER);
   ObjectSetInteger(0, nm, OBJPROP_ANCHOR, ANCHOR_LEFT_LOWER);
   ObjectSetInteger(0, nm, OBJPROP_XDISTANCE, 10);
   ObjectSetInteger(0, nm, OBJPROP_YDISTANCE, 6 + line * 17);
   ObjectSetString(0, nm, OBJPROP_TEXT, text);
   ObjectSetInteger(0, nm, OBJPROP_COLOR, col);
   ObjectSetInteger(0, nm, OBJPROP_FONTSIZE, 9);
   ObjectSetString(0, nm, OBJPROP_FONT, "Segoe UI");
   if(tip != "") ObjectSetString(0, nm, OBJPROP_TOOLTIP, WrapText(tip));
   ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
  }
//+------------------------------------------------------------------+
//| Риск-менеджмент: лот под заданный риск и соотношение R:R         |
//+------------------------------------------------------------------+
string RiskText(const double entry, const double sl, const double tp)
  {
   double balance = (InpDeposit > 0) ? InpDeposit : AccountInfoDouble(ACCOUNT_BALANCE);
   double riskMoney = balance * InpRiskPercent / 100.0;
   double tickSize = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   double tickValue = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE);
   double slDist = MathAbs(entry - sl);
   double tpDist = MathAbs(tp - entry);
   if(tickSize <= 0 || tickValue <= 0 || slDist <= 0) return("");

   double lossPerLot = slDist / tickSize * tickValue;
   if(lossPerLot <= 0) return("");
   double lot = riskMoney / lossPerLot;
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double minLot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double maxLot = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   if(step > 0) lot = MathFloor(lot / step) * step;
   if(lot < minLot)
      return(StringFormat("Риск %.1f%%: депозита не хватает на минимальный лот с этим стопом", InpRiskPercent));
   if(lot > maxLot) lot = maxLot;
   double rr = tpDist / slDist;
   return(StringFormat("Риск %.1f%% ≈ %.0f %s · лот %.2f · R:R 1:%.1f",
                       InpRiskPercent, riskMoney,
                       AccountInfoString(ACCOUNT_CURRENCY), lot, rr));
  }
//+------------------------------------------------------------------+
//| Статистика: сколько стрелок отработало в плюс на истории         |
//+------------------------------------------------------------------+
void ComputeStats(const double &h[], const double &l[])
  {
   g_statWin = 0;
   g_statTotal = 0;
   double rrSum = 0;
   int rrN = 0;

   for(int i = 0; i < g_signalCount; i++)
     {
      SSignal sg = g_signals[i];
      if(sg.bar < 3) continue;
      int stop = MathMax(sg.bar - 30, 0);
      int res = 0;
      for(int k = sg.bar - 1; k >= stop; k--)
        {
         if(sg.dir == 1)
           {
            if(l[k] <= sg.sl) { res = -1; break; }
            if(h[k] >= sg.tp) { res = 1; break; }
           }
         else
           {
            if(h[k] >= sg.sl) { res = -1; break; }
            if(l[k] <= sg.tp) { res = 1; break; }
           }
        }
      if(res == 0) continue;
      g_statTotal++;
      if(res == 1) g_statWin++;
      double slDist = MathAbs(sg.price - sg.sl);
      if(slDist > 0) { rrSum += MathAbs(sg.tp - sg.price) / slDist; rrN++; }
     }
   g_statRR = (rrN > 0) ? rrSum / rrN : 0;
  }
//+------------------------------------------------------------------+
//| Сессия и спред: когда торговать можно, когда опасно              |
//+------------------------------------------------------------------+
void UpdateSession()
  {
   datetime gmt = TimeGMT();
   MqlDateTime st;
   TimeToStruct(gmt, st);
   int h = st.hour;
   g_liquidOK = true;

   if(st.day_of_week == 0 || st.day_of_week == 6)
      g_sessionStr = "Выходные";
   else if(h >= 12 && h < 20)
      g_sessionStr = "Лондон + Нью-Йорк";
   else if(h >= 7 && h < 12)
      g_sessionStr = "Лондон";
   else if(h >= 20)
      g_sessionStr = "Вечер США";
   else
     {
      g_sessionStr = "Азия";
      g_liquidOK = false;
     }
  }
//+------------------------------------------------------------------+
void UpdateSpread()
  {
   double sp = (double)SymbolInfoInteger(_Symbol, SYMBOL_SPREAD);
   if(g_normSpread <= 0) g_normSpread = sp;
   g_normSpread = g_normSpread * 0.995 + sp * 0.005;
  }
//+------------------------------------------------------------------+
//| Радар инструментов: тренд и корреляция с текущим символом        |
//+------------------------------------------------------------------+
void UpdateRadar(const double &c[])
  {
   double own[];
   ArraySetAsSeries(own, true);
   int nOwn = CopyClose(_Symbol, PERIOD_CURRENT, 1, 50, own);
   if(nOwn < 50) nOwn = 0;

   for(int i = 0; i < g_radarCount; i++)
     {
      g_radarTrend[i] = 0;
      if(g_radarHandle[i] == INVALID_HANDLE) continue;
      double ema[];
      ArraySetAsSeries(ema, true);
      if(CopyBuffer(g_radarHandle[i], 0, 1, 1, ema) < 1) continue;
      double cl = iClose(g_radarNames[i], PERIOD_CURRENT, 1);
      if(cl <= 0) continue;
      g_radarTrend[i] = (cl > ema[0]) ? 1 : -1;

      g_radarCorr[i] = 0;
      if(nOwn >= 50)
        {
         double other[];
         ArraySetAsSeries(other, true);
         if(CopyClose(g_radarNames[i], PERIOD_CURRENT, 1, 50, other) >= 50)
            g_radarCorr[i] = Correlation(own, other, 50);
        }
     }
  }
//+------------------------------------------------------------------+
double Correlation(const double &a[], const double &b[], const int n)
  {
   double sa = 0, sb = 0;
   for(int i = 0; i < n; i++) { sa += a[i]; sb += b[i]; }
   double ma = sa / n, mb = sb / n;
   double cov = 0, va = 0, vb = 0;
   for(int i = 0; i < n; i++)
     {
      double da = a[i] - ma;
      double db = b[i] - mb;
      cov += da * db;
      va += da * da;
      vb += db * db;
     }
   if(va <= 0 || vb <= 0) return(0);
   return(cov / MathSqrt(va * vb));
  }
//+------------------------------------------------------------------+
//| Метка крупного объёма: след крупного игрока в тиках              |
//+------------------------------------------------------------------+
void DrawBigTrade(const datetime &t[])
  {
   ObjectsDeleteAll(0, PFX + "BIG_");
   if(!g_bigTrade || g_bigTradeTime == 0) return;
   if(g_cluster.bars <= 0) return;
   if(g_bigTradeTime < t[g_cluster.bars]) return;

   string nm = PFX + "BIG_0";
   ObjectCreate(0, nm, OBJ_TEXT, 0, g_bigTradeTime, g_bigTradePrice);
   ObjectSetString(0, nm, OBJPROP_TEXT, "КРУПНЫЙ ОБЪЁМ");
   ObjectSetInteger(0, nm, OBJPROP_COLOR, C'170,130,200');
   ObjectSetInteger(0, nm, OBJPROP_FONTSIZE, 6);
   ObjectSetInteger(0, nm, OBJPROP_ANCHOR, ANCHOR_LOWER);
   ObjectSetString(0, nm, OBJPROP_TOOLTIP,
                   WrapText("Одна сделка (или пачка) в десятки раз больше средней — след крупного игрока. Смотрите, куда пошла цена после: туда и держится давление."));
   ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
  }
//+------------------------------------------------------------------+
//| Перенос длинных строк в подсказках                               |
//+------------------------------------------------------------------+
string WrapText(const string src, const int width = 58)
  {
   int len = StringLen(src);
   if(len <= width) return(src);
   string out = "";
   int pos = 0;
   bool first = true;
   while(pos < len)
     {
      int space = -1;
      int lim = MathMin(pos + width, len);
      for(int i = pos; i < lim; i++)
         if(StringGetCharacter(src, i) == ' ') space = i;
      int take = (space > pos) ? (space - pos) : (lim - pos);
      if(!first) out += "\n";
      out += StringSubstr(src, pos, take);
      first = false;
      pos += take;
      while(pos < len && StringGetCharacter(src, pos) == ' ') pos++;
     }
   return(out);
  }
//+------------------------------------------------------------------+
//| Мультифакторный детектор разворотов: золотые стрелки             |
//+------------------------------------------------------------------+
void CalcRSI(const double &c[], const int need, double &rsi[])
  {
   ArrayResize(rsi, need);
   for(int b = 0; b < need; b++)
     {
      double g = 0, lss = 0;
      for(int k = 1; k <= 14 && b + k < need; k++)
        {
         double d = c[b + k - 1] - c[b + k];
         if(d > 0) g += d;
         else lss -= d;
        }
      if(lss > 0) rsi[b] = 100.0 - 100.0 / (1.0 + (g / 14.0) / (lss / 14.0));
      else rsi[b] = (g > 0) ? 100.0 : 50.0;
     }
  }
//+------------------------------------------------------------------+
void FindReversals(const int need, const double &o[], const double &h[], const double &l[],
                   const double &c[], const datetime &t[])
  {
   double rsi[];
   CalcRSI(c, need, rsi);
   int lastB = 100000;
   int scan = MathMin(120, need - InpPivotPeriod - 12);

   for(int b = scan; b >= InpPivotPeriod + 2; b--)
     {
      if(lastB != 100000 && b - lastB < 5) continue;

      int w1 = b + 1;
      int w2 = MathMin(b + 10, need - 1);
      if(w2 <= w1) continue;
      double prevLL = l[ArrayMinimum(l, w1, w2 - w1 + 1)];
      double prevHH = h[ArrayMaximum(h, w1, w2 - w1 + 1)];
      int bD = MathMin(b, g_cluster.bars);
      double dBar = g_cluster.barDelta[bD];
      bool hasDelta = (b <= g_cluster.bars);

      int htfTrend = 0;
      for(int i = 0; i < 4; i++)
         if(g_htfUse[i]) { htfTrend = g_htfTrend[i]; break; }

      double range = h[b] - l[b];
      if(range <= 0) continue;
      double lowerWick = MathMin(o[b], c[b]) - l[b];
      double upperWick = h[b] - MathMax(o[b], c[b]);

      int bScore = 0;
      string bFactors = "";
      if(l[b] <= prevLL && c[b] > prevLL) { bScore++; bFactors += "снятие стопов снизу; "; }
      if(hasDelta && dBar > 0.4 * g_cluster.avgBarVol) { bScore++; bFactors += "поглощение покупками; "; }
      if(hasDelta && l[b] <= prevLL && dBar > 0) { bScore++; bFactors += "дельта против падения; "; }
      if(rsi[b] < 32 && rsi[b] <= rsi[b + 1]) { bScore++; bFactors += "перепроданность (RSI<32); "; }
      if(lowerWick >= 0.55 * range && c[b] > o[b]) { bScore++; bFactors += "длинный хвост снизу; "; }
      if(htfTrend >= 0 && g_htfUse[0]) { bScore++; bFactors += "старший ТФ не против; "; }

      int sScore = 0;
      string sFactors = "";
      if(h[b] >= prevHH && c[b] < prevHH) { sScore++; sFactors += "снятие стопов сверху; "; }
      if(hasDelta && dBar < -0.4 * g_cluster.avgBarVol) { sScore++; sFactors += "поглощение продажами; "; }
      if(hasDelta && h[b] >= prevHH && dBar < 0) { sScore++; sFactors += "дельта против роста; "; }
      if(rsi[b] > 68 && rsi[b] >= rsi[b + 1]) { sScore++; sFactors += "перекупленность (RSI>68); "; }
      if(upperWick >= 0.55 * range && c[b] < o[b]) { sScore++; sFactors += "длинный хвост сверху; "; }
      if(htfTrend <= 0 && g_htfUse[0]) { sScore++; sFactors += "старший ТФ не против; "; }

      if(bScore >= InpRevScoreMin)
        {
         AddRev(t[b], l[b], 1, bScore, bFactors);
         lastB = b;
         continue;
        }
      if(sScore >= InpRevScoreMin)
        {
         AddRev(t[b], h[b], -1, sScore, sFactors);
         lastB = b;
        }
     }
  }
//+------------------------------------------------------------------+
void AddRev(const datetime time, const double price, const int dir,
            const int score, const string factors)
  {
   if(g_revCount >= 30) return;
   ArrayResize(g_revs, g_revCount + 1);
   g_revs[g_revCount].time = time;
   g_revs[g_revCount].price = price;
   g_revs[g_revCount].dir = dir;
   g_revs[g_revCount].reason = factors;
   g_revs[g_revCount].bar = score;
   g_revCount++;
  }
//+------------------------------------------------------------------+
void DrawReversals(const datetime &t[])
  {
   ObjectsDeleteAll(0, PFX + "REV_");
   int maxDraw = MathMax(0, g_revCount - 20);
   for(int i = 0; i < g_revCount; i++)
     {
      if(i < maxDraw) continue;
      SSignal rv = g_revs[i];
      string nm = PFX + "REV_" + IntegerToString(i);
      double offset = g_atr * 0.45;
      ObjectCreate(0, nm, OBJ_ARROW, 0, rv.time, rv.price);
      ObjectSetInteger(0, nm, OBJPROP_ARROWCODE, (rv.dir == 1) ? 233 : 234);
      ObjectSetInteger(0, nm, OBJPROP_COLOR, C'240,200,110');
      ObjectSetInteger(0, nm, OBJPROP_WIDTH, 1);
      if(rv.dir == 1)
        {
         ObjectSetDouble(0, nm, OBJPROP_PRICE, rv.price - offset);
         ObjectSetInteger(0, nm, OBJPROP_ANCHOR, ANCHOR_TOP);
        }
      else
        {
         ObjectSetDouble(0, nm, OBJPROP_PRICE, rv.price + offset);
         ObjectSetInteger(0, nm, OBJPROP_ANCHOR, ANCHOR_BOTTOM);
        }
      ObjectSetString(0, nm, OBJPROP_TOOLTIP,
                      StringFormat("РАЗВОРОТ: совпало %d факторов:\n%s\nВход — только после закрытия бара в новую сторону. Стоп — за экстремум бара.",
                                   rv.bar, WrapText(rv.reason, 56)));
      ObjectSetInteger(0, nm, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, nm, OBJPROP_HIDDEN, true);
      ObjectSetInteger(0, nm, OBJPROP_BACK, false);
     }
  }
//+------------------------------------------------------------------+
//| Алерты: подход, пробой, новый сигнал                             |
//+------------------------------------------------------------------+
void CheckAlerts(const int need, const double &h[], const double &l[], const double &c[])
  {
   if(!InpAlerts) return;
   if(g_newsLevel == 2) return;
   datetime barTime = (datetime)SeriesInfoInteger(_Symbol, _Period, SERIES_LASTBAR_DATE);

   if(g_breakAlert != "" && barTime != g_breakAlertBar)
     {
      Alert(g_breakAlert);
      if(InpSounds) PlaySound("alert2.wav");
      g_breakAlertBar = barTime;
     }

   if(g_signalAlert != "" && barTime != g_signalAlertBar)
     {
      Alert(g_signalAlert);
      if(InpSounds) PlaySound("alert.wav");
      g_signalAlertBar = barTime;
     }

   if(barTime == g_approachAlertBar) return;
   for(int i = 0; i < g_levelCount; i++)
     {
      if(g_levels[i].broken || g_levels[i].isSlant) continue;
      double dist = MathAbs(c[0] - g_levels[i].price);
      if(dist > g_atr * InpAlertDistATR) continue;
      string act;
      double prob;
      if(g_levels[i].breakProb >= 0.5) { act = "пробой"; prob = g_levels[i].breakProb; }
      else                             { act = "отбой";  prob = g_levels[i].strength; }
      Alert(StringFormat("%s: цена у уровня %s. Вероятность %s %.0f%%",
                         _Symbol, DoubleToString(g_levels[i].price, _Digits),
                         act, prob * 100.0));
      if(InpSounds) PlaySound("ok.wav");
      g_approachAlertBar = barTime;
      break;
     }
  }
//+------------------------------------------------------------------+
