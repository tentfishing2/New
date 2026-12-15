# ============================================================
# ⚛️ QUANTUM EDGE ULTIMATE — Professional Trading System
# Версия 5.0  ·  новый интерфейс «Terminal»
# ============================================================
# Основа: QUANTUM EDGE PRO 4.0 + лучшие идеи из ML PRO SIGNALS
# (UT Bot, регрессионный канал, структура рынка, сессии).
#
# Что внутри (всё работает скрыто, автоматически):
#  • 22 независимых модуля анализа (Калман, лента EMA, пробой Дончиана,
#    дельта объёма, Фишер, профиль объёма, Фибо OTE и др.) + старший ТФ
#  • Определение режима рынка (тренд / флэт / сжатие / волатильность)
#    — веса модулей подстраиваются под режим
#  • Smart Money: BOS/CHoCH, FVG, Order Block, снятие ликвидности
#  • Настоящий ML (HistGradientBoosting), обучение в фоне, с проверкой
#    на отложенной выборке — если нет преимущества, ML молчит
#  • Самообучение весов: бот сам отслеживает итог каждого сигнала
#    (SL/TP) и усиливает те модули, которые реально работают
#  • Фильтры: сессия, спред, новостной всплеск, противотренд
#  • Режим «ЧИСТЫЙ ИИ»: по кнопке «Анализировать рынок» снимок рынка отправляется
#    в ансамбль нейросетей (облачные GPT через бесплатный шлюз без API-ключа +
#    локальные MLP/ESN/ELM), голоса сводятся в итоговый сигнал ↑/↓
#  • Только закрытые свечи — сигналы не перерисовываются
#  • Тяжёлые расчёты в фоновом потоке — интерфейс не тормозит
#  • У каждого сигнала: класс (A+/A/B), вход, SL, TP1, TP2
# ============================================================

import sys
import os
import json
import math
import time
import queue
import logging
import threading
import warnings
import urllib.request
import urllib.error
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from PyQt5.QtWidgets import *
from PyQt5.QtCore import *
from PyQt5.QtGui import *

try:
    import MetaTrader5 as mt5
except Exception:                      # MT5 не установлен — интерфейс всё равно запустится
    mt5 = None

try:
    import winsound
except Exception:                      # не Windows
    winsound = None

try:
    import joblib
except Exception:
    joblib = None

try:
    from sklearn.ensemble import HistGradientBoostingClassifier
except Exception:
    HistGradientBoostingClassifier = None

warnings.filterwarnings('ignore')

for _d in ('models', 'signals', 'logs'):
    os.makedirs(_d, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/trading_bot.log', encoding='utf-8'),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger('quantum')

# ============================================================
# КОНФИГУРАЦИЯ
# ============================================================
CONFIG = {
    'ui_refresh_ms': 200,
    'worker_sleep': 0.25,            # пауза цикла фонового потока, сек
    'bars': 450,                     # баров для анализа (+1 формирующийся)
    'min_bars': 260,
    'train_bars': 4000,              # баров для обучения ML
    'ml_retrain_minutes': 60,
    'ml_horizon': 10,                # горизонт разметки (баров)
    'ml_barrier_atr': 1.0,           # барьер в ATR
    'min_confidence': 0.40,          # порог выдачи сигнала (класс B)
    'grade_a': 0.60,
    'grade_aplus': 0.80,
    'evidence_scale': 3.6,           # шкала насыщения свидетельств (меньше — больше сигналов)
    'conflict_weight': 0.85,         # насколько противоположные голоса гасят свидетельства
    'perf_prior': 6,                 # сглаживание оценки надёжности модулей
    'scan_background': False,        # фон-скан отключён: анализ и сигналы — только по выбранной паре
    'scan_max_symbols': 30,
    'scan_per_cycle': 3,
    'min_aligned_modules': 2,
    'min_aligned_categories': 1,
    'max_opposition': 0.65,          # доля противоположных голосов
    'spike_atr_mult': 3.2,           # новостной всплеск
    'max_spread_atr': 0.9,          # спред / ATR
    'signal_cooldown_seconds': 6,
    'intrabar_scan_seconds': 4,     # ранние сигналы на формирующейся свече
    'sound_enabled': True,
    'sound_buy_freq': 880,
    'sound_sell_freq': 440,
    'sound_duration': 260,
    'perf_horizon_bars': 24,
    'watch_pairs': ['EURUSD', 'GBPUSD', 'USDJPY', 'AUDUSD', 'USDCAD', 'NZDUSD'],
    # --- нейросети-LLM (облако, бесплатно) ---
    'ai_snapshot_bars': 120,          # история для снимка рынка, который уходит в сети
    'ai_timeout': 30,                 # сек ожидания ответа одной сети
    'ai_retries': 2,                  # повторов на сеть при сбое/лимите
    'ai_deadline': 110,               # общий бюджет времени на опрос всех сетей, сек
    'ai_votes_min': 2,                # минимум сетей для итогового сигнала
    'pollinations_key': '',           # опционально: бесплатный ключ pollinations.ai
    'openrouter_key': '',             # опционально: бесплатный ключ openrouter.ai (:free модели)
    'openrouter_models': ['deepseek/deepseek-chat-v3.1:free', 'meta-llama/llama-3.3-70b-instruct:free',
                          'mistralai/mistral-small-3.2-24b-instruct:free', 'google/gemma-3-27b-it:free'],
}

TF_SECONDS = {'M1': 60, 'M5': 300, 'M15': 900, 'M30': 1800, 'H1': 3600, 'H4': 14400, 'D1': 86400}
HTF_MAP = {'M1': 'M15', 'M5': 'H1', 'M15': 'H4', 'M30': 'H4', 'H1': 'D1', 'H4': 'D1', 'D1': 'D1'}

# Базовые веса, категории и реакция на режим
MODULES = {
    #  имя          вес   категория
    'trend':      (1.2, 'TREND'),
    'ut_bot':     (0.9, 'TREND'),
    'ichimoku':   (0.8, 'TREND'),
    'structure':  (1.3, 'TREND'),
    'momentum':   (1.0, 'MOMENTUM'),
    'squeeze':    (1.0, 'MOMENTUM'),
    'volume':     (0.8, 'MOMENTUM'),
    'ml':         (1.6, 'MOMENTUM'),
    'patterns':   (0.9, 'REVERSAL'),
    'divergence': (1.3, 'REVERSAL'),
    'sr':         (1.0, 'REVERSAL'),
    'channel':    (0.9, 'REVERSAL'),
    'vwap':       (0.7, 'REVERSAL'),
    'smc':        (1.5, 'SMC'),
    'sweep':      (1.2, 'SMC'),
    # --- премиум-модули v5.1 ---
    'kalman':     (1.0, 'TREND'),
    'ribbon':     (0.8, 'TREND'),
    'breakout':   (0.9, 'MOMENTUM'),
    'delta':      (0.9, 'MOMENTUM'),
    'fisher':     (0.7, 'MOMENTUM'),
    'vprofile':   (0.9, 'REVERSAL'),
    'fib':        (1.3, 'SMC'),
    'nn':         (1.8, 'AI'),
}

REGIME_MULT = {
    'TREND':    {'trend': 1.25, 'ut_bot': 1.25, 'ichimoku': 1.2, 'structure': 1.2, 'momentum': 1.1,
                 'squeeze': 1.0, 'sr': 0.8, 'channel': 0.9, 'vwap': 0.8, 'divergence': 0.85,
                 'patterns': 0.9, 'smc': 1.1, 'kalman': 1.2, 'ribbon': 1.2, 'breakout': 1.15,
                 'delta': 1.0, 'fisher': 0.85, 'vprofile': 0.85, 'fib': 1.1},
    'RANGE':    {'trend': 0.7, 'ut_bot': 0.7, 'ichimoku': 0.7, 'structure': 0.9, 'momentum': 1.0,
                 'sr': 1.25, 'channel': 1.25, 'vwap': 1.2, 'divergence': 1.2, 'patterns': 1.15,
                 'sweep': 1.2, 'squeeze': 1.1, 'kalman': 0.75, 'ribbon': 0.7, 'breakout': 0.8,
                 'delta': 1.0, 'fisher': 1.2, 'vprofile': 1.3, 'fib': 1.0},
    'SQUEEZE':  {'squeeze': 1.5, 'trend': 0.9, 'sr': 1.0, 'breakout': 1.4, 'ribbon': 0.8, 'kalman': 0.9},
    'VOLATILE': {k: 0.9 for k in MODULES},
}

# Облачные нейросети без API-ключа (Pollinations — бесплатный OpenAI-совместимый шлюз).
# Каждая запись — отдельный голос ансамбля (своя модель/сид).
CLOUD_NETS = [
    {'id': 'gpt_a', 'label': 'GPT · облако A', 'endpoint': 'pollinations', 'model': 'openai', 'seed': 11, 'w': 1.0},
    {'id': 'gpt_b', 'label': 'GPT · облако B', 'endpoint': 'pollinations', 'model': 'openai', 'seed': 73, 'w': 0.9},
    {'id': 'gpt_c', 'label': 'GPT · облако C', 'endpoint': 'pollinations', 'model': 'openai', 'seed': 137, 'w': 0.8},
]

MODULE_TITLES = {
    'trend': 'Тренд', 'ut_bot': 'UT Bot', 'ichimoku': 'Ишимоку', 'structure': 'Структура',
    'momentum': 'Моментум', 'squeeze': 'Сжатие', 'volume': 'Объём', 'ml': 'ML',
    'patterns': 'Свечи', 'divergence': 'Дивергенция', 'sr': 'Уровни', 'channel': 'Канал',
    'vwap': 'VWAP', 'smc': 'Smart Money', 'sweep': 'Ликвидность',
    'kalman': 'Калман', 'ribbon': 'Лента EMA', 'breakout': 'Пробой', 'delta': 'Дельта',
    'fisher': 'Фишер', 'vprofile': 'Профиль', 'fib': 'Фибо OTE', 'nn': 'Нейросети',
}


# ============================================================
# ИНДИКАТОРЫ (чистый numpy/pandas — без TA-Lib)
# ============================================================
def _ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False).mean().values


def _sma(x, n):
    return pd.Series(x).rolling(n).mean().values


def _wilder(x, n):
    return pd.Series(x).ewm(alpha=1.0 / n, adjust=False).mean().values


def _rsi(c, n=14):
    d = np.diff(c, prepend=c[0])
    up = _wilder(np.where(d > 0, d, 0.0), n)
    dn = _wilder(np.where(d < 0, -d, 0.0), n)
    with np.errstate(divide='ignore', invalid='ignore'):
        rs = up / dn
        r = 100.0 - 100.0 / (1.0 + rs)
    r = np.where(dn == 0, np.where(up == 0, 50.0, 100.0), r)
    return r


def _true_range(h, l, c):
    pc = np.roll(c, 1)
    pc[0] = c[0]
    return np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))


def _atr(h, l, c, n=14):
    return _wilder(_true_range(h, l, c), n)


def _adx(h, l, c, n=14):
    up = np.diff(h, prepend=h[0])
    dn = -np.diff(l, prepend=l[0])
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    atr = _wilder(_true_range(h, l, c), n)
    with np.errstate(divide='ignore', invalid='ignore'):
        pdi = 100 * _wilder(pdm, n) / atr
        mdi = 100 * _wilder(mdm, n) / atr
        dx = 100 * np.abs(pdi - mdi) / (pdi + mdi)
    dx = np.nan_to_num(dx)
    return _wilder(dx, n), np.nan_to_num(pdi), np.nan_to_num(mdi)


def _macd(c, f=12, s=26, sg=9):
    m = _ema(c, f) - _ema(c, s)
    sig = _ema(m, sg)
    return m, sig, m - sig


def _stoch(h, l, c, k=14, d=3):
    hh = pd.Series(h).rolling(k).max().values
    ll = pd.Series(l).rolling(k).min().values
    with np.errstate(divide='ignore', invalid='ignore'):
        kk = 100 * (c - ll) / (hh - ll)
    return kk, _sma(np.nan_to_num(kk, nan=50.0), d)


def _bbands(c, n=20, k=2.0):
    m = _sma(c, n)
    sd = pd.Series(c).rolling(n).std(ddof=0).values
    return m + k * sd, m, m - k * sd


def _cmf(h, l, c, v, n=20):
    rng = h - l
    with np.errstate(divide='ignore', invalid='ignore'):
        mfm = np.where(rng > 0, ((c - l) - (h - c)) / rng, 0.0)
    mfv = mfm * v
    with np.errstate(divide='ignore', invalid='ignore'):
        return pd.Series(mfv).rolling(n).sum().values / pd.Series(v).rolling(n).sum().values


def _obv(c, v):
    return np.cumsum(np.sign(np.diff(c, prepend=c[0])) * v)


def _pivots(h, l, k=3):
    """Подтверждённые свинг-точки (без перерисовки: нужны k баров справа)."""
    w = 2 * k + 1
    hmax = pd.Series(h).rolling(w, center=True).max().values
    lmin = pd.Series(l).rolling(w, center=True).min().values
    ph = [(i, h[i]) for i in np.where(h == hmax)[0]]
    pl = [(i, l[i]) for i in np.where(l == lmin)[0]]
    return ph, pl


def _hurst(c, maxlag=20):
    try:
        x = np.log(c[-200:])
        lags = np.arange(2, maxlag)
        tau = np.array([np.std(x[lg:] - x[:-lg]) for lg in lags])
        ok = tau > 0
        if ok.sum() < 5:
            return 0.5
        return float(np.polyfit(np.log(lags[ok]), np.log(tau[ok]), 1)[0])
    except Exception:
        return 0.5


def _efficiency_ratio(c, n=20):
    if len(c) <= n:
        return 0.0
    net = abs(c[-1] - c[-n - 1])
    path = np.sum(np.abs(np.diff(c[-n - 1:])))
    return float(net / path) if path > 0 else 0.0


def _rank(arr, n=100):
    a = arr[-n:]
    a = a[~np.isnan(a)]
    if len(a) < 10:
        return 0.5
    return float((a <= a[-1]).mean())


def _num(x, default=0.0):
    try:
        v = float(x)
        return default if (math.isnan(v) or math.isinf(v)) else v
    except Exception:
        return default


def epoch_seconds(series):
    """Секунды с 1970 для колонки времени (независимо от разрешения datetime)."""
    return ((series - pd.Timestamp('1970-01-01')) // pd.Timedelta(seconds=1)).values.astype('int64')


def compute_indicators(df):
    o = df['open'].values.astype(np.float64)
    h = df['high'].values.astype(np.float64)
    l = df['low'].values.astype(np.float64)
    c = df['close'].values.astype(np.float64)
    v = df['tick_volume'].values.astype(np.float64)
    I = {'o': o, 'h': h, 'l': l, 'c': c, 'v': v, 'n': len(c)}
    I['time'] = df['time'] if 'time' in df.columns else None
    I['atr'] = _atr(h, l, c, 14)
    I['atr10'] = _atr(h, l, c, 10)
    I['adx'], I['pdi'], I['mdi'] = _adx(h, l, c, 14)
    I['rsi'] = _rsi(c, 14)
    I['macd'], I['macds'], I['hist'] = _macd(c)
    I['stk'], I['std'] = _stoch(h, l, c)
    I['bbu'], I['bbm'], I['bbl'] = _bbands(c, 20, 2.0)
    I['sma20'] = _sma(c, 20)
    atr20 = _atr(h, l, c, 20)
    I['kcu'] = _ema(c, 20) + 1.5 * atr20
    I['kcl'] = _ema(c, 20) - 1.5 * atr20
    for p in (9, 21, 50, 200):
        I[f'ema{p}'] = _ema(c, p)
    I['cmf'] = _cmf(h, l, c, v, 20)
    I['obv'] = _obv(c, v)
    I['obv_ma'] = _sma(I['obv'], 10)
    return I


# ============================================================
# РЕЖИМ РЫНКА, СТРУКТУРА, УРОВНИ
# ============================================================
def detect_regime(I):
    c = I['c']
    adx = _num(I['adx'][-1])
    er = _efficiency_ratio(c, 20)
    hurst = _hurst(c)
    atr_rank = _rank(I['atr'], 100)
    with np.errstate(divide='ignore', invalid='ignore'):
        bbw = (I['bbu'] - I['bbl']) / I['bbm']
    bbw_rank = _rank(bbw, 120)
    slope = _num(I['ema21'][-1] - I['ema21'][-6]) / max(_num(I['atr'][-1]), 1e-12)

    trend_score = (adx > 23) + (er > 0.30) + (hurst > 0.55)
    if atr_rank > 0.93:
        name = 'VOLATILE'
    elif bbw_rank < 0.12:
        name = 'SQUEEZE'
    elif trend_score >= 2:
        name = 'TREND'
    else:
        name = 'RANGE'
    d = 0
    if name == 'TREND':
        if I['ema21'][-1] > I['ema50'][-1] and slope > 0:
            d = 1
        elif I['ema21'][-1] < I['ema50'][-1] and slope < 0:
            d = -1
    labels = {'TREND': 'Тренд ' + ('↑' if d > 0 else '↓' if d < 0 else ''), 'RANGE': 'Флэт',
              'SQUEEZE': 'Сжатие', 'VOLATILE': 'Высокая волатильность'}
    return {'name': name, 'dir': d, 'label': labels[name].strip(), 'adx': adx, 'er': er,
            'hurst': hurst, 'atr_rank': atr_rank, 'bbw_rank': bbw_rank}


def market_structure(I, k=3):
    h, l, c = I['h'], I['l'], I['c']
    n = len(c)
    ph, pl = _pivots(h[-260:], l[-260:], k)
    off = n - len(h[-260:])
    ph = [(i + off, p) for i, p in ph]
    pl = [(i + off, p) for i, p in pl]
    trend = 0
    if len(ph) >= 2 and len(pl) >= 2:
        hh, lh = ph[-1][1] > ph[-2][1], ph[-1][1] < ph[-2][1]
        hl, ll = pl[-1][1] > pl[-2][1], pl[-1][1] < pl[-2][1]
        if hh and hl:
            trend = 1
        elif lh and ll:
            trend = -1
    event, kind, level = 0, '', None
    if ph:
        lvl = ph[-1][1]
        if c[-1] > lvl and np.min(c[-4:-1]) <= lvl:
            event, level = 1, lvl
            kind = 'CHoCH' if trend == -1 else 'BOS'
    if pl and event == 0:
        lvl = pl[-1][1]
        if c[-1] < lvl and np.max(c[-4:-1]) >= lvl:
            event, level = -1, lvl
            kind = 'CHoCH' if trend == 1 else 'BOS'
    return {'trend': trend, 'event': event, 'kind': kind, 'level': level, 'ph': ph, 'pl': pl}


def sr_levels(I):
    """Кластеры свинг-уровней (порог кластеризации адаптивный — в ATR)."""
    h, l, c = I['h'], I['l'], I['c']
    atr = _num(I['atr'][-1], 1e-6)
    ph, pl = _pivots(h[-300:], l[-300:], 5)
    pts = [(p, 'R') for _, p in ph] + [(p, 'S') for _, p in pl]
    pts.sort()
    clusters = []
    for p, kind in pts:
        if clusters and p - clusters[-1]['hi'] <= 0.6 * atr:
            cl = clusters[-1]
            cl['prices'].append(p)
            cl['kinds'].append(kind)
            cl['hi'] = p
        else:
            clusters.append({'prices': [p], 'kinds': [kind], 'hi': p})
    levels = []
    for cl in clusters:
        levels.append({'price': float(np.mean(cl['prices'])), 'touches': len(cl['prices']),
                       'support_bias': cl['kinds'].count('S') / len(cl['kinds'])})
    price = c[-1]
    below = [x for x in levels if x['price'] < price]
    above = [x for x in levels if x['price'] > price]
    return {'all': levels,
            'support': max(below, key=lambda x: x['price']) if below else None,
            'resistance': min(above, key=lambda x: x['price']) if above else None}


# ============================================================
# МОДУЛИ АНАЛИЗА   (каждый → None или {'d': ±1, 's': 0..1, 'r': 'причина'})
# ============================================================
def _sig(d, s, r):
    return {'d': int(d), 's': float(max(0.05, min(s, 0.97))), 'r': r}


def m_trend(I, X):
    c = I['c']
    e9, e21, e50, e200 = I['ema9'][-1], I['ema21'][-1], I['ema50'][-1], I['ema200'][-1]
    adx, pdi, mdi = I['adx'][-1], I['pdi'][-1], I['mdi'][-1]
    slope = (I['ema21'][-1] - I['ema21'][-6]) / max(I['atr'][-1], 1e-12)
    up = e9 > e21 > e50
    dn = e9 < e21 < e50
    if not (up or dn):
        return None
    d = 1 if up else -1
    s = 0.45
    s += 0.2 if adx > 22 else 0.0
    s += 0.1 if ((d > 0 and pdi > mdi) or (d < 0 and mdi > pdi)) else -0.05
    s += 0.1 if ((d > 0 and e50 > e200) or (d < 0 and e50 < e200)) else 0.0
    s += 0.08 if slope * d > 0.15 else 0.0
    # откат внутри тренда — чуть слабее
    if (d > 0 and c[-1] < e21) or (d < 0 and c[-1] > e21):
        s -= 0.12
    txt = 'Восходящий тренд' if d > 0 else 'Нисходящий тренд'
    return _sig(d, s, f"{txt} (EMA9/21/50, ADX {adx:.0f})")


def m_ut_bot(I, X, key=1.0):
    c, atr = I['c'], I['atr10']
    n = len(c)
    nl = key * atr
    stop = np.zeros(n)
    stop[0] = c[0]
    for i in range(1, n):
        ps = stop[i - 1]
        if c[i] > ps and c[i - 1] > ps:
            stop[i] = max(ps, c[i] - nl[i])
        elif c[i] < ps and c[i - 1] < ps:
            stop[i] = min(ps, c[i] + nl[i])
        elif c[i] > ps:
            stop[i] = c[i] - nl[i]
        else:
            stop[i] = c[i] + nl[i]
    state = np.where(c > stop, 1, -1)
    flip_idx = None
    for back in (1, 2):
        if state[-back] != state[-back - 1]:
            flip_idx = back
            break
    d = int(state[-1])
    X['ut_state'] = d
    if flip_idx:
        return _sig(d, 0.82, 'UT Bot: свежий разворот ' + ('вверх' if d > 0 else 'вниз'))
    run = 1
    while run < 40 and state[-1 - run] == d:
        run += 1
    if run <= 15:
        return _sig(d, 0.42, 'UT Bot: ' + ('восходящий' if d > 0 else 'нисходящий') + ' импульс')
    return None


def m_ichimoku(I, X):
    h, l, c = I['h'], I['l'], I['c']
    if len(c) < 90:
        return None
    hh9 = pd.Series(h).rolling(9).max().values
    ll9 = pd.Series(l).rolling(9).min().values
    hh26 = pd.Series(h).rolling(26).max().values
    ll26 = pd.Series(l).rolling(26).min().values
    hh52 = pd.Series(h).rolling(52).max().values
    ll52 = pd.Series(l).rolling(52).min().values
    tenkan = (hh9 + ll9) / 2
    kijun = (hh26 + ll26) / 2
    span_a = (tenkan[-27] + kijun[-27]) / 2          # облако «сегодня» = расчёт 26 баров назад
    span_b = (hh52[-27] + ll52[-27]) / 2
    top, bot = max(span_a, span_b), min(span_a, span_b)
    chikou_ok_up = c[-1] > c[-27]
    p = c[-1]
    if p > top and tenkan[-1] > kijun[-1]:
        return _sig(1, 0.62 + (0.12 if chikou_ok_up else 0), 'Ишимоку: цена над облаком, Tenkan>Kijun')
    if p < bot and tenkan[-1] < kijun[-1]:
        return _sig(-1, 0.62 + (0.12 if not chikou_ok_up else 0), 'Ишимоку: цена под облаком, Tenkan<Kijun')
    return None


def m_structure(I, X):
    st = X['struct']
    if st['event'] != 0:
        if st['kind'] == 'CHoCH':
            return _sig(st['event'], 0.82, 'CHoCH: смена структуры ' + ('вверх' if st['event'] > 0 else 'вниз'))
        return _sig(st['event'], 0.72, 'BOS: пробой структуры ' + ('вверх' if st['event'] > 0 else 'вниз'))
    if st['trend'] != 0:
        return _sig(st['trend'], 0.42, 'Структура: ' + ('HH/HL' if st['trend'] > 0 else 'LH/LL'))
    return None


def m_momentum(I, X):
    rsi, hist, stk, std = I['rsi'], I['hist'], I['stk'], I['std']
    reg = X['regime']
    r, r1 = rsi[-1], rsi[-2]
    reasons, up, dn = [], 0, 0
    if reg['name'] == 'TREND' and reg['dir'] != 0:
        d = reg['dir']
        ok = 0
        if hist[-1] * d > 0:
            ok += 1
        if (hist[-1] - hist[-2]) * d > 0:
            ok += 1
        if d > 0 and 48 <= r <= 68 and r >= r1:
            ok += 1
        if d < 0 and 32 <= r <= 52 and r <= r1:
            ok += 1
        if (stk[-1] - std[-1]) * d > 0:
            ok += 1
        if ok >= 3:
            return _sig(d, 0.38 + 0.12 * ok, f"Моментум по тренду (RSI {r:.0f}, MACD)")
        return None
    # режим флэта/сжатия — разворотные условия
    if r < 32:
        up += 1; reasons.append(f"RSI перепродан ({r:.0f})")
    if r > 68:
        dn += 1; reasons.append(f"RSI перекуплен ({r:.0f})")
    if stk[-1] < 20 and stk[-1] > std[-1]:
        up += 1; reasons.append('Стохастик: разворот из перепроданности')
    if stk[-1] > 80 and stk[-1] < std[-1]:
        dn += 1; reasons.append('Стохастик: разворот из перекупленности')
    if hist[-1] < 0 and hist[-1] > hist[-2] > hist[-3]:
        up += 1; reasons.append('MACD: ослабление медведей')
    if hist[-1] > 0 and hist[-1] < hist[-2] < hist[-3]:
        dn += 1; reasons.append('MACD: ослабление быков')
    if r > r1 and up >= 2:
        return _sig(1, 0.40 + 0.12 * up, reasons[0] + ' + подтверждение')
    if r < r1 and dn >= 2:
        return _sig(-1, 0.40 + 0.12 * dn, reasons[0] + ' + подтверждение')
    return None


def m_squeeze(I, X):
    h, l, c = I['h'], I['l'], I['c']
    sq = (I['bbu'] < I['kcu']) & (I['bbl'] > I['kcl'])
    if len(sq) < 20:
        return None
    was = sq[-8:-1].sum() >= 5
    now = bool(sq[-1])
    mid = ((pd.Series(h).rolling(20).max() + pd.Series(l).rolling(20).min()) / 2).values
    val = c - (mid + I['sma20']) / 2
    mom, mom1 = val[-1], val[-2]
    X['squeeze_on'] = now
    if was and not now:
        d = 1 if mom > 0 else -1
        s = 0.72 + (0.1 if (mom - mom1) * d > 0 else -0.1)
        return _sig(d, s, 'Выход из сжатия волатильности ' + ('вверх' if d > 0 else 'вниз'))
    return None


def m_volume(I, X):
    v, c, o, h, l = I['v'], I['c'], I['o'], I['h'], I['l']
    vma = np.mean(v[-21:-1])
    if vma <= 0:
        return None
    ratio = v[-1] / vma
    atr = max(I['atr'][-1], 1e-12)
    body = c[-1] - o[-1]
    rng = max(h[-1] - l[-1], 1e-12)
    if ratio > 1.6 and abs(body) > 0.6 * atr:
        d = 1 if body > 0 else -1
        close_pos = (c[-1] - l[-1]) / rng if d > 0 else (h[-1] - c[-1]) / rng
        return _sig(d, 0.58 + 0.2 * close_pos, f"Всплеск объёма x{ratio:.1f} с сильной свечой")
    cmf = _num(I['cmf'][-1])
    if abs(cmf) > 0.12 and (I['obv'][-1] > I['obv_ma'][-1]) == (cmf > 0):
        d = 1 if cmf > 0 else -1
        return _sig(d, 0.40 + min(abs(cmf), 0.3), f"Деньги {'входят' if d > 0 else 'выходят'} (CMF {cmf:+.2f})")
    return None


def m_vwap(I, X):
    t = I.get('time')
    if t is None:
        return None
    try:
        day = t.dt.date.values
    except Exception:
        return None
    last_day = day[-1]
    idx = np.where(day == last_day)[0]
    if len(idx) < 25:
        return None
    sl = slice(idx[0], None)
    tp = (I['h'][sl] + I['l'][sl] + I['c'][sl]) / 3
    v = np.maximum(I['v'][sl], 1.0)
    vwap = np.cumsum(tp * v) / np.cumsum(v)
    sd = np.sqrt(np.cumsum(v * (tp - vwap) ** 2) / np.cumsum(v))
    p = I['c'][-1]
    w, s = vwap[-1], max(sd[-1], 1e-12)
    z = (p - w) / s
    reg = X['regime']
    X['vwap'] = w
    if reg['name'] in ('RANGE', 'SQUEEZE'):
        if z < -1.6 and I['c'][-1] > I['o'][-1]:
            return _sig(1, 0.56 + min(abs(z) - 1.6, 0.4) * 0.5, 'Возврат к VWAP снизу (откуп отклонения)')
        if z > 1.6 and I['c'][-1] < I['o'][-1]:
            return _sig(-1, 0.56 + min(z - 1.6, 0.4) * 0.5, 'Возврат к VWAP сверху (продажа отклонения)')
    elif reg['name'] == 'TREND':
        if reg['dir'] > 0 and p > w and vwap[-1] > vwap[-6]:
            return _sig(1, 0.42, 'Цена выше растущего VWAP')
        if reg['dir'] < 0 and p < w and vwap[-1] < vwap[-6]:
            return _sig(-1, 0.42, 'Цена ниже падающего VWAP')
    return None


def m_channel(I, X, window=80):
    c, o = I['c'], I['o']
    atr = max(I['atr'][-1], 1e-12)
    y = c[-window:]
    x = np.arange(window)
    slope, icpt = np.polyfit(x, y, 1)
    fit = icpt + slope * x
    sd = max(np.std(y - fit), 1e-12)
    z = (c[-1] - fit[-1]) / sd
    trending = abs(slope * window) / atr > 2.2
    X['channel_z'] = z
    if not trending or X['regime']['name'] == 'RANGE':
        if z <= -1.8 and c[-1] > o[-1]:
            return _sig(1, 0.58 + min(abs(z) - 1.8, 0.5) * 0.4, 'Нижняя граница регрессионного канала')
        if z >= 1.8 and c[-1] < o[-1]:
            return _sig(-1, 0.58 + min(z - 1.8, 0.5) * 0.4, 'Верхняя граница регрессионного канала')
        return None
    d = 1 if slope > 0 else -1
    if d > 0 and -1.5 < z < -0.5 and c[-1] > o[-1]:
        return _sig(1, 0.62, 'Откат к середине восходящего канала')
    if d < 0 and 0.5 < z < 1.5 and c[-1] < o[-1]:
        return _sig(-1, 0.62, 'Откат к середине нисходящего канала')
    return None


def m_sr(I, X):
    lv = X['levels']
    h, l, c, o = I['h'], I['l'], I['c'], I['o']
    atr = max(I['atr'][-1], 1e-12)
    rng = max(h[-1] - l[-1], 1e-12)
    best = None
    for L in lv['all']:
        p = L['price']
        t = min(L['touches'], 5)
        # отбой от поддержки
        if l[-1] <= p + 0.25 * atr and c[-1] > p and c[-1] > o[-1] and (min(o[-1], c[-1]) - l[-1]) / rng > 0.25:
            s = 0.50 + 0.07 * t
            cand = _sig(1, s, f"Отбой от поддержки ({t} касаний)")
        elif h[-1] >= p - 0.25 * atr and c[-1] < p and c[-1] < o[-1] and (h[-1] - max(o[-1], c[-1])) / rng > 0.25:
            s = 0.50 + 0.07 * t
            cand = _sig(-1, s, f"Отбой от сопротивления ({t} касаний)")
        else:
            continue
        if best is None or cand['s'] > best['s']:
            best = cand
    return best


def m_patterns(I, X):
    o, h, l, c = I['o'], I['h'], I['l'], I['c']
    atr = max(I['atr'][-1], 1e-12)
    b0, b1 = c[-1] - o[-1], c[-2] - o[-2]
    rng = max(h[-1] - l[-1], 1e-12)
    low_w = min(o[-1], c[-1]) - l[-1]
    up_w = h[-1] - max(o[-1], c[-1])
    found = None
    if b1 < 0 < b0 and c[-1] >= o[-2] and o[-1] <= c[-2] and abs(b0) > 0.5 * atr:
        found = (1, 0.58, 'Бычье поглощение')
    elif b1 > 0 > b0 and c[-1] <= o[-2] and o[-1] >= c[-2] and abs(b0) > 0.5 * atr:
        found = (-1, 0.58, 'Медвежье поглощение')
    elif low_w >= 2 * max(abs(b0), 0.1 * rng) and low_w / rng > 0.6 and up_w / rng < 0.2 and c[-1] < I['ema21'][-1]:
        found = (1, 0.55, 'Молот / бычий пин-бар')
    elif up_w >= 2 * max(abs(b0), 0.1 * rng) and up_w / rng > 0.6 and low_w / rng < 0.2 and c[-1] > I['ema21'][-1]:
        found = (-1, 0.55, 'Падающая звезда / медвежий пин-бар')
    else:
        b2 = c[-3] - o[-3]
        mid2 = (o[-3] + c[-3]) / 2
        if b2 < -0.8 * atr and abs(b1) < 0.3 * abs(b2) and b0 > 0 and c[-1] > mid2:
            found = (1, 0.68, 'Утренняя звезда')
        elif b2 > 0.8 * atr and abs(b1) < 0.3 * abs(b2) and b0 < 0 and c[-1] < mid2:
            found = (-1, 0.68, 'Вечерняя звезда')
    if not found:
        return None
    d, s, name = found
    # контекст: рядом с уровнем или у границы Боллинджера
    ctx = ''
    for L in X['levels']['all']:
        if abs(c[-1] - L['price']) < 0.5 * atr:
            s += 0.12
            ctx = ' у уровня'
            break
    if (d > 0 and l[-1] <= I['bbl'][-1]) or (d < 0 and h[-1] >= I['bbu'][-1]):
        s += 0.08
        ctx += ' на границе Боллинджера'
    return _sig(d, s, name + ctx)


def _div_check(price_pl, price_ph, osc, n, ind_name):
    out = None
    lows = [(i, p) for i, p in price_pl if n - 1 - i <= 60]
    highs = [(i, p) for i, p in price_ph if n - 1 - i <= 60]
    if len(lows) >= 2 and n - 1 - lows[-1][0] <= 12:
        (a, pa), (b, pb) = lows[-2], lows[-1]
        if b - a >= 5:
            if pb < pa and osc[b] > osc[a] + 2:
                out = (1, f"Бычья дивергенция {ind_name}", osc[a])
            elif pb > pa and osc[b] < osc[a] - 2:
                out = (1, f"Скрытая бычья дивергенция {ind_name}", 50)
    if out is None and len(highs) >= 2 and n - 1 - highs[-1][0] <= 12:
        (a, pa), (b, pb) = highs[-2], highs[-1]
        if b - a >= 5:
            if pb > pa and osc[b] < osc[a] - 2:
                out = (-1, f"Медвежья дивергенция {ind_name}", osc[a])
            elif pb < pa and osc[b] > osc[a] + 2:
                out = (-1, f"Скрытая медвежья дивергенция {ind_name}", 50)
    return out


def m_divergence(I, X):
    n = len(I['c'])
    ph, pl = _pivots(I['h'], I['l'], 3)
    r = _div_check(pl, ph, I['rsi'], n, 'RSI')
    m = _div_check(pl, ph, I['macd'], n, 'MACD')
    res = []
    for item in (r, m):
        if item:
            res.append(item)
    if not res:
        return None
    if len(res) == 2 and res[0][0] == res[1][0]:
        return _sig(res[0][0], 0.88, 'Дивергенция RSI + MACD')
    d, txt, ref = res[0]
    s = 0.72 if 'Скрытая' not in txt else 0.55
    if 'RSI' in txt and ((d > 0 and ref < 35) or (d < 0 and ref > 65)):
        s += 0.08
    return _sig(d, s, txt)


def m_smc(I, X):
    """Fair Value Gap + Order Block (ретест неотработанных зон)."""
    o, h, l, c = I['o'], I['h'], I['l'], I['c']
    atr = I['atr']
    n = len(c)
    st = X['struct']
    cands = []
    # --- FVG ---
    found_b = found_s = False
    for i in range(n - 2, max(2, n - 60), -1):
        if not found_b and l[i] > h[i - 2] and (l[i] - h[i - 2]) >= 0.3 * atr[i]:
            lo, hi = h[i - 2], l[i]
            if np.min(l[i + 1:]) >= lo:                    # не закрыт полностью
                found_b = True
                if i < n - 1 and l[-1] <= hi and c[-1] >= lo and c[-1] > o[-1]:
                    s = 0.62 + (0.1 if st['trend'] >= 0 else -0.1)
                    cands.append((1, s, f"Ретест бычьего FVG ({lo:.5f}–{hi:.5f})"))
        if not found_s and h[i] < l[i - 2] and (l[i - 2] - h[i]) >= 0.3 * atr[i]:
            lo, hi = h[i], l[i - 2]
            if np.max(h[i + 1:]) <= hi:
                found_s = True
                if i < n - 1 and h[-1] >= lo and c[-1] <= hi and c[-1] < o[-1]:
                    s = 0.62 + (0.1 if st['trend'] <= 0 else -0.1)
                    cands.append((-1, s, f"Ретест медвежьего FVG ({lo:.5f}–{hi:.5f})"))
        if found_b and found_s:
            break
    # --- Order Block ---
    body = np.abs(c - o)
    fb = fs = False
    for i in range(n - 3, max(5, n - 70), -1):
        if body[i] <= 1.4 * atr[i]:
            continue
        if not fb and c[i] > o[i]:
            for j in range(i - 1, i - 5, -1):
                if c[j] < o[j]:
                    zl, zh = l[j], h[j]
                    fb = True
                    if np.min(c[i + 1:n - 1]) >= zl if i + 1 < n - 1 else True:
                        if l[-1] <= zh and c[-1] > zl and c[-1] > o[-1]:
                            cands.append((1, 0.70 + (0.08 if st['trend'] >= 0 else -0.08),
                                          f"Ретест бычьего Order Block ({zl:.5f})"))
                    break
        if not fs and c[i] < o[i]:
            for j in range(i - 1, i - 5, -1):
                if c[j] > o[j]:
                    zl, zh = l[j], h[j]
                    fs = True
                    if np.max(c[i + 1:n - 1]) <= zh if i + 1 < n - 1 else True:
                        if h[-1] >= zl and c[-1] < zh and c[-1] < o[-1]:
                            cands.append((-1, 0.70 + (0.08 if st['trend'] <= 0 else -0.08),
                                          f"Ретест медвежьего Order Block ({zh:.5f})"))
                    break
        if fb and fs:
            break
    if not cands:
        return None
    cands.sort(key=lambda x: -x[1])
    d, s, r = cands[0]
    if len([x for x in cands if x[0] == d]) >= 2:
        s += 0.1
        r += ' + совпадение FVG/OB'
    return _sig(d, s, r)


def m_sweep(I, X):
    """Снятие ликвидности: прокол свинга и возврат под/над уровень."""
    h, l, c, o = I['h'], I['l'], I['c'], I['o']
    atr = max(I['atr'][-1], 1e-12)
    n = len(c)
    ph, pl = _pivots(h, l, 4)
    rng = max(h[-1] - l[-1], 1e-12)
    ph = [(i, p) for i, p in ph if n - 1 - i >= 5 and n - 1 - i <= 80]
    pl = [(i, p) for i, p in pl if n - 1 - i >= 5 and n - 1 - i <= 80]
    if ph:
        P = ph[-1][1]
        eq = sum(1 for _, p in ph if abs(p - P) < 0.2 * atr)
        if h[-1] > P and c[-1] < P and (h[-1] - max(o[-1], c[-1])) / rng > 0.4:
            return _sig(-1, 0.68 + (0.1 if eq >= 2 else 0), 'Снятие ликвидности над максимумом' + (' (equal highs)' if eq >= 2 else ''))
    if pl:
        P = pl[-1][1]
        eq = sum(1 for _, p in pl if abs(p - P) < 0.2 * atr)
        if l[-1] < P and c[-1] > P and (min(o[-1], c[-1]) - l[-1]) / rng > 0.4:
            return _sig(1, 0.68 + (0.1 if eq >= 2 else 0), 'Снятие ликвидности под минимумом' + (' (equal lows)' if eq >= 2 else ''))
    return None


# ---------- ПРЕМИУМ-МОДУЛИ (v5.1) ----------
def m_kalman(I, X):
    """Фильтр Калмана (цена + скорость): адаптивный тренд без запаздывания скользящих средних."""
    c, atr = I['c'], I['atr']
    n = len(c)
    if n < 120:
        return None
    x0, x1 = float(c[0]), 0.0
    p00, p01, p11 = 1.0, 0.0, 1.0
    vel = np.zeros(n)
    for i in range(n):
        a = max(float(atr[i]), 1e-12)
        q0, q1, r = (0.05 * a) ** 2, (0.012 * a) ** 2, (0.6 * a) ** 2
        x0, p00, p01, p11 = x0 + x1, p00 + 2 * p01 + p11 + q0, p01 + p11, p11 + q1
        s_ = p00 + r
        k0, k1 = p00 / s_, p01 / s_
        y = c[i] - x0
        x0 += k0 * y
        x1 += k1 * y
        p11 = p11 - k1 * p01
        p00, p01 = (1 - k0) * p00, (1 - k0) * p01
        vel[i] = x1
    a = max(float(atr[-1]), 1e-12)
    v = vel[-1] / a
    if abs(v) < 0.15:
        return None
    d = 1 if v > 0 else -1
    s = 0.40 + 0.30 * min((abs(v) - 0.15) / 0.20, 1.0)
    if (vel[-1] - vel[-4]) * d > 0:
        s += 0.08                                             # скорость растёт
    if vel[-1] * vel[-4] < 0 or vel[-1] * vel[-3] < 0:
        s += 0.10                                             # свежая смена направления
    return _sig(d, s, f"Калман: {'рост' if d > 0 else 'падение'} (скорость {v:+.2f} ATR/бар)")


def m_ribbon(I, X):
    """Лента EMA (Guppy): полное выстраивание быстрых и медленных средних + расширение ленты."""
    c, atr = I['c'], max(float(I['atr'][-1]), 1e-12)
    if len(c) < 120:
        return None
    periods = (3, 5, 8, 10, 12, 15, 30, 35, 40, 45, 50, 60)
    E = np.array([_ema(c, p) for p in periods])
    last, prev = E[:, -1], E[:, -6]
    pairs = [(i, j) for i in range(len(periods)) for j in range(i + 1, len(periods))]
    bull = sum(1 for i, j in pairs if last[i] > last[j]) / len(pairs)
    d = 1 if bull >= 0.96 else -1 if bull <= 0.04 else 0
    if d == 0 or I['adx'][-1] < 20:
        return None                                           # без направленной силы лента — просто шум
    width, width0 = (last.max() - last.min()) / atr, (prev.max() - prev.min()) / atr
    s = 0.45
    if width > width0 * 1.05:
        s += 0.15                                             # лента расширяется — тренд набирает силу
    if (d > 0 and c[-1] > last.max()) or (d < 0 and c[-1] < last.min()):
        s += 0.10                                             # цена вне ленты — импульс
    if I['adx'][-1] > 28:
        s += 0.08
    if width < width0 * 0.9:
        s -= 0.10                                             # лента сжимается — тренд выдыхается
    txt = 'вверх' if d > 0 else 'вниз'
    return _sig(d, s, f"Лента EMA: полное выстраивание {txt}" + (', лента расширяется' if width > width0 * 1.05 else ''))


def m_breakout(I, X):
    """Пробой канала Дончиана (20) с подтверждением объёмом и импульсом свечи."""
    h, l, c, o, v = I['h'], I['l'], I['c'], I['o'], I['v']
    n = len(c)
    if n < 60:
        return None
    atr = max(float(I['atr'][-1]), 1e-12)
    hh, ll = float(np.max(h[-21:-1])), float(np.min(l[-21:-1]))
    rng = max(h[-1] - l[-1], 1e-12)
    avg_v = float(np.mean(v[-21:-1])) if np.mean(v[-21:-1]) > 0 else 0.0
    vol_ok = avg_v > 0 and v[-1] >= 1.25 * avg_v
    body_ok = abs(c[-1] - o[-1]) >= 0.6 * atr
    if c[-1] > hh and np.max(c[-3:-1]) <= hh * (1 + 1e-9) and (c[-1] - l[-1]) / rng >= 0.65:
        d = 1
    elif c[-1] < ll and np.min(c[-3:-1]) >= ll * (1 - 1e-9) and (h[-1] - c[-1]) / rng >= 0.65:
        d = -1
    else:
        return None
    s = 0.48 + (0.12 if vol_ok else 0) + (0.10 if body_ok else 0) + (0.08 if I['adx'][-1] > 20 else 0)
    if X['regime']['name'] == 'SQUEEZE':
        s += 0.08                                             # пробой после сжатия надёжнее
    if not vol_ok and not body_ok:
        return None
    extra = ' + объём' if vol_ok else ''
    return _sig(d, s, f"Пробой {'максимума' if d > 0 else 'минимума'} 20 баров{extra}")


def m_delta(I, X):
    """Дельта объёма (приближение потока ордеров по тиковому объёму): подтверждение и скрытое накопление."""
    h, l, c, v = I['h'], I['l'], I['c'], I['v']
    n = len(c)
    if n < 60 or float(np.sum(v[-60:])) <= 0:
        return None
    atr = max(float(I['atr'][-1]), 1e-12)
    rng = np.maximum(h - l, 1e-12)
    pos = ((c - l) - (h - c)) / rng
    cvd = np.cumsum(pos * v)
    scale = float(np.mean(v[-30:])) * 10.0
    if scale <= 0:
        return None
    dn = (cvd[-1] - cvd[-11]) / scale                         # поток за 10 баров в «средних объёмах»
    dp = (c[-1] - c[-11]) / atr
    if dp < -0.5 and dn > 0.33:
        return _sig(1, 0.60 + min(dn / 4, 0.12), 'Дельта: цена падает, а поток покупок растёт (поглощение)')
    if dp > 0.5 and dn < -0.33:
        return _sig(-1, 0.60 + min(-dn / 4, 0.12), 'Дельта: цена растёт, а поток продаж усиливается (поглощение)')
    if dp > 0.6 and dn > 0.45:
        return _sig(1, 0.46 + min(dn / 8, 0.12), 'Дельта подтверждает рост')
    if dp < -0.6 and dn < -0.45:
        return _sig(-1, 0.46 + min(-dn / 8, 0.12), 'Дельта подтверждает падение')
    return None


def m_fisher(I, X):
    """Преобразование Фишера: ранний разворот из зон перекупленности / перепроданности."""
    h, l = I['h'], I['l']
    n = len(h)
    if n < 60:
        return None
    mid = (h + l) / 2.0
    hh = pd.Series(mid).rolling(10).max().values
    ll = pd.Series(mid).rolling(10).min().values
    fish = np.zeros(n)
    val = 0.0
    for i in range(10, n):
        den = hh[i] - ll[i]
        raw = ((mid[i] - ll[i]) / den - 0.5) if den > 0 else 0.0
        val = max(-0.999, min(0.999, 0.66 * raw + 0.67 * val))
        fish[i] = 0.5 * math.log((1 + val) / (1 - val)) + 0.5 * fish[i - 1]
    f1, f0 = fish[-1], fish[-2]
    s1, s0 = fish[-2], fish[-3]
    if f1 > s1 and f0 <= s0 and min(fish[-4:-1]) < -1.0:
        return _sig(1, 0.54 + (0.10 if min(fish[-6:-1]) < -1.8 else 0.0), 'Фишер: разворот вверх из перепроданности')
    if f1 < s1 and f0 >= s0 and max(fish[-4:-1]) > 1.0:
        return _sig(-1, 0.54 + (0.10 if max(fish[-6:-1]) > 1.8 else 0.0), 'Фишер: разворот вниз из перекупленности')
    return None


def m_vprofile(I, X):
    """Профиль объёма: POC и зона стоимости (70%). Возврат в зону стоимости и отбой от её границ."""
    h, l, c, o, v = I['h'], I['l'], I['c'], I['o'], I['v']
    n = len(c)
    w = min(n - 2, 240)
    if w < 100:
        return None
    hw, lw, cw = h[-w - 1:-1], l[-w - 1:-1], c[-w - 1:-1]
    vw = v[-w - 1:-1]
    if float(np.sum(vw)) <= 0:
        vw = np.ones_like(vw)
    top, bot = float(hw.max()), float(lw.min())
    if top - bot < 1e-12:
        return None
    bins = 40
    edges = np.linspace(bot, top, bins + 1)
    tp = (hw + lw + cw) / 3.0
    idx = np.clip(np.digitize(tp, edges) - 1, 0, bins - 1)
    prof = np.bincount(idx, weights=vw, minlength=bins)
    poc_i = int(np.argmax(prof))
    lo_i = hi_i = poc_i
    acc, tot = prof[poc_i], float(prof.sum())
    while acc < 0.7 * tot and (lo_i > 0 or hi_i < bins - 1):
        up = prof[hi_i + 1] if hi_i < bins - 1 else -1
        dn = prof[lo_i - 1] if lo_i > 0 else -1
        if up >= dn:
            hi_i += 1
            acc += prof[hi_i]
        else:
            lo_i -= 1
            acc += prof[lo_i]
    poc = (edges[poc_i] + edges[poc_i + 1]) / 2
    vah, val = float(edges[hi_i + 1]), float(edges[lo_i])
    atr = max(float(I['atr'][-1]), 1e-12)
    X['vp'] = {'poc': poc, 'vah': vah, 'val': val}
    if vah - val < 0.8 * atr:
        return None
    # возврат в зону стоимости после выхода за её границу — движение к POC
    was_above = np.max(c[-4:-1]) > vah
    was_below = np.min(c[-4:-1]) < val
    if was_above and val < c[-1] < vah and c[-1] < c[-2]:
        return _sig(-1, 0.58, f'Профиль объёма: возврат в зону стоимости, цель POC {poc:.5f}')
    if was_below and val < c[-1] < vah and c[-1] > c[-2]:
        return _sig(1, 0.58, f'Профиль объёма: возврат в зону стоимости, цель POC {poc:.5f}')
    # отбой от границ зоны стоимости
    if l[-1] <= val + 0.1 * atr and c[-1] > val and c[-1] > o[-1] and c[-1] < poc:
        return _sig(1, 0.50, 'Профиль объёма: отбой от нижней границы зоны стоимости')
    if h[-1] >= vah - 0.1 * atr and c[-1] < vah and c[-1] < o[-1] and c[-1] > poc:
        return _sig(-1, 0.50, 'Профиль объёма: отбой от верхней границы зоны стоимости')
    return None


def m_fib(I, X):
    """Фибо OTE (ICT): откат в зону 61.8–78.6% последнего импульса + премиум/дисконт относительно 50%."""
    o, h, l, c = I['o'], I['h'], I['l'], I['c']
    atr = max(float(I['atr'][-1]), 1e-12)
    st = X['struct']
    ph, pl = st['ph'], st['pl']
    if not ph or not pl:
        return None
    ih, il = ph[-1][0], pl[-1][0]
    price = c[-1]
    if ih > il:                                              # последний импульс — вверх: L → H
        prior = [p for p in pl if p[0] < ih]
        if not prior:
            return None
        L, H = prior[-1][1], ph[-1][1]
        R = H - L
        if R < 2.0 * atr or price < L:
            return None
        z_hi, z_lo = H - 0.5 * R, H - 0.786 * R
        if z_lo <= price <= z_hi and np.min(l[-3:]) <= H - 0.618 * R and c[-1] > o[-1]:
            ote = price <= H - 0.618 * R + 0.05 * R
            s = 0.52 + (0.16 if ote else 0.04) + (0.08 if st['trend'] >= 0 else -0.08) + (0.05 if R >= 3 * atr else 0)
            return _sig(1, s, 'Фибо OTE: откат в зону 61.8–78.6% (дисконт) после импульса вверх')
    else:                                                    # последний импульс — вниз: H → L
        prior = [p for p in ph if p[0] < il]
        if not prior:
            return None
        H, L = prior[-1][1], pl[-1][1]
        R = H - L
        if R < 2.0 * atr or price > H:
            return None
        z_lo, z_hi = L + 0.5 * R, L + 0.786 * R
        if z_lo <= price <= z_hi and np.max(h[-3:]) >= L + 0.618 * R and c[-1] < o[-1]:
            ote = price >= L + 0.618 * R - 0.05 * R
            s = 0.52 + (0.16 if ote else 0.04) + (0.08 if st['trend'] <= 0 else -0.08) + (0.05 if R >= 3 * atr else 0)
            return _sig(-1, s, 'Фибо OTE: откат в зону 61.8–78.6% (премиум) после импульса вниз')
    return None


MODULE_FUNCS = {
    'trend': m_trend, 'ut_bot': m_ut_bot, 'ichimoku': m_ichimoku, 'structure': m_structure,
    'momentum': m_momentum, 'squeeze': m_squeeze, 'volume': m_volume, 'vwap': m_vwap,
    'channel': m_channel, 'sr': m_sr, 'patterns': m_patterns, 'divergence': m_divergence,
    'smc': m_smc, 'sweep': m_sweep,
    'kalman': m_kalman, 'ribbon': m_ribbon, 'breakout': m_breakout, 'delta': m_delta,
    'fisher': m_fisher, 'vprofile': m_vprofile, 'fib': m_fib,
}


# ============================================================
# СТАРШИЙ ТАЙМФРЕЙМ, СЕССИИ
# ============================================================
def htf_trend(df):
    if df is None or len(df) < 120:
        return None
    df = df.iloc[:-1]
    c = df['close'].values.astype(np.float64)
    h = df['high'].values.astype(np.float64)
    l = df['low'].values.astype(np.float64)
    e21, e50 = _ema(c, 21), _ema(c, 50)
    adx = _num(_adx(h, l, c)[0][-1])
    slope = e21[-1] - e21[-6]
    if c[-1] > e50[-1] and e21[-1] > e50[-1] and slope > 0:
        d = 1
    elif c[-1] < e50[-1] and e21[-1] < e50[-1] and slope < 0:
        d = -1
    else:
        d = 0
    return {'dir': d, 'adx': adx}


# ---------- торговые сессии (по данным BabyPips: Forex Market Hours) ----------
# Каждая сессия = местный рабочий день финансового центра. Время считается по
# реальным часовым поясам (с переходом на летнее время), поэтому границы сами
# сдвигаются в нужные даты и не зависят от часового пояса вашего компьютера.
#   Сидней 07:00–16:00 • Токио 09:00–18:00 • Лондон 08:00–17:00 • Нью-Йорк 08:00–17:00
# Рынок для розницы: с воскресенья 17:00 до пятницы 17:00 по Нью-Йорку.
try:
    from zoneinfo import ZoneInfo
    _ZI = {z: ZoneInfo(z) for z in ('Australia/Sydney', 'Asia/Tokyo', 'Europe/London', 'America/New_York')}
except Exception:                      # нет базы tz (Windows без пакета tzdata) — считаем правила вручную
    _ZI = None

SESSIONS = [  # ключ, название, зона, начало, конец (местное время)
    ('SYD', 'Сидней', 'Australia/Sydney', 7, 16),
    ('TOK', 'Токио', 'Asia/Tokyo', 9, 18),
    ('LON', 'Лондон', 'Europe/London', 8, 17),
    ('NY', 'Нью-Йорк', 'America/New_York', 8, 17),
]
_HOME_SESSION = {'JPY': 'TOK', 'AUD': 'SYD', 'NZD': 'SYD', 'EUR': 'LON', 'GBP': 'LON', 'CHF': 'LON',
                 'USD': 'NY', 'CAD': 'NY'}
# базовая «ликвидность» по комбинации открытых сессий (пересечения — самое активное время)
_QUALITY = {
    frozenset(['LON', 'NY']): 1.00, frozenset(['LON', 'TOK']): 0.92, frozenset(['LON']): 0.90,
    frozenset(['NY']): 0.82, frozenset(['NY', 'SYD']): 0.70, frozenset(['TOK', 'SYD']): 0.80,
    frozenset(['TOK']): 0.75, frozenset(['SYD']): 0.55, frozenset(): 0.50,
}


def _nth_sunday(year, month, n):
    """n-е воскресенье месяца (n=-1 — последнее)"""
    if n > 0:
        d = datetime(year, month, 1)
        d += timedelta(days=(6 - d.weekday()) % 7 + 7 * (n - 1))
        return d
    d = datetime(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def _manual_offset_hours(zone, u):
    """Смещение зоны от UTC в часах по правилам летнего времени (запасной вариант без tz-базы)"""
    u = u.replace(tzinfo=None)
    y = u.year
    if zone == 'Asia/Tokyo':
        return 9
    if zone == 'Europe/London':      # последнее вс. марта 01:00 UTC → последнее вс. октября 01:00 UTC
        a = _nth_sunday(y, 3, -1).replace(hour=1)
        b = _nth_sunday(y, 10, -1).replace(hour=1)
        return 1 if a <= u < b else 0
    if zone == 'America/New_York':   # 2-е вс. марта 02:00 EST → 1-е вс. ноября 02:00 EDT
        a = _nth_sunday(y, 3, 2).replace(hour=7)
        b = _nth_sunday(y, 11, 1).replace(hour=6)
        return -4 if a <= u < b else -5
    # Australia/Sydney: 1-е вс. октября 02:00 AEST → 1-е вс. апреля 03:00 AEDT
    a = _nth_sunday(y, 10, 1).replace(hour=2) - timedelta(hours=10)
    b = _nth_sunday(y, 4, 1).replace(hour=3) - timedelta(hours=11)
    return 11 if (u >= a or u < b) else 10


def _local(zone, u):
    if _ZI is not None:
        return u.astimezone(_ZI[zone])
    return u.replace(tzinfo=None) + timedelta(hours=_manual_offset_hours(zone, u))


def market_open(utc=None):
    """Розничный форекс: вс 17:00 ET — пт 17:00 ET (ET учитывает переход на летнее время)"""
    utc = _as_utc(utc)
    ny = _local('America/New_York', utc)
    wd, h = ny.weekday(), ny.hour + ny.minute / 60.0
    if wd == 5:
        return False
    if wd == 4 and h >= 17:
        return False
    if wd == 6 and h < 17:
        return False
    return True


def _as_utc(utc):
    if utc is None:
        return datetime.now(timezone.utc)
    return utc.replace(tzinfo=timezone.utc) if utc.tzinfo is None else utc.astimezone(timezone.utc)


def open_sessions(utc=None):
    """Список ключей открытых сейчас сессий (пусто, если рынок закрыт)"""
    utc = _as_utc(utc)
    if not market_open(utc):
        return []
    out = []
    for key, _, zone, a, b in SESSIONS:
        t = _local(zone, utc)
        if t.weekday() < 5 and a <= t.hour + t.minute / 60.0 < b:
            out.append(key)
    return out


def session_info(symbol, utc=None):
    utc = _as_utc(utc)
    if not market_open(utc):
        return {'name': 'Рынок закрыт', 'emoji': '', 'quality': 0.5, 'open': False, 'sessions': []}
    keys = open_sessions(utc)
    q = _QUALITY.get(frozenset(keys), 0.60)
    names = {k: n for k, n, *_ in SESSIONS}
    sym = symbol.upper()[:6]
    for cur, home in _HOME_SESSION.items():
        if cur in sym and home in keys:
            q = min(1.0, q + 0.04)
            break
    order = ['SYD', 'TOK', 'LON', 'NY']
    name = ' + '.join(names[k] for k in order if k in keys) or 'Низкая активность'
    return {'name': name, 'emoji': '', 'quality': q, 'open': True, 'sessions': keys}


# ============================================================
# ML — настоящее обучение, проверка на отложенной выборке
# ============================================================
def ml_features(df):
    """Векторные признаки для всех баров (без заглядывания в будущее)."""
    I = compute_indicators(df)
    o, h, l, c, v = I['o'], I['h'], I['l'], I['c'], I['v']
    atr = np.maximum(I['atr'], 1e-12)
    with np.errstate(divide='ignore', invalid='ignore'):
        f = {}
        lc = np.log(c)
        for k in (1, 3, 5, 10, 20):
            f[f'ret{k}'] = (lc - np.roll(lc, k)) / (atr / c)
        f['rsi'] = I['rsi'] / 100
        f['rsi_d'] = (I['rsi'] - np.roll(I['rsi'], 3)) / 100
        f['macd_h'] = I['hist'] / atr
        f['macd_hd'] = (I['hist'] - np.roll(I['hist'], 2)) / atr
        f['adx'] = I['adx'] / 100
        f['di'] = (I['pdi'] - I['mdi']) / 100
        f['atr_pct'] = atr / c * 100
        f['atr_rank'] = pd.Series(atr).rolling(100).apply(lambda a: (a <= a[-1]).mean(), raw=True).values
        f['bb_pos'] = (c - I['bbl']) / (I['bbu'] - I['bbl'])
        f['bb_w'] = (I['bbu'] - I['bbl']) / I['bbm'] * 100
        f['e21'] = (c - I['ema21']) / atr
        f['e50'] = (c - I['ema50']) / atr
        f['e200'] = (c - I['ema200']) / atr
        f['e21_sl'] = (I['ema21'] - np.roll(I['ema21'], 5)) / atr
        f['stk'] = I['stk'] / 100
        f['cmf'] = I['cmf']
        vma = pd.Series(v).rolling(20).mean().values
        f['vol'] = v / np.where(vma > 0, vma, np.nan)
        f['body'] = (c - o) / atr
        f['uw'] = (h - np.maximum(o, c)) / atr
        f['lw'] = (np.minimum(o, c) - l) / atr
        f['hi20'] = (pd.Series(h).rolling(20).max().values - c) / atr
        f['lo20'] = (c - pd.Series(l).rolling(20).min().values) / atr
        er = np.full(len(c), np.nan)
        net = np.abs(c - np.roll(c, 20))
        path = pd.Series(np.abs(np.diff(c, prepend=c[0]))).rolling(20).sum().values
        er = net / np.where(path > 0, path, np.nan)
        f['er'] = er
        if I['time'] is not None:
            hr = I['time'].dt.hour.values + I['time'].dt.minute.values / 60.0
            f['hs'] = np.sin(2 * np.pi * hr / 24)
            f['hc'] = np.cos(2 * np.pi * hr / 24)
    X = pd.DataFrame(f)
    X = X.replace([np.inf, -np.inf], np.nan)
    return X, I


def ml_labels(I, horizon, k):
    """Triple-barrier: +1 если сначала цель вверх, -1 если вниз, 0 — таймаут/неоднозначно."""
    h, l, c, atr = I['h'], I['l'], I['c'], I['atr']
    n = len(c)
    y = np.zeros(n, dtype=np.int8)
    for i in range(n - horizon):
        up_t, dn_t = c[i] + k * atr[i], c[i] - k * atr[i]
        for j in range(i + 1, i + horizon + 1):
            hu, hd = h[j] >= up_t, l[j] <= dn_t
            if hu and hd:
                break
            if hu:
                y[i] = 1
                break
            if hd:
                y[i] = -1
                break
    return y


class MLManager:
    """Обучает модель в фоне для каждой пары/ТФ. Использует модель только если
    она показала преимущество на отложенной (не участвовавшей в обучении) выборке."""

    def __init__(self):
        self.models = {}            # key -> dict(model, valid, precision, trained, n_val)
        self.training = set()
        self.lock = threading.Lock()
        self.pool = queue.Queue()
        self._worker = threading.Thread(target=self._loop, daemon=True)
        self._worker.start()

    @staticmethod
    def _path(key):
        return os.path.join('models', f"ml_{key[0]}_{key[1]}.joblib")

    def state(self, key):
        m = self.models.get(key)
        if m is None:
            if joblib is not None and os.path.exists(self._path(key)):
                try:
                    m = joblib.load(self._path(key))
                    self.models[key] = m
                except Exception:
                    m = None
        return m

    def needs_training(self, key):
        if HistGradientBoostingClassifier is None:
            return False
        m = self.state(key)
        with self.lock:
            if key in self.training:
                return False
        if m is None:
            return True
        return (time.time() - m.get('trained', 0)) > CONFIG['ml_retrain_minutes'] * 60

    def submit(self, key, df):
        with self.lock:
            if key in self.training:
                return
            self.training.add(key)
        self.pool.put((key, df))

    def _loop(self):
        while True:
            key, df = self.pool.get()
            try:
                self._train(key, df)
            except Exception as e:
                logger.warning(f"ML обучение {key}: {e}")
            finally:
                with self.lock:
                    self.training.discard(key)

    def _make(self):
        try:
            return HistGradientBoostingClassifier(max_depth=4, learning_rate=0.06, max_iter=160,
                                                  l2_regularization=1.0, class_weight='balanced',
                                                  random_state=7)
        except TypeError:
            return HistGradientBoostingClassifier(max_depth=4, learning_rate=0.06, max_iter=160,
                                                  l2_regularization=1.0, random_state=7)

    def _train(self, key, df):
        df = df.iloc[:-1].reset_index(drop=True)
        if len(df) < 800:
            return
        H = CONFIG['ml_horizon']
        X, I = ml_features(df)
        y = ml_labels(I, H, CONFIG['ml_barrier_atr'])
        valid_rows = X.iloc[210:len(df) - H].index.values          # прогрев индикаторов + без «хвоста»
        Xv, yv = X.loc[valid_rows], y[valid_rows]
        n = len(Xv)
        cut = int(n * 0.72)
        Xtr, ytr = Xv.iloc[:cut - H], yv[:cut - H]                   # эмбарго H баров
        Xva, yva = Xv.iloc[cut:], yv[cut:]
        if len(set(ytr)) < 3 or len(Xva) < 100:
            return
        model = self._make()
        model.fit(Xtr, ytr)
        proba = model.predict_proba(Xva)
        cls = list(model.classes_)
        pu = proba[:, cls.index(1)]
        pd_ = proba[:, cls.index(-1)]
        pick = np.where(pu >= pd_, 1, -1)
        conf = np.maximum(pu, pd_)
        mask = conf >= 0.45
        n_sig = int(mask.sum())
        precision, base = 0.0, 1.0
        if n_sig >= 25:
            precision = float((yva[mask] == pick[mask]).mean())
            base = float(((yva == 1).mean() + (yva == -1).mean()) / 2)
        valid = n_sig >= 25 and precision >= 0.52 and precision >= base * 1.12
        if valid:                                                    # финальная модель — на всех данных
            model = self._make()
            model.fit(Xv, yv)
        entry = {'model': model, 'valid': bool(valid), 'precision': precision, 'base': base,
                 'n_val': n_sig, 'trained': time.time(), 'cols': list(X.columns)}
        self.models[key] = entry
        if joblib is not None:
            try:
                joblib.dump(entry, self._path(key))
            except Exception:
                pass
        logger.info(f"ML {key[0]} {key[1]}: valid={valid} precision={precision:.2f} base={base:.2f} n={n_sig}")

    def predict(self, key, df):
        m = self.state(key)
        if m is None:
            return {'state': 'training' if key in self.training else 'none'}
        if not m.get('valid'):
            return {'state': 'no_edge', 'precision': m.get('precision', 0)}
        try:
            X, _ = ml_features(df)
            row = X.iloc[[-1]][m['cols']]
            proba = m['model'].predict_proba(row)[0]
            cls = list(m['model'].classes_)
            pu, pdn = float(proba[cls.index(1)]), float(proba[cls.index(-1)])
            return {'state': 'ok', 'p_up': pu, 'p_dn': pdn, 'precision': m['precision']}
        except Exception as e:
            logger.debug(f"ML predict: {e}")
            return {'state': 'error'}


# ============================================================
# САМООБУЧЕНИЕ: отслеживание итогов сигналов
# ============================================================
def resolve_trade(direction, sl, tp1, entry, highs, lows, closes, horizon):
    """'win' / 'loss' / 'flat' / None (ещё не определено). Если в одном баре
    задеты и SL и TP — консервативно считаем убытком."""
    risk = abs(entry - sl)
    for i in range(min(len(highs), horizon)):
        if direction > 0:
            hit_sl, hit_tp = lows[i] <= sl, highs[i] >= tp1
        else:
            hit_sl, hit_tp = highs[i] >= sl, lows[i] <= tp1
        if hit_sl:
            return 'loss'
        if hit_tp:
            return 'win'
    if len(highs) >= horizon:
        pnl = (closes[min(len(closes), horizon) - 1] - entry) * direction
        if pnl > 0.5 * risk:
            return 'win'
        if pnl < -0.5 * risk:
            return 'loss'
        return 'flat'
    return None


class PerformanceTracker:
    PATH = os.path.join('signals', 'performance.json')

    def __init__(self):
        self.lock = threading.Lock()
        self.modules = {}      # name -> {'w': float, 'n': float}
        self.reg_modules = {}  # 'name|РЕЖИМ' -> {'w', 'n'}: надёжность модуля именно в этом режиме
        self.overall = {'w': 0, 'l': 0}
        self.pending = []
        self._load()

    def _load(self):
        try:
            if os.path.exists(self.PATH):
                with open(self.PATH, 'r', encoding='utf-8') as f:
                    d = json.load(f)
                self.modules = d.get('modules', {})
                self.reg_modules = d.get('reg_modules', {})
                self.overall = d.get('overall', self.overall)
                self.pending = d.get('pending', [])
        except Exception:
            pass

    def save(self):
        try:
            with self.lock:
                d = {'modules': self.modules, 'reg_modules': self.reg_modules, 'overall': self.overall, 'pending': self.pending[-200:]}
            with open(self.PATH, 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
        except Exception:
            pass

    def multiplier(self, name, regime=None):
        """Множитель веса модуля 0.55 … 1.5.
        Общая надёжность модуля + надёжность именно в текущем режиме рынка (тренд / флэт / сжатие).
        Оценка режима сжимается к общей, пока данных мало, поэтому вес меняется плавно."""
        with self.lock:
            m = self.modules.get(name)
            r = self.reg_modules.get(f'{name}|{regime}') if regime else None
        prior = CONFIG['perf_prior']
        wr = 0.5
        if m and m['n'] >= 5:
            wr = (m['w'] + prior * 0.5) / (m['n'] + prior)
        if r and r['n'] >= 6:
            wr = (r['w'] + prior * wr) / (r['n'] + prior)
        return float(max(0.55, min(1.5, 1 + (wr - 0.5) * 1.9)))

    def _bump(self, store, key, win, weight):
        m = store.setdefault(key, {'w': 0.0, 'n': 0.0})
        m['n'] += weight
        if win:
            m['w'] += weight

    def _credit(self, modules, outcome, weight=1.0, regime=None, against=()):
        """Учёт результата: согласные модули выигрывают вместе со сделкой, противоречившие — наоборот."""
        if outcome not in ('win', 'loss'):
            return
        with self.lock:
            for group, ok in ((modules, outcome == 'win'), (against, outcome == 'loss')):
                for nme in group:
                    self._bump(self.modules, nme, ok, weight)
                    if regime:
                        self._bump(self.reg_modules, f'{nme}|{regime}', ok, weight)

    def register(self, symbol, tf, res):
        plan = res.get('plan')
        if not plan:
            return
        with self.lock:
            self.pending.append({
                'symbol': symbol, 'tf': tf, 'dir': 1 if res['signal'] == 'BUY' else -1,
                'entry': plan['entry'], 'sl': plan['sl'], 'tp1': plan['tp1'],
                'bar_time': res.get('bar_time', 0), 'modules': res.get('aligned', []),
                'against': res.get('against', []), 'regime': res['regime']['name'],
                'created': time.time(),
            })

    def resolve_pending(self, feed):
        """Вызывается из фонового потока (там же, где работает MT5)."""
        with self.lock:
            items = list(self.pending)
        done = []
        for it in items:
            try:
                df = feed.rates(it['symbol'], it['tf'], 150)
                if df is None:
                    continue
                t = epoch_seconds(df['time'])
                mask = t > it['bar_time']
                if not mask.any():
                    continue
                hi, lo, cl = df['high'].values[mask], df['low'].values[mask], df['close'].values[mask]
                # последний бар формируется — не используем его для итога по времени
                if len(hi) > 1:
                    hi, lo, cl = hi[:-1], lo[:-1], cl[:-1]
                out = resolve_trade(it['dir'], it['sl'], it['tp1'], it['entry'], hi, lo, cl,
                                    CONFIG['perf_horizon_bars'])
                if out:
                    self._credit(it['modules'], out, regime=it.get('regime'), against=it.get('against', ()))
                    with self.lock:
                        if out == 'win':
                            self.overall['w'] += 1
                        elif out == 'loss':
                            self.overall['l'] += 1
                    done.append(it)
            except Exception as e:
                logger.debug(f"resolve: {e}")
            if time.time() - it['created'] > 3 * 86400:
                done.append(it)
        if done:
            with self.lock:
                self.pending = [p for p in self.pending if p not in done]
            self.save()

    def seed_from_history(self, engine, symbol, tf, df, step=4, max_samples=350):
        """Быстрый «прогрев»: прогоняем движок по истории и учим веса модулей."""
        try:
            df = df.reset_index(drop=True)
            n = len(df)
            start = max(CONFIG['min_bars'] + 1, n - 1500)
            idxs = list(range(start, n - CONFIG['perf_horizon_bars'] - 1, step))[-max_samples:]
            cnt = 0
            for end in idxs:
                sub = df.iloc[:end + 1]                       # последняя строка = «формирующийся» бар
                res = engine.analyze(symbol, tf, sub, {'replay': True})
                if not res or res['signal'] == 'NEUTRAL' or not res.get('plan'):
                    continue
                p = res['plan']
                fut = df.iloc[end:end + CONFIG['perf_horizon_bars'] + 1]
                out = resolve_trade(1 if res['signal'] == 'BUY' else -1, p['sl'], p['tp1'], p['entry'],
                                    fut['high'].values, fut['low'].values, fut['close'].values,
                                    CONFIG['perf_horizon_bars'])
                if out:
                    self._credit(res.get('aligned', []), out, weight=0.5, regime=res['regime']['name'],
                                 against=res.get('against', []))   # история весит вдвое меньше
                    cnt += 1
            if cnt:
                self.save()
            logger.info(f"Прогрев {symbol} {tf}: учтено {cnt} исторических сигналов")
        except Exception as e:
            logger.warning(f"seed: {e}")

    def stats(self):
        with self.lock:
            w, l = self.overall['w'], self.overall['l']
        n = w + l
        return {'n': n, 'winrate': (w / n) if n else None}


# ============================================================
# ДВИЖОК: объединение модулей, фильтры, торговый план
# ============================================================
class QuantumEngine:
    def __init__(self, tracker=None, ml=None):
        self.tracker = tracker
        self.ml = ml
        self.nn = None
        self.name = '⚛️ QUANTUM EDGE ULTIMATE'

    # ---------- вспомогательное ----------
    @staticmethod
    def _grade(conf):
        if conf >= CONFIG['grade_aplus']:
            return 'A+'
        if conf >= CONFIG['grade_a']:
            return 'A'
        if conf >= CONFIG['min_confidence']:
            return 'B'
        return '-'

    def _plan(self, direction, price, I, X):
        atr = max(_num(I['atr'][-1]), 1e-12)
        st = X['struct']
        sl_dist = 1.6 * atr
        if direction > 0:
            sw = [p for _, p in st['pl'] if p < price and price - p < 3.2 * atr]
            if sw:
                sl_dist = float(np.clip(price - (max(sw) - 0.15 * atr), 1.2 * atr, 3.0 * atr))
        else:
            sw = [p for _, p in st['ph'] if p > price and p - price < 3.2 * atr]
            if sw:
                sl_dist = float(np.clip((min(sw) + 0.15 * atr) - price, 1.2 * atr, 3.0 * atr))
        sl = price - direction * sl_dist
        tp1 = price + direction * 1.5 * sl_dist
        tp2 = price + direction * 2.5 * sl_dist
        # ближайший уровень против сделки
        lv = X['levels']
        opp = lv['resistance'] if direction > 0 else lv['support']
        room = None
        if opp is not None:
            room = abs(opp['price'] - price) / sl_dist
        return {'entry': float(price), 'sl': float(sl), 'tp1': float(tp1), 'tp2': float(tp2),
                'rr': 1.5, 'risk': float(sl_dist), 'room_r': room}

    # ---------- основной анализ ----------
    def analyze(self, symbol, tf, df, ctx):
        try:
            if df is None or len(df) < CONFIG['min_bars'] + 1:
                return None
            replay = bool(ctx.get('replay'))
            live = bool(ctx.get('live'))
            # обычный режим — только закрытые свечи; live — ранний сигнал по формирующейся
            df_closed = (df if live else df.iloc[:-1]).reset_index(drop=True)
            I = compute_indicators(df_closed)
            c = I['c']
            atr = max(_num(I['atr'][-1]), 1e-12)
            price = _num(ctx.get('mid'), c[-1]) or c[-1]
            bar_time = 0
            if I['time'] is not None:
                bar_time = int(pd.Timestamp(I['time'].iloc[-1]).value // 10 ** 9)

            regime = detect_regime(I)
            struct = market_structure(I)
            levels = sr_levels(I)
            X = {'regime': regime, 'struct': struct, 'levels': levels}

            # --- модули ---
            outs = {}
            for name, fn in MODULE_FUNCS.items():
                try:
                    r = fn(I, X)
                    if r:
                        outs[name] = r
                except Exception as e:
                    logger.debug(f"модуль {name}: {e}")

            # --- нейросети ---
            if not replay and self.nn is not None and self.nn.enabled:
                try:
                    r = self.nn.module_signal(symbol, tf, I)
                    if r:
                        outs['nn'] = r
                except Exception as e:
                    logger.debug(f'нейросети: {e}')

            # --- ML ---
            ml_info = {'state': 'off'}
            if not replay and self.ml is not None:
                key = (symbol, tf)
                ml_info = self.ml.predict(key, df_closed)
                if ml_info.get('state') == 'ok':
                    pu, pdn = ml_info['p_up'], ml_info['p_dn']
                    edge = pu - pdn
                    if abs(edge) > 0.12 and max(pu, pdn) > 0.42:
                        d = 1 if edge > 0 else -1
                        outs['ml'] = _sig(d, min(0.45 + abs(edge) * 1.1, 0.92),
                                          f"ML: вероятность {'роста' if d > 0 else 'падения'} {max(pu, pdn) * 100:.0f}%")

            # --- старший ТФ, сессия ---
            htf = None if replay else htf_trend(ctx.get('htf_df'))
            ses = {'name': '—', 'emoji': '', 'quality': 1.0, 'open': True} if replay else session_info(symbol, ctx.get('utc'))

            # --- голосование: слияние свидетельств ---
            # Вклад модуля = вес × сила сигнала. Вес = база × режим рынка × обучаемая надёжность
            # (общая и в этом режиме). Уверенность насыщается (каждый следующий согласный модуль даёт
            # меньше), а противоречащие голоса вычитаются. Калибровка не зависит от числа модулей:
            # новые системы анализа добавляют свидетельства, а не «разбавляют» долю.
            reg_name = regime['name']
            reg_mult = REGIME_MULT.get(reg_name, {})
            buy = sell = 0.0
            wtot = 0.0
            aligned_s = {1: 0.0, -1: 0.0}
            aligned_w = {1: 0.0, -1: 0.0}
            names = {1: [], -1: []}
            cats = {1: set(), -1: set()}
            reasons = {1: [], -1: []}
            weights = {}
            for name, (w0, cat) in MODULES.items():
                rm = reg_mult.get(name, 1.0)
                pm = self.tracker.multiplier(name, reg_name) if self.tracker is not None else 1.0
                w = w0 * rm * pm
                weights[name] = {'w': round(w, 3), 'reg': round(rm, 2), 'perf': round(pm, 2)}
                wtot += w
                r = outs.get(name)
                if not r:
                    continue
                contrib = w * r['s']
                if r['d'] > 0:
                    buy += contrib
                else:
                    sell += contrib
                aligned_s[r['d']] += contrib
                aligned_w[r['d']] += w
                names[r['d']].append(name)
                cats[r['d']].add(cat)
                reasons[r['d']].append((contrib, r['r']))

            total = buy + sell
            if total <= 0 or wtot <= 0:
                return self._neutral(price, regime, ses, htf, ml_info, bar_time, 'Нет сигналов модулей', I)
            d = 1 if buy >= sell else -1
            win, lose = (buy, sell) if d > 0 else (sell, buy)
            net = max(0.0, win - CONFIG['conflict_weight'] * lose)
            core = 1.0 - math.exp(-net / CONFIG['evidence_scale'])
            purity = win / total                                  # 0.5 … 1: чистота голосов
            avg_s = aligned_s[d] / aligned_w[d] if aligned_w[d] > 0 else 0.0
            conf = core * (0.82 + 0.18 * min(1.0, (purity - 0.5) / 0.30))
            conf *= 0.88 + 0.24 * avg_s                           # качество самих сигналов (0.88 … 1.12)
            conf *= 1.0 + 0.04 * min(max(len(cats[d]) - 1, 0), 3)  # независимые семейства подтверждают друг друга

            notes = []
            # --- множители-фильтры ---
            if htf is not None:
                if htf['dir'] == d:
                    conf *= 1.07
                    notes.append('старший ТФ подтверждает')
                elif htf['dir'] == -d:
                    conf *= 0.82
                    notes.append('против старшего ТФ')
            if regime['name'] == 'TREND' and regime['dir'] == -d:
                conf *= 0.80
                notes.append('контртренд')
            conf *= (0.88 + 0.14 * ses['quality'])
            if not replay:
                tc_pen, tc_items = time_caution(ctx.get('utc'))
                if tc_pen < 1.0:
                    conf *= tc_pen
                    shorts = [x[2] for x in tc_items if x[2]]
                    if shorts:
                        notes.append('осторожно: ' + shorts[0])
            if regime['name'] == 'VOLATILE':
                conf *= 0.92
            lvl_room = None
            plan = self._plan(d, price, I, X)
            if plan['room_r'] is not None and plan['room_r'] < 1.2:
                conf *= 0.90
                notes.append('рядом сильный уровень')
            lvl_room = plan['room_r']
            conf = float(max(0.0, min(conf, 0.97)))

            # --- жёсткие условия ---
            block = None
            n_al = len(names[d])
            if n_al < CONFIG['min_aligned_modules'] or len(cats[d]) < CONFIG['min_aligned_categories']:
                block = 'мало подтверждений'
            elif lose > CONFIG['max_opposition'] * win:
                block = 'есть сильное противоречие'
            bar_range = I['h'][-1] - I['l'][-1]
            if not replay:
                if bar_range > CONFIG['spike_atr_mult'] * atr:
                    block = 'всплеск волатильности (новости?)'
                spread = _num(ctx.get('spread'))
                if spread > CONFIG['max_spread_atr'] * atr:
                    block = 'спред слишком широкий'
                if not ses['open']:
                    block = 'рынок закрыт'

            grade = self._grade(conf)
            lean = {'dir': d, 'pct': conf}
            top_reasons = [r for _, r in sorted(reasons[d], key=lambda x: -x[0])][:6]
            if live:
                notes.append('ранний сигнал (свеча формируется)')

            result = {
                'signal': 'NEUTRAL', 'strength': conf, 'confidence': conf, 'grade': grade,
                'reasons': top_reasons, 'notes': notes, 'price': price, 'strategy': self.name,
                'regime': regime, 'session': ses, 'mtf': htf, 'ml': ml_info, 'lean': lean,
                'aligned': names[d], 'against': names[-d], 'weights': weights, 'bar_time': bar_time, 'block': block,
                'vote_summary': {'buy_ratio': buy / wtot, 'sell_ratio': sell / wtot,
                                 'total_votes': len(outs), 'active_strategies': list(outs.keys())},
                'plan': plan, 'modules_total': len(MODULES),
            }
            if block is None and grade != '-':
                result['signal'] = 'BUY' if d > 0 else 'SELL'
            return result
        except Exception as e:
            logger.error(f"Движок: {e}", exc_info=False)
            return None

    def _neutral(self, price, regime, ses, htf, ml_info, bar_time, why, I=None):
        return {'signal': 'NEUTRAL', 'strength': 0.0, 'confidence': 0.0, 'grade': '-', 'reasons': [why],
                'notes': [], 'price': price, 'strategy': self.name, 'regime': regime, 'session': ses,
                'mtf': htf, 'ml': ml_info, 'lean': {'dir': 0, 'pct': 0.0}, 'aligned': [],
                'bar_time': bar_time, 'block': None, 'vote_summary': {}, 'plan': None,
                'modules_total': len(MODULES)}


# ============================================================
# МЕНЕДЖЕР СИГНАЛОВ
# ============================================================
class SignalManager:
    PATH = os.path.join('signals', 'history.json')

    def __init__(self):
        self.active_signals = {}
        self.signal_history = []
        self.cooldown_tracker = {}
        self.signal_stats = {'total': 0, 'buy': 0, 'sell': 0}
        self.load_history()

    def load_history(self):
        try:
            if os.path.exists(self.PATH):
                with open(self.PATH, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                self.signal_history = data.get('history', [])
                self.signal_stats.update(data.get('stats', {}))
        except Exception:
            pass

    def save_history(self):
        try:
            data = {'history': self.signal_history[-1500:], 'stats': self.signal_stats,
                    'last_update': datetime.now().isoformat()}
            with open(self.PATH, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=1, default=str, ensure_ascii=False)
        except Exception:
            pass

    @staticmethod
    def expiry_seconds(tf):
        return int(max(90, min(TF_SECONDS.get(tf, 60) * 2.5, 3600)))

    def add_signal(self, symbol, tf, res, force=False):
        now = datetime.now()
        typ = res['signal']
        last = None if force else self.cooldown_tracker.get(symbol)
        if last:
            since = (now - last[0]).total_seconds()
            if since < CONFIG['signal_cooldown_seconds']:
                return None
            # повтор в ту же сторону — не чаще, чем раз в 1.5 бара
            if last[1] == typ and since < TF_SECONDS.get(tf, 60) * 1.0:
                return None
        act = None if force else self.active_signals.get(symbol)
        if act and act['expiry'] > now:
            same = act['type'] == typ
            rank = {'B': 1, 'A': 2, 'A+': 3}
            new_r, old_r = rank.get(res['grade'], 0), rank.get(act['grade'], 0)
            if res.get('bar_time') == act.get('bar_time'):
                return None
            if same and new_r <= old_r:                   # тот же сигнал обновляется, только если класс выше
                return None
            if not same and new_r < old_r:                # разворот допускается не слабее текущего (анти-флип)
                return None
        if act and act.get('bar_time') == res.get('bar_time') and act['type'] == typ:
            return None
        plan = res.get('plan') or {}
        data = {
            'symbol': symbol, 'tf': tf, 'type': typ, 'strength': res['strength'], 'grade': res['grade'],
            'reasons': res['reasons'][:5], 'notes': res.get('notes', []), 'price': res['price'],
            'strategy': res['strategy'], 'plan': plan, 'regime': res['regime']['label'],
            'session': res['session']['name'], 'mtf': (res['mtf'] or {}).get('dir'),
            'ml': res.get('ml', {}), 'aligned': res.get('aligned', []), 'bar_time': res.get('bar_time', 0),
            'timestamp': now, 'timestamp_str': now.strftime('%H:%M:%S'),
            'expiry': now + timedelta(seconds=self.expiry_seconds(tf)), 'digits': res.get('digits', 5),
        }
        self.active_signals[symbol] = data
        self.cooldown_tracker[symbol] = (now, typ)
        self.signal_stats['total'] += 1
        self.signal_stats['buy' if typ == 'BUY' else 'sell'] += 1
        hist = {k: v for k, v in data.items() if k not in ('ml',)}
        self.signal_history.append(hist)
        self.save_history()
        logger.info(f"⚡ {symbol} {tf} {typ} [{res['grade']}] {res['strength']:.2f} @ {res['price']:.5f}")
        return data

    def check_and_expire(self):
        now = datetime.now()
        expired = [s for s, v in self.active_signals.items() if v['expiry'] < now]
        for s in expired:
            self.active_signals.pop(s, None)
        return expired

    def get_active(self, symbol):
        s = self.active_signals.get(symbol)
        if s and s['expiry'] > datetime.now():
            return s
        self.active_signals.pop(symbol, None)
        return None

    def get_stats(self):
        self.check_and_expire()
        st = dict(self.signal_stats)
        st['active'] = len(self.active_signals)
        return st


# ============================================================
# ИСТОЧНИК ДАННЫХ (MetaTrader 5)
# ============================================================
class MT5Feed:
    def __init__(self):
        self.ok = False
        self._info = {}
        if mt5 is None:
            logger.warning('Модуль MetaTrader5 не найден')
            return
        try:
            self.ok = bool(mt5.initialize())
            if not self.ok:
                logger.warning('MT5 не инициализирован — запустите терминал MetaTrader 5')
        except Exception as e:
            logger.error(f'MT5: {e}')

    def tf_const(self, tf):
        return {'M1': mt5.TIMEFRAME_M1, 'M5': mt5.TIMEFRAME_M5, 'M15': mt5.TIMEFRAME_M15,
                'M30': mt5.TIMEFRAME_M30, 'H1': mt5.TIMEFRAME_H1, 'H4': mt5.TIMEFRAME_H4,
                'D1': mt5.TIMEFRAME_D1}.get(tf, mt5.TIMEFRAME_M1)

    def symbols(self):
        fallback = ['EURUSD', 'GBPUSD', 'USDJPY', 'AUDUSD', 'USDCAD', 'NZDUSD']
        if not self.ok:
            return fallback
        try:
            cur = {'USD', 'EUR', 'GBP', 'JPY', 'CHF', 'AUD', 'CAD', 'NZD'}
            out = []
            for s in (mt5.symbols_get() or []):
                n = s.name
                if len(n) >= 6 and n[:3].isalpha() and n[3:6].isalpha() and len(n) <= 10:
                    if n[:3].upper() in cur and n[3:6].upper() in cur:
                        out.append(n)
            return sorted(set(out)) or fallback
        except Exception:
            return fallback

    def select(self, symbol):
        try:
            mt5.symbol_select(symbol, True)
        except Exception:
            pass

    def digits(self, symbol):
        if symbol in self._info:
            return self._info[symbol]
        d = 3 if 'JPY' in symbol.upper() else 5
        try:
            si = mt5.symbol_info(symbol)
            if si is not None:
                d = int(si.digits)
                self._info[symbol] = d
        except Exception:
            pass
        return d

    def rates(self, symbol, tf, n):
        if not self.ok:
            return None
        try:
            r = mt5.copy_rates_from_pos(symbol, self.tf_const(tf), 0, n)
            if r is None or len(r) < 3:
                return None
            df = pd.DataFrame(r)
            df['time'] = pd.to_datetime(df['time'], unit='s')
            return df
        except Exception:
            return None

    def tick(self, symbol):
        if not self.ok:
            return None
        try:
            t = mt5.symbol_info_tick(symbol)
            if t is None:
                return None
            return float(t.bid), float(t.ask), int(t.time)
        except Exception:
            return None

    def shutdown(self):
        try:
            if mt5 is not None and self.ok:
                mt5.shutdown()
        except Exception:
            pass


# ============================================================
# ЗВУК (в отдельном потоке — интерфейс не блокируется)
# ============================================================
class SoundManager:
    def __init__(self):
        self.enabled = CONFIG['sound_enabled']
        self.last_time = 0.0

    def toggle(self, enabled):
        self.enabled = enabled

    def play(self, direction, grade='B'):
        if not self.enabled or winsound is None:
            return
        if time.time() - self.last_time < 2:
            return
        self.last_time = time.time()
        base = CONFIG['sound_buy_freq'] if direction == 'BUY' else CONFIG['sound_sell_freq']
        sign = 1 if direction == 'BUY' else -1
        steps = {'B': [0], 'A': [0, 200], 'A+': [0, 200, 400]}.get(grade, [0])
        dur = CONFIG['sound_duration']

        def run():
            try:
                for i, st in enumerate(steps):
                    winsound.Beep(max(200, base + sign * st), dur if i == 0 else dur // 2)
                    time.sleep(0.05)
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()


# ============================================================
# ФОНОВЫЙ ПОТОК АНАЛИЗА (всё тяжёлое — здесь, не в интерфейсе)
# ============================================================
# ============================================================
# ВРЕМЯ И ПАРЫ: когда и что торговать выгоднее всего
# ============================================================
def _local_to_utc(zone, y, mo, d, h, mi=0):
    """Местное время финансового центра → UTC (с учётом летнего времени на эту дату)"""
    if _ZI is not None:
        return datetime(y, mo, d, h, mi, tzinfo=_ZI[zone]).astimezone(timezone.utc)
    base = datetime(y, mo, d, h, mi, tzinfo=timezone.utc)
    off = _manual_offset_hours(zone, base - timedelta(hours=_manual_offset_hours(zone, base)))
    return base - timedelta(hours=off)


def _first_friday(year, month):
    d = datetime(year, month, 1)
    return d + timedelta(days=(4 - d.weekday()) % 7)


def time_caution(utc=None):
    """Предупреждения по времени: ролловер, NFP, открытие недели, пятничный вечер, открытие сессий.
    Возвращает (множитель уверенности, [(уровень, текст, коротко)])"""
    utc = _as_utc(utc)
    ny = _local('America/New_York', utc)
    hm, wd = ny.hour + ny.minute / 60.0, ny.weekday()
    items, pen = [], 1.0
    if not market_open(utc):
        items.append(('info', 'Рынок закрыт — откроется в воскресенье в 17:00 по Нью-Йорку', ''))
        return pen, items
    if 16.5 <= hm < 17.5 and wd < 4:
        items.append(('warn', 'Ролловер (16:30–17:30 по Нью-Йорку): спреды расширены, торговать не стоит', 'ролловер'))
        pen *= 0.75
    if wd == 6 and hm < 19.0:
        items.append(('warn', 'Открытие недели: ликвидность низкая, спреды ещё широкие', 'открытие недели'))
        pen *= 0.80
    if wd == 4 and hm >= 14.0:
        items.append(('info', 'Пятничный вечер: ликвидность падает, возможны гэпы на выходные', 'пятница'))
        pen *= 0.92
    if ny.date() == _first_friday(ny.year, ny.month).date() and 7.0 <= hm < 10.5:
        items.append(('high', 'NFP (8:30 по Нью-Йорку): возможны резкие скачки цены', 'NFP'))
        pen *= 0.80
    for key, nm, zone, a, b in SESSIONS:
        if key == 'SYD':
            continue
        t = _local(zone, utc)
        if t.weekday() < 5 and a <= t.hour + t.minute / 60.0 < a + 0.5:
            items.append(('info', f'Открытие сессии {nm}: волатильность выше обычной', ''))
    return pen, items


def upcoming_events(utc=None, hours=24):
    """Ближайшие события (UTC-время, уровень, текст) на ближайшие сутки"""
    utc = _as_utc(utc)
    end = utc + timedelta(hours=hours)
    out = []
    for dd in (0, 1, 2):
        day = (utc + timedelta(days=dd)).date()
        for key, nm, zone, a, b in SESSIONS:
            for mdd in (-1, 0, 1):
                dday = day + timedelta(days=mdd)
                t = _local_to_utc(zone, dday.year, dday.month, dday.day, a)
                if utc < t <= end and _local(zone, t).weekday() < 5 and market_open(t):
                    out.append((t, 'info', f'Открытие сессии {nm}'))
        ff = _first_friday(day.year, day.month).date()
        if day == ff:
            t = _local_to_utc('America/New_York', day.year, day.month, day.day, 8, 30)
            if utc < t <= end:
                out.append((t, 'high', 'NFP — данные по рынку труда США'))
        if day.weekday() < 5:
            t = _local_to_utc('America/New_York', day.year, day.month, day.day, 16, 30)
            if utc < t <= end:
                out.append((t, 'warn', 'Ролловер: спреды расширяются' if day.weekday() < 4 else 'Закрытие недели в 17:00 (Нью-Йорк)'))
    out = sorted({(t, lv, tx) for t, lv, tx in out})
    return out


def _smooth24(x):
    x = np.asarray(x, dtype=float)
    return 0.25 * np.roll(x, 1) + 0.5 * x + 0.25 * np.roll(x, -1)


class MarketIntel:
    """Профиль активности по часам суток (UTC) для каждой пары: ход цены, спред, «чистота» свечей.
    Считается по истории брокера (H1, ~20 дней); пока данных нет — по расписанию сессий с учётом летнего времени."""
    REFRESH = 6 * 3600
    PATH = os.path.join('signals', 'intel.json')

    def __init__(self):
        self.lock = threading.Lock()
        self.profiles = {}
        self.offset = None            # смещение времени сервера брокера от UTC (часы)
        self.offset_src = ''
        self._ptr = 0
        self._last_step = 0.0
        self._retry = {}
        self._cache = {}
        self._load()

    # ---------- сохранение ----------
    def _load(self):
        try:
            if os.path.exists(self.PATH):
                with open(self.PATH, 'r', encoding='utf-8') as f:
                    d = json.load(f)
                self.offset = d.get('offset')
                self.offset_src = d.get('offset_src', '')
                for s, p in d.get('profiles', {}).items():
                    self.profiles[s] = {k: (np.array(v) if isinstance(v, list) else v) for k, v in p.items()}
        except Exception as e:
            logger.debug(f'intel load: {e}')

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.PATH) or '.', exist_ok=True)
            with self.lock:
                d = {'offset': self.offset, 'offset_src': self.offset_src,
                     'profiles': {s: {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in p.items()}
                                  for s, p in self.profiles.items()}}
            with open(self.PATH, 'w', encoding='utf-8') as f:
                json.dump(d, f)
        except Exception as e:
            logger.debug(f'intel save: {e}')

    # ---------- время сервера брокера ----------
    def detect_offset(self, feed, sym):
        t = feed.tick(sym) if feed is not None else None
        if not t or len(t) < 3 or not t[2]:
            return
        delta = t[2] - time.time()
        k = round(delta / 3600.0)
        if abs(delta - k * 3600) < 240 and -12 <= k <= 14:        # свежий тик → смещение определено точно
            if self.offset != k or self.offset_src != 'тик':
                self.offset, self.offset_src = k, 'тик'

    def _guess_offset(self, by_server_hour):
        """Если свежего тика нет (выходные) — подбираем смещение по совпадению с типичным суточным профилем"""
        prior = self.prior_scores('EURUSD')
        x = np.asarray(by_server_hour, dtype=float)
        best, bk = -9.0, 0
        for k in range(-6, 13):
            xs = np.array([x[(h + k) % 24] for h in range(24)])
            if xs.std() < 1e-12:
                continue
            c = float(np.corrcoef(xs, prior)[0, 1])
            if c > best:
                best, bk = c, k
        return bk

    # ---------- профиль пары ----------
    def build(self, sym, df, digits):
        if df is None or len(df) < 120 or 'time' not in df:
            return None
        pip, point = pip_size(digits), 10.0 ** -digits
        t = pd.to_datetime(df['time'])
        h = df['high'].values.astype(float)
        l = df['low'].values.astype(float)
        o = df['open'].values.astype(float)
        c = df['close'].values.astype(float)
        spr_pts = df['spread'].values.astype(float) if 'spread' in df else np.zeros(len(df))
        rng = (h - l) / pip
        spr = spr_pts * point / pip
        body = np.abs(c - o) / np.maximum(h - l, 1e-12)
        hs = t.dt.hour.values
        ok = rng > 0
        by_srv = np.array([rng[ok & (hs == k)].mean() if (ok & (hs == k)).any() else 0.0 for k in range(24)])
        off = self.offset
        if off is None:
            off = self._guess_offset(by_srv)
            self.offset, self.offset_src = off, 'профиль'
        hu = (hs - off) % 24
        dow = (t - pd.to_timedelta(off, unit='h')).dt.dayofweek.values
        prof = {'range': np.zeros(24), 'spread': np.zeros(24), 'body': np.zeros(24), 'n': np.zeros(24)}
        for k in range(24):
            m = ok & (hu == k)
            if m.sum() < 3:
                continue
            r = rng[m]
            r = np.clip(r, 0, np.percentile(r, 97))
            prof['range'][k], prof['spread'][k] = r.mean(), float(np.median(spr[m]))
            prof['body'][k], prof['n'][k] = body[m].mean(), float(m.sum())
        dr = np.array([rng[ok & (dow == d)].mean() if (ok & (dow == d)).any() else 0.0 for d in range(5)])
        prof['dow'] = dr / dr.mean() if dr.mean() > 0 else np.ones(5)
        prof['ts'] = time.time()
        prof['bars'] = float(ok.sum())
        prof['digits'] = float(digits)
        return prof

    def step(self, feed, symbols, digits_fn):
        """Один шаг фонового обновления (вызывается из потока анализа): одна пара за вызов"""
        now = time.time()
        if now - self._last_step < 0.8 or not symbols:
            return
        self._last_step = now
        sym = None
        for _ in range(len(symbols)):
            self._ptr = (self._ptr + 1) % len(symbols)
            s = symbols[self._ptr]
            p = self.profiles.get(s)
            if self._retry.get(s, 0) > now:
                continue
            if p is None or now - p.get('ts', 0) > self.REFRESH:
                sym = s
                break
        if sym is None:
            return
        self.detect_offset(feed, sym)
        df = feed.rates(sym, 'H1', 500)
        prof = self.build(sym, df, digits_fn(sym)) if df is not None else None
        if prof is None:
            self._retry[sym] = now + 300
            return
        with self.lock:
            self.profiles[sym] = prof
            self._cache.clear()
        if len(self.profiles) % 5 == 0:
            self.save()

    # ---------- оценки ----------
    def prior_scores(self, sym, utc=None):
        """Активность по часам UTC по расписанию сессий (с летним временем) и валютам пары"""
        utc = _as_utc(utc)
        homes = tuple(sorted({_HOME_SESSION.get(sym[:3].upper()), _HOME_SESSION.get(sym[3:6].upper())} - {None}))
        key = ('prior', homes, utc.date())
        if key in self._cache:
            return self._cache[key]
        day = utc.replace(hour=0, minute=0, second=0, microsecond=0)
        day += timedelta(days=(2 - day.weekday()))               # среда этой недели — полная торговая неделя
        wts = {'SYD': 0.40, 'TOK': 0.70, 'LON': 1.0, 'NY': 0.95}
        out = np.zeros(24)
        for h in range(24):
            keys = open_sessions(day + timedelta(hours=h, minutes=30))
            ws = sorted((wts[k] for k in keys), reverse=True)
            v = (ws[0] if ws else 0.10) + (0.35 * ws[1] if len(ws) > 1 else 0.0)
            v += 0.18 * sum(1 for k in homes if k in keys)
            out[h] = v
        out = out / out.max()
        self._cache[key] = out
        return out

    def scores(self, sym, utc=None):
        """(оценка 0..1 по часам UTC, источник, профиль)"""
        utc = _as_utc(utc)
        prof = self.profiles.get(sym)
        key = ('sc', sym, utc.date(), prof.get('ts') if prof else None)
        if key in self._cache:
            return self._cache[key]
        prior = _smooth24(self.prior_scores(sym, utc))
        if prof is None or float(np.sum(prof['n'])) < 120:
            res = (prior / prior.max(), 'расчёт по сессиям', None)
        else:
            eff = prof['range'] / np.maximum(prof['spread'], 0.15)
            eff = eff * (0.65 + 0.35 * prof['body'])
            if np.any(prof['n'] < 3):
                eff[prof['n'] < 3] = float(np.median(eff[prof['n'] >= 3])) * 0.3 if np.any(prof['n'] >= 3) else 0.0
            m = _smooth24(eff / max(float(eff.max()), 1e-12))
            sc = 0.7 * m + 0.3 * prior
            res = (sc / sc.max(), 'по данным вашего брокера', prof)
        self._cache[key] = res
        return res

    def rank_now(self, symbols, utc=None, live=None, sigs=None):
        """Рейтинг пар на текущий момент: абсолютная выгодность (ход / спред) + фаза суточного цикла пары"""
        utc = _as_utc(utc)
        frac, h = utc.minute / 60.0, utc.hour
        rows = []
        for s in symbols:
            sc, src, prof = self.scores(s, utc)
            row = {'sym': s, 'phase': float(sc[h] * (1 - frac) + sc[(h + 1) % 24] * frac), 'src': src}
            if prof is not None:
                rn = float(prof['range'][h] * (1 - frac) + prof['range'][(h + 1) % 24] * frac)
                sn = float(prof['spread'][h] * (1 - frac) + prof['spread'][(h + 1) % 24] * frac)
                row.update(range=rn, spread_typ=sn, eff=rn / max(sn, 0.15))
            if live and s in live:
                row['spread_live'] = live[s]
            rows.append(row)
        effs = np.array([r['eff'] for r in rows if 'eff' in r])
        for r in rows:
            if 'eff' in r and len(effs) >= 4:
                pr = float((effs < r['eff']).sum()) / max(len(effs) - 1, 1)
                r['score'] = 0.55 * pr + 0.45 * r['phase']
            elif len(effs) >= 4:                                # профиль ещё считается — нейтральная абсолютная оценка
                r['score'] = 0.55 * 0.5 + 0.45 * r['phase']
            else:
                r['score'] = 0.9 * r['phase']
            sl, st = r.get('spread_live'), r.get('spread_typ')
            if sl is not None and st is not None and sl > 1.6 * st + 0.2:
                r['wide'] = True
                r['score'] *= 0.8
            if sigs and r['sym'] in sigs:
                r['sig'] = sigs[r['sym']]
        rows.sort(key=lambda r: -r['score'])
        return rows

    def best_windows(self, sym, utc=None, length=3, n=2):
        """Лучшие окна суток (начало по UTC, длина, средняя оценка) и худшие часы"""
        sc, src, prof = self.scores(sym, utc)
        tot = np.array([sum(sc[(h + i) % 24] for i in range(length)) / length for h in range(24)])
        wins, used = [], np.zeros(24, bool)
        for h in np.argsort(-tot):
            span = [(int(h) + i) % 24 for i in range(length)]
            if used[span].any():
                continue
            wins.append((int(h), length, float(tot[h])))
            used[[(int(h) + i) % 24 for i in range(-length + 1, length)]] = True
            if len(wins) >= n:
                break
        low = [h for h in range(24) if sc[h] < 0.28]
        return sorted(wins, key=lambda w: -w[2]), low


# ============================================================
# НЕЙРОСЕТИ — комплекс из четырёх бесплатных локальных сетей (чистый numpy, без внешних сервисов)
#   MLP·индикаторы  — многослойный перцептрон по ~30 признакам (RSI, MACD, EMA, ADX, свечи, объём, время)
#   MLP·паттерн     — перцептрон по форме последних 24 свечей
#   ESN·ряд         — эхо-сеть (reservoir): помнит последовательность свечей
#   ELM·быстрая     — экстремальная машина обучения (случайный слой + регрессия)
# Обучение на истории выбранной пары, проверка «вперёд» на последних 25% данных;
# сеть без преимущества на проверке автоматически отключается. Итог — взвешенное голосование.
# ============================================================
NN_HORIZON = {'M1': 10, 'M5': 6, 'M15': 5, 'M30': 4, 'H1': 4, 'H4': 3, 'D1': 3}
NN_FEATURES = ['ret1', 'ret3', 'ret5', 'ret10', 'ret20', 'ret40', 'rsi', 'rsi_d', 'macd_h', 'd_ema9', 'd_ema21',
               'd_ema50', 'd_ema200', 'ema_sp', 'adx', 'di', 'bb', 'stk', 'body', 'uw', 'lw', 'cpos', 'vol_z',
               'atr_r', 'cmf', 'h_sin', 'h_cos']
NN_NETS = [('mlp_f', 'MLP · индикаторы'), ('mlp_w', 'MLP · паттерн'), ('esn', 'ESN · ряд'), ('elm', 'ELM · быстрая')]
NN_DESC = {
    'ret1': lambda v: f'последняя свеча {v:+.1f} ATR',
    'ret3': lambda v: f'за 3 бара {v:+.1f} ATR',
    'ret5': lambda v: f'за 5 баров {v:+.1f} ATR',
    'ret10': lambda v: f'за 10 баров {v:+.1f} ATR',
    'ret20': lambda v: f'за 20 баров {v:+.1f} ATR',
    'ret40': lambda v: f'за 40 баров {v:+.1f} ATR',
    'rsi': lambda v: f"RSI {50 + v * 25:.0f}" + (' — перепродан' if 50 + v * 25 < 32 else ' — перекуплен' if 50 + v * 25 > 68 else ''),
    'rsi_d': lambda v: f"RSI {'растёт' if v > 0 else 'падает'} ({v * 20:+.0f} за 3 бара)",
    'macd_h': lambda v: f"MACD-гистограмма {'+' if v > 0 else '−'}{abs(v):.2f} ATR",
    'd_ema9': lambda v: f"цена {v:+.1f} ATR от EMA9",
    'd_ema21': lambda v: f"цена {v:+.1f} ATR от EMA21",
    'd_ema50': lambda v: f"цена {v:+.1f} ATR от EMA50",
    'd_ema200': lambda v: f"цена {v:+.1f} ATR от EMA200",
    'ema_sp': lambda v: f"EMA9 {'выше' if v > 0 else 'ниже'} EMA21 на {abs(v):.1f} ATR",
    'adx': lambda v: f'ADX {20 + v * 15:.0f}',
    'di': lambda v: f"{'+DI' if v > 0 else '−DI'} сильнее ({abs(v) * 30:.0f} п.)",
    'bb': lambda v: f"в полосах Боллинджера {'выше' if v > 0 else 'ниже'} середины",
    'stk': lambda v: f"Stoch {50 + v * 30:.0f}" + (' — перепродан' if 50 + v * 30 < 20 else ' — перекуплен' if 50 + v * 30 > 80 else ''),
    'body': lambda v: f"тело свечи {v:+.1f} ATR",
    'uw': lambda v: f'верхняя тень {v:.1f} ATR',
    'lw': lambda v: f'нижняя тень {v:.1f} ATR',
    'cpos': lambda v: f"закрытие в {'верхней' if v > 0 else 'нижней'} части свечи",
    'vol_z': lambda v: f'объём {"выше" if v > 0 else "ниже"} нормы ({v:+.1f}σ)',
    'atr_r': lambda v: f"волатильность {'растёт' if v > 0 else 'падает'} ({v * 100:+.0f}%)",
    'cmf': lambda v: f"поток денег CMF {v:+.2f}",
    'h_sin': lambda v: 'время суток благоприятствует',
    'h_cos': lambda v: 'время суток благоприятствует',
}


def _sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))


def _lagret(c, atr, k):
    r = np.full(len(c), np.nan)
    r[k:] = (c[k:] - c[:-k]) / atr[k:]
    return r


def nn_features(I):
    c, o, h, l, v = I['c'], I['o'], I['h'], I['l'], I['v']
    n = len(c)
    atr = np.maximum(I['atr'], 1e-12)
    rng = np.maximum(h - l, 1e-12)
    vm = pd.Series(v).rolling(20).mean().values
    vs = pd.Series(v).rolling(20).std().values
    am = pd.Series(atr).rolling(50).mean().values
    if I.get('time') is not None:
        t = pd.to_datetime(I['time'])
        hr = (t.dt.hour.values + t.dt.minute.values / 60.0).astype(float)
    else:
        hr = np.zeros(n)
    rsi = I['rsi']
    rsi_d = np.full(n, np.nan)
    rsi_d[3:] = (rsi[3:] - rsi[:-3]) / 20.0
    cols = {
        'ret1': _lagret(c, atr, 1), 'ret3': _lagret(c, atr, 3), 'ret5': _lagret(c, atr, 5),
        'ret10': _lagret(c, atr, 10), 'ret20': _lagret(c, atr, 20), 'ret40': _lagret(c, atr, 40),
        'rsi': (rsi - 50.0) / 25.0, 'rsi_d': rsi_d, 'macd_h': I['hist'] / atr,
        'd_ema9': (c - I['ema9']) / atr, 'd_ema21': (c - I['ema21']) / atr,
        'd_ema50': (c - I['ema50']) / atr, 'd_ema200': (c - I['ema200']) / atr,
        'ema_sp': (I['ema9'] - I['ema21']) / atr,
        'adx': (I['adx'] - 20.0) / 15.0, 'di': (I['pdi'] - I['mdi']) / 30.0,
        'bb': (c - I['bbm']) / np.maximum(I['bbu'] - I['bbl'], 1e-12) * 2.0,
        'stk': (I['stk'] - 50.0) / 30.0,
        'body': (c - o) / atr, 'uw': (h - np.maximum(o, c)) / atr, 'lw': (np.minimum(o, c) - l) / atr,
        'cpos': (c - l) / rng - 0.5, 'vol_z': (v - vm) / np.maximum(vs, 1e-9),
        'atr_r': atr / np.maximum(am, 1e-12) - 1.0, 'cmf': I['cmf'],
        'h_sin': np.sin(2 * np.pi * hr / 24.0), 'h_cos': np.cos(2 * np.pi * hr / 24.0),
    }
    X = np.column_stack([cols[k] for k in NN_FEATURES]).astype(float)
    return np.clip(X, -5, 5)


def nn_windows(I, L=24):
    c, h, l = I['c'], I['h'], I['l']
    n = len(c)
    atr = np.maximum(I['atr'], 1e-12)
    r1 = np.r_[np.nan, np.diff(c)] / atr
    rg = (h - l) / atr
    W = np.full((n, 2 * L), np.nan)
    if n > L + 1:
        sv = np.lib.stride_tricks.sliding_window_view
        W[L - 1:, :L] = sv(r1, L)
        W[L - 1:, L:] = sv(rg, L)
    return np.clip(W, -5, 5)


def nn_labels(I, H, thr=0.3):
    c, atr = I['c'], np.maximum(I['atr'], 1e-12)
    n = len(c)
    y = np.full(n, np.nan)
    d = np.full(n, np.nan)
    d[:n - H] = (c[H:] - c[:n - H]) / atr[:n - H]
    y[d > thr] = 1.0
    y[d < -thr] = 0.0
    return y


class _MLP:
    """Перцептрон 2 скрытых слоя, tanh, Adam, ранняя остановка"""

    def __init__(self, seed=0, h1=40, h2=20):
        self.seed, self.h1, self.h2 = seed, h1, h2

    def _init(self, d):
        r = np.random.default_rng(self.seed)
        g = lambda a, b: r.normal(0, np.sqrt(2.0 / (a + b)), (a, b))
        self.P = [g(d, self.h1), np.zeros(self.h1), g(self.h1, self.h2), np.zeros(self.h2), g(self.h2, 1), np.zeros(1)]

    def _fwd(self, X, P=None):
        P = P or self.P
        a1 = np.tanh(X @ P[0] + P[1])
        a2 = np.tanh(a1 @ P[2] + P[3])
        return a1, a2, (a2 @ P[4] + P[5]).ravel()

    def fit(self, X, y, epochs=45, lr=3e-3, l2=1e-3, bs=96):
        sw = _cw(y)
        self.mu, self.sd = X.mean(0), X.std(0) + 1e-9
        Z = (X - self.mu) / self.sd
        self._init(Z.shape[1])
        n = len(Z)
        nv = max(30, int(n * 0.15))
        Zt, yt, Zv, yv = Z[:-nv], y[:-nv], Z[-nv:], y[-nv:]
        wt, wv = sw[:-nv], sw[-nv:]
        m = [np.zeros_like(p) for p in self.P]
        s = [np.zeros_like(p) for p in self.P]
        best, best_p, bad, step = 1e9, [p.copy() for p in self.P], 0, 0
        rng = np.random.default_rng(self.seed + 1)
        for ep in range(epochs):
            idx = rng.permutation(len(Zt))
            for i in range(0, len(idx), bs):
                b = idx[i:i + bs]
                xb, yb = Zt[b], yt[b]
                a1, a2, z = self._fwd(xb)
                dz = ((_sigmoid(z) - yb) * wt[b] / len(b))[:, None]
                g4, g5 = a2.T @ dz, dz.sum(0)
                d2 = (dz @ self.P[4].T) * (1 - a2 ** 2)
                g2, g3 = a1.T @ d2, d2.sum(0)
                d1 = (d2 @ self.P[2].T) * (1 - a1 ** 2)
                g0, g1 = xb.T @ d1, d1.sum(0)
                G = [g0 + l2 * self.P[0], g1, g2 + l2 * self.P[2], g3, g4 + l2 * self.P[4], g5]
                step += 1
                for k in range(6):
                    m[k] = 0.9 * m[k] + 0.1 * G[k]
                    s[k] = 0.999 * s[k] + 0.001 * G[k] ** 2
                    self.P[k] -= lr * (m[k] / (1 - 0.9 ** step)) / (np.sqrt(s[k] / (1 - 0.999 ** step)) + 1e-8)
            _, _, zv = self._fwd(Zv)
            p = np.clip(_sigmoid(zv), 1e-6, 1 - 1e-6)
            loss = float(-np.mean(wv * (yv * np.log(p) + (1 - yv) * np.log(1 - p))))
            if loss < best - 1e-4:
                best, best_p, bad = loss, [q.copy() for q in self.P], 0
            else:
                bad += 1
                if bad >= 6:
                    break
        self.P = best_p
        return self

    def score(self, X):
        return self._fwd((X - self.mu) / self.sd)[2]


class _ELM:
    """Экстремальная машина обучения: случайный скрытый слой + ридж-регрессия"""

    def __init__(self, seed=0, hidden=220, lam=3.0):
        self.seed, self.H, self.lam = seed, hidden, lam

    def _h(self, Z):
        return np.tanh(Z @ self.W + self.b)

    def fit(self, X, y):
        self.mu, self.sd = X.mean(0), X.std(0) + 1e-9
        Z = (X - self.mu) / self.sd
        r = np.random.default_rng(self.seed)
        self.W = r.normal(0, 1.0 / np.sqrt(Z.shape[1]), (Z.shape[1], self.H))
        self.b = r.normal(0, 0.5, self.H)
        Hm = self._h(Z)
        t = 2.0 * y - 1.0
        sw = _cw(y)
        self.beta = np.linalg.solve((Hm * sw[:, None]).T @ Hm + self.lam * np.eye(self.H), (Hm * sw[:, None]).T @ t)
        return self

    def score(self, X):
        return self._h((X - self.mu) / self.sd) @ self.beta * 2.0


class _ESN:
    """Эхо-сеть (reservoir computing): рекуррентная память с обучаемым только выходным слоем"""

    def __init__(self, seed=0, n=160, leak=0.35, rho=0.92, lam=5.0):
        r = np.random.default_rng(seed)
        self.n, self.leak, self.lam = n, leak, lam
        self.Win = r.uniform(-0.6, 0.6, (n, 4))
        W = r.normal(0, 1, (n, n)) * (r.random((n, n)) < 0.10)
        ev = np.max(np.abs(np.linalg.eigvals(W))) or 1.0
        self.W = W * (rho / ev)

    @staticmethod
    def inputs(I):
        c, atr = I['c'], np.maximum(I['atr'], 1e-12)
        o, h, l, v = I['o'], I['h'], I['l'], I['v']
        r1 = np.r_[0.0, np.diff(c)] / atr
        vs = pd.Series(v)
        vz = ((vs - vs.rolling(20).mean()) / vs.rolling(20).std().clip(lower=1e-9)).fillna(0).values
        U = np.column_stack([np.clip(r1, -4, 4) / 2, np.clip((h - l) / atr, 0, 5) / 2.5 - 0.5,
                             np.clip((c - o) / atr, -4, 4) / 2, np.clip(vz, -3, 3) / 3])
        return np.nan_to_num(U)

    def states(self, U):
        x = np.zeros(self.n)
        out = np.empty((len(U), self.n))
        a = self.leak
        for t in range(len(U)):
            x = (1 - a) * x + a * np.tanh(self.Win @ U[t] + self.W @ x)
            out[t] = x
        return out

    def fit(self, S, y):
        self.mu, self.sd = S.mean(0), S.std(0) + 1e-9
        Z = (S - self.mu) / self.sd
        t = 2.0 * y - 1.0
        sw = _cw(y)
        self.beta = np.linalg.solve((Z * sw[:, None]).T @ Z + self.lam * np.eye(self.n), (Z * sw[:, None]).T @ t)
        return self

    def score(self, S):
        return ((S - self.mu) / self.sd) @ self.beta * 2.0


def _cw(y):
    """Веса объектов, выравнивающие классы: прогноз «вверх/вниз» не зависит от перекоса выборки"""
    pf = float(np.clip(np.mean(y > 0.5), 0.05, 0.95))
    return np.where(y > 0.5, 0.5 / pf, 0.5 / (1 - pf))


def _bal_acc(pred, truth):
    """Сбалансированная точность: константный прогноз всегда даёт 0.5, перекос выборки не помогает"""
    pos, neg = truth, ~truth
    if pos.sum() < 8 or neg.sum() < 8:
        return 0.5
    return float((pred[pos].mean() + (~pred[neg]).mean()) / 2.0)


def _platt(s, y):
    """Калибровка выхода сети в вероятность: p = sigmoid(a·s + b), классы выровнены по весу"""
    a, b = 1.0, 0.0
    cw = _cw(y)
    for _ in range(40):
        p = _sigmoid(a * s + b)
        w = np.maximum(p * (1 - p), 1e-6) * cw
        g = np.array([((p - y) * cw * s).sum(), ((p - y) * cw).sum()]) + np.array([1e-3 * (a - 1), 0])
        Hm = np.array([[(w * s * s).sum() + 1e-3, (w * s).sum()], [(w * s).sum(), w.sum() + 1e-3]])
        try:
            step = np.linalg.solve(Hm, g)
        except Exception:
            break
        a, b = a - step[0], b - step[1]
        if np.abs(step).max() < 1e-6:
            break
    return float(np.clip(a, -6, 6)), float(np.clip(b, -3, 3))


def _logreg(Z, y, l2=5.0, iters=12):
    """Логистическая регрессия-«объяснитель»: какие признаки толкают прогноз вверх или вниз"""
    n, d = Z.shape
    A = np.c_[Z, np.ones(n)]
    cw = _cw(y)
    w = np.zeros(d + 1)
    R = l2 * np.eye(d + 1)
    R[-1, -1] = 0
    for _ in range(iters):
        p = _sigmoid(A @ w)
        Wd = np.maximum(p * (1 - p), 1e-6) * cw
        g = A.T @ ((p - y) * cw) + R @ w
        Hm = (A * Wd[:, None]).T @ A + R + 1e-6 * np.eye(d + 1)
        w -= np.linalg.solve(Hm, g)
    return w[:-1], w[-1]


class NNManager:
    """Комплекс нейросетей: обучение в фоне, прогноз по последней закрытой свече, объяснение решения"""

    def __init__(self):
        self.enabled = False
        self.models = {}
        self.last = {}
        self._busy = {}
        self._fail = {}
        self._sem = threading.Semaphore(1)
        self.lock = threading.Lock()

    # ---------- обучение ----------
    def status(self, key):
        if key in self._busy:
            return 'training'
        if key in self.models:
            return 'ready'
        if self._fail.get(key, 0) > time.time():
            return 'insufficient'
        return 'none'

    def needs_training(self, key):
        if key in self._busy or self._fail.get(key, 0) > time.time():
            return False
        m = self.models.get(key)
        return m is None or time.time() - m['ts'] > 2700

    def train_async(self, key, df):
        if key in self._busy:
            return
        self._busy[key] = time.time()
        threading.Thread(target=self._train_job, args=(key, df.copy()), daemon=True).start()

    def _train_job(self, key, df):
        try:
            with self._sem:
                self._train(key, df)
        except Exception as e:
            logger.error(f'NN {key}: {e}')
            self._fail[key] = time.time() + 600
        finally:
            self._busy.pop(key, None)

    def _train(self, key, df):
        sym, tf = key
        H = NN_HORIZON.get(tf, 5)
        I = compute_indicators(df.iloc[:-1].reset_index(drop=True))
        F, Wm = nn_features(I), nn_windows(I)
        esn = _ESN(seed=11)
        S = esn.states(_ESN.inputs(I))
        y = nn_labels(I, H)
        valid = ~np.isnan(F).any(1) & ~np.isnan(Wm).any(1) & ~np.isnan(y)
        valid[:60] = False
        idx = np.where(valid)[0]
        if len(idx) < 700:
            self._fail[key] = time.time() + 900
            return
        cut = int(len(idx) * 0.65)
        tr, va = idx[:cut - H], idx[cut:]
        mats = {'mlp_f': F, 'mlp_w': Wm, 'esn': S, 'elm': F}
        makers = {'mlp_f': lambda: _MLP(seed=1), 'mlp_w': lambda: _MLP(seed=2, h1=48, h2=24),
                  'esn': lambda: esn, 'elm': lambda: _ELM(seed=5)}
        nets, wacc, wsum = {}, 0.0, 0.0
        yv = y[va] > 0.5
        for name, _lbl in NN_NETS:
            X = mats[name]
            net = makers[name]().fit(X[tr], y[tr])
            center = float(np.median(net.score(X[tr])))          # нулевая точка: «нейтрально» = медиана обучения
            sv = net.score(X[va]) - center
            acc = _bal_acc(sv > 0, yv)                           # честная оценка на проверочной выборке «вперёд»
            a, b = _platt(sv, y[va])
            net = makers[name]().fit(X[idx], y[idx])             # дообучение на всей истории
            center = float(np.median(net.score(X[idx])))
            thr = 0.5 + 1.3 * math.sqrt(0.25 / max(len(va), 1))   # порог значимости (≈90%): отсекает удачу
            nets[name] = {'obj': net, 'cal': (a, b), 'center': center, 'acc': acc, 'n_val': int(len(va)),
                          'active': acc >= thr}
            if nets[name]['active']:
                wacc += acc * (acc - 0.5)
                wsum += acc - 0.5
        Z = (F[idx] - F[idx].mean(0)) / (F[idx].std(0) + 1e-9)
        sw, _sb = _logreg(Z, y[idx])
        self.models[key] = {'nets': nets, 'ts': time.time(), 'H': H, 'esn': esn,
                            'surr': (F[idx].mean(0), F[idx].std(0) + 1e-9, sw),
                            'acc': wacc / wsum if wsum > 0 else 0.5}
        logger.info(f'NN {sym} {tf}: ' + ', '.join(f"{k}={v['acc']:.3f}" for k, v in nets.items()))

    # ---------- прогноз ----------
    def predict(self, sym, tf, I):
        m = self.models.get((sym, tf))
        if m is None:
            return None
        F, Wm = nn_features(I)[-1:], nn_windows(I)[-1:]
        if np.isnan(F).any() or np.isnan(Wm).any():
            return None
        S = m['esn'].states(_ESN.inputs(I))[-1:]
        mats = {'mlp_f': F, 'mlp_w': Wm, 'esn': S, 'elm': F}
        votes = []
        for name, label in NN_NETS:
            nt = m['nets'][name]
            a, b = nt['cal']
            p = float(_sigmoid(a * (nt['obj'].score(mats[name])[0] - nt['center']) + b))
            votes.append({'name': name, 'label': label, 'p': p, 'acc': nt['acc'], 'active': nt['active']})
        act = [v for v in votes if v['active']]
        res = {'nets': votes, 'H': m['H'], 'ts': m['ts'], 'acc': m['acc'], 'n_active': len(act)}
        if len(act) < 2:
            res.update(state='no_edge', dir=0, p=0.5, conf=0.0, agree=0, drivers=[])
        else:
            w = np.array([v['acc'] - 0.5 for v in act])
            z = float((w * np.array([math.log(max(min(v['p'], 0.999), 0.001) / (1 - max(min(v['p'], 0.999), 0.001))) for v in act])).sum() / w.sum())
            p = float(_sigmoid(z))
            d = 1 if p >= 0.5 else -1
            mu, sd, sw = m['surr']
            z0 = (F[0] - mu) / sd
            contrib = sw * z0
            order = np.argsort(-contrib * d)
            drivers = []
            seen = set()
            for i in order:
                nm = NN_FEATURES[i]
                if contrib[i] * d <= 0.05 or len(drivers) >= 3:
                    break
                if nm in ('h_sin', 'h_cos') and 'time' in seen:
                    continue
                seen.add('time' if nm in ('h_sin', 'h_cos') else nm)
                drivers.append(NN_DESC[nm](float(F[0][i])))
            res.update(state='ok', dir=d, p=p, conf=abs(p - 0.5) * 2, drivers=drivers,
                       agree=sum(1 for v in act if (v['p'] >= 0.5) == (d > 0)))
        res['at'] = time.time()
        self.last[(sym, tf)] = res
        return res

    def module_signal(self, sym, tf, I):
        """Голос комплекса сетей для движка анализа"""
        if not self.enabled:
            return None
        pr = self.predict(sym, tf, I)
        if not pr or pr['state'] != 'ok' or pr['conf'] < 0.08:
            return None
        if pr['agree'] < max(2, math.ceil(0.6 * pr['n_active'])):
            return None
        s = min(0.45 + pr['conf'] * 1.1, 0.92)
        return _sig(pr['dir'], s, f"Нейросети: {'вверх' if pr['dir'] > 0 else 'вниз'} {max(pr['p'], 1 - pr['p']) * 100:.0f}% "
                                  f"({pr['agree']}/{pr['n_active']} сетей)")


# ============================================================
# ОБЛАЧНЫЕ НЕЙРОСЕТИ (бесплатные, без API-ключа)
# ============================================================
AI_SYSTEM_PROMPT = (
    'You are an ensemble of professional short-term trading neural networks. '
    'You receive a compact snapshot of a financial instrument. Analyze it statistically '
    '(momentum, trend, volatility, positioning within range) and predict the direction '
    'of the next move. Answer ONLY with a single compact JSON object, no markdown: '
    '{"direction": "up"|"down"|"neutral", "confidence": 0.0..1.0, '
    '"reasons": ["short reason 1", "short reason 2"]}. Reasons must be in Russian.')


def _post_json(url, payload, timeout, headers=None):
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=data, method='POST',
                                 headers={'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0',
                                          **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def _parse_ai_json(text):
    """Достаёт JSON-вердикт из ответа сети (стойко к лишнему тексту вокруг)."""
    if not text:
        return None
    t = text.strip()
    if t.startswith('```'):
        t = t.strip('`').lstrip('json').strip()
    s, e = t.find('{'), t.rfind('}')
    if s < 0 or e <= s:
        return None
    try:
        d = json.loads(t[s:e + 1])
    except Exception:
        return None
    dr = str(d.get('direction', '')).lower()
    if dr not in ('up', 'down', 'neutral', 'long', 'short'):
        return None
    try:
        conf = float(d.get('confidence', 0.5))
    except Exception:
        conf = 0.5
    conf = min(0.98, max(0.05, conf if conf <= 1.0 else conf / 100.0))
    if dr in ('up', 'long'):
        dirn = 1
    elif dr in ('down', 'short'):
        dirn = -1
    else:
        dirn, conf = 0, 0.0
    reasons = [str(x)[:160] for x in (d.get('reasons') or []) if str(x).strip()][:4]
    return {'dir': dirn, 'conf': conf, 'reasons': reasons}


def build_market_snapshot(sym, tf, df, ctx=None):
    """Компактный снимок рынка (текст) — именно он отправляется в нейросети."""
    d = df.iloc[:-1].reset_index(drop=True) if len(df) > CONFIG['ai_snapshot_bars'] + 1 else df
    if len(d) > CONFIG['ai_snapshot_bars'] + 1:
        d = d.iloc[-(CONFIG['ai_snapshot_bars'] + 1):].reset_index(drop=True)
    I = compute_indicators(d)
    c = I['c']
    price = _num(ctx.get('mid'), c[-1]) or c[-1] if ctx else c[-1]
    n = min(20, len(c) - 1)
    chg = (c[-1] / c[-1 - n] - 1.0) * 100 if len(c) > n else 0.0
    rsi = _num(I['rsi'][-1], 50.0)
    macd, sig, hist = _macd(c)
    k, dv = _stoch(I['h'], I['l'], c)
    atr = _num(I['atr'][-1], 0.0)
    adx = _num(I['adx'][-1], 0.0)
    plus_di, minus_di = _num(I['pdi'][-1], 0.0), _num(I['mdi'][-1], 0.0)
    up, midb, lo = _bbands(c)
    bb_pos = (c[-1] - lo[-1]) / max(up[-1] - lo[-1], 1e-12)
    v = I['v']
    v_avg = float(np.mean(v[-20:])) if len(v) >= 20 else float(np.mean(v))
    v_last = float(np.mean(v[-3:])) if len(v) >= 3 else v_avg
    st = market_structure(I)
    res_hi = max([p for _, p in st['ph'][-3:]], default=float(np.max(I['h'][-40:])))
    sup_lo = min([p for _, p in st['pl'][-3:]], default=float(np.min(I['l'][-40:])))
    if ctx and ctx.get('htf_df') is not None:
        htf = htf_trend(ctx['htf_df'])
        htf_txt = {1: 'up', -1: 'down'}.get(htf['dir'], 'flat') + f" (adx {htf['adx']:.0f})"
    else:
        htf_txt = 'unknown'
    ses = session_info(sym, ctx.get('utc') if ctx else None)
    ema20, ema50 = _ema(c, 20), _ema(c, 50)
    lines = [
        f'Instrument {sym}, timeframe {tf}, utc {datetime.now(timezone.utc).strftime("%H:%M")}, session: {ses.get("name", "—")}.',
        f'Close {price:.6g}; change last {n} bars {chg:+.2f}%.',
        f'EMA20 {ema20[-1]:.6g} ({"above" if price > ema20[-1] else "below"}), '
        f'EMA50 {ema50[-1]:.6g} ({"above" if price > ema50[-1] else "below"}).',
        f'RSI14 {rsi:.1f}; MACD hist {hist[-1]:+.6g} ({"rising" if len(hist) > 1 and hist[-1] >= hist[-2] else "falling"}).',
        f'Stoch K {k[-1]:.1f} / D {dv[-1]:.1f}; ADX {adx:.1f}, +DI {plus_di:.1f}, -DI {minus_di:.1f}.',
        f'ATR {atr:.6g}; Bollinger position {bb_pos * 100:.0f}% of band width.',
        f'Volume: last 3 bars avg {v_last:.4g} vs 20-bar avg {v_avg:.4g} ({"above" if v_last > v_avg else "below"}).',
        f'Recent resistance {res_hi:.6g}; recent support {sup_lo:.6g}.',
        f'Higher timeframe trend: {htf_txt}.',
    ]
    return '\n'.join(lines)


class CloudAIManager:
    """Ансамбль облачных нейросетей-LLM. Pollinations — бесплатно и без API-ключа;
    OpenRouter (:free модели) — бесплатно при наличии бесплатного ключа."""

    def __init__(self):
        self.last = {}
        self.lock = threading.Lock()

    def nets(self):
        out = list(CLOUD_NETS)
        ork = CONFIG.get('openrouter_key')
        if ork:
            for i, m in enumerate(CONFIG.get('openrouter_models', [])):
                out.append({'id': f'or_{i}', 'label': 'OR ' + m.split('/')[-1].replace(':free', ''),
                            'endpoint': 'openrouter', 'model': m, 'seed': 11 + i * 7, 'w': 1.0})
        return out

    def _query_one(self, net, snapshot, deadline=None):
        prompt = snapshot
        if net['endpoint'] == 'pollinations':
            payload = {'model': net['model'], 'seed': net['seed'], 'temperature': 0.4,
                       'messages': [{'role': 'system', 'content': AI_SYSTEM_PROMPT},
                                    {'role': 'user', 'content': prompt}]}
            url = 'https://text.pollinations.ai/openai'
            hdr = {'Authorization': f'Bearer {CONFIG["pollinations_key"]}'} if CONFIG.get('pollinations_key') else None
        else:
            payload = {'model': net['model'], 'temperature': 0.4,
                       'messages': [{'role': 'system', 'content': AI_SYSTEM_PROMPT},
                                    {'role': 'user', 'content': prompt}]}
            url = 'https://openrouter.ai/api/v1/chat/completions'
            hdr = {'Authorization': f'Bearer {CONFIG["openrouter_key"]}'}
        last_err = None
        for attempt in range(max(1, CONFIG.get('ai_retries', 2))):
            if deadline is not None and time.time() > deadline:
                break
            try:
                d = _post_json(url, payload, CONFIG.get('ai_timeout', 30), hdr)
                txt = d['choices'][0]['message'].get('content') or ''
                verdict = _parse_ai_json(txt)
                if verdict is None:
                    last_err = 'bad format'
                else:
                    return verdict
            except urllib.error.HTTPError as e:
                last_err = f'HTTP {e.code}'
                if e.code in (401, 403):
                    break
            except Exception as e:
                last_err = str(e)[:60]
            # бесплатный шлюз без ключа жёстко лимитирует частоту — ждём подольше
            pause = (6.0 + attempt * 6.0) if last_err and '402' in str(last_err) else (1.5 + attempt * 2.0)
            if deadline is not None and time.time() + pause > deadline:
                break
            time.sleep(pause)
        raise RuntimeError(last_err or 'no answer')

    def analyze(self, sym, tf, snapshot):
        """Опрос всех доступных сетей → список голосов. Бесплатный шлюз без ключа
        лимитирует частоту, поэтому его сети опрашиваются по очереди; опциональные
        провайдеры с ключом — параллельно."""
        nets = self.nets()
        votes, errors = [], []
        deadline = time.time() + CONFIG.get('ai_deadline', 110)

        def run(n):
            try:
                v = self._query_one(n, snapshot, deadline)
                votes.append({'id': n['id'], 'label': n['label'], 'w': n['w'], 'dir': v['dir'],
                              'conf': v['conf'], 'reasons': v['reasons'], 'kind': 'cloud'})
            except Exception as e:
                errors.append(f"{n['label']}: {e}")

        par = [n for n in nets if n['endpoint'] != 'pollinations']
        seq = [n for n in nets if n['endpoint'] == 'pollinations']
        if par:
            with ThreadPoolExecutor(max_workers=min(4, len(par))) as ex:
                list(ex.map(run, par))
        for i, n in enumerate(seq):
            if time.time() > deadline:
                errors.append(f"{n['label']}: превышен бюджет времени")
                continue
            run(n)
            if i < len(seq) - 1 and time.time() + 2.5 < deadline:
                time.sleep(2.5)
        res = {'nets': votes, 'errors': errors, 'at': time.time()}
        with self.lock:
            self.last[(sym, tf)] = res
        return res


def aggregate_ai_votes(votes, local=None):
    """Голоса сетей → итоговый вердикт ↑/↓ (логит-взвешенное голосование).
    local — агрегат локального комплекса (dict) или список голосов отдельных сетей (list)."""
    all_votes = list(votes)
    if isinstance(local, dict) and local.get('state') == 'ok' and local.get('n_active', 0) >= 2:
        all_votes.append({'id': 'local', 'label': f"Локальные сети ({local['agree']}/{local['n_active']})",
                          'w': 1.1, 'dir': local['dir'], 'conf': min(0.9, 0.3 + local['conf'] * 2.0),
                          'reasons': list(local.get('drivers') or []), 'kind': 'local'})
    elif isinstance(local, list):
        all_votes.extend(local)
    active = [v for v in all_votes if v['dir'] != 0]
    if len(active) < CONFIG.get('ai_votes_min', 2):
        return {'dir': 0, 'conf': 0.0, 'grade': '-', 'votes': all_votes,
                'up': sum(1 for v in active if v['dir'] > 0),
                'down': sum(1 for v in active if v['dir'] < 0),
                'state': 'no_quorum' if all_votes else 'empty'}
    z = 0.0
    wtot = 0.0
    for v in active:
        w = v['w'] * (0.4 + 0.6 * v['conf'])
        p = min(0.97, max(0.03, 0.5 + 0.5 * v['conf'])) if v['dir'] > 0 else min(0.97, max(0.03, 0.5 - 0.5 * v['conf']))
        z += w * math.log(p / (1 - p))
        wtot += w
    p_up = 1.0 / (1.0 + math.exp(-z / max(wtot, 1e-9)))
    d = 1 if p_up >= 0.5 else -1
    agree = sum(1 for v in active if v['dir'] == d)
    conf = abs(p_up - 0.5) * 2.0
    conf *= 0.75 + 0.25 * agree / len(active)
    conf = float(min(0.95, max(0.0, conf)))
    state = 'ok' if conf >= CONFIG['min_confidence'] * 0.9 and agree >= max(1, math.ceil(0.5 * len(active))) else 'neutral'
    return {'dir': d if state == 'ok' else (d if conf > 0.05 else 0), 'conf': conf, 'p_up': p_up,
            'grade': QuantumEngine._grade(conf), 'votes': all_votes, 'up': sum(1 for v in active if v['dir'] > 0),
            'down': sum(1 for v in active if v['dir'] < 0), 'agree': agree, 'state': state}


class AIWorker(QThread):
    """Режим «ЧИСТЫЙ ИИ»: снимок рынка → нейросети → сигнал ↑/↓."""
    done = pyqtSignal(str, str, object)

    def __init__(self, feed, nn, cloud, sym, tf):
        super().__init__()
        self.feed, self.nn, self.cloud = feed, nn, cloud
        self.sym, self.tf = sym, tf

    def run(self):
        out = {'ok': False}
        try:
            self.feed.select(self.sym)
            tk = self.feed.tick(self.sym)
            df = self.feed.rates(self.sym, self.tf, CONFIG['bars'] + 1)
            if df is None or len(df) < CONFIG['min_bars'] + 1:
                out['nodata'] = True
                self.done.emit(self.sym, self.tf, out)
                return
            mid = (tk[0] + tk[1]) / 2 if tk else None
            ctx = {'mid': mid, 'htf_df': self.feed.rates(self.sym, HTF_MAP.get(self.tf, 'H1'), 320),
                   'utc': datetime.now(timezone.utc)}
            snapshot = build_market_snapshot(self.sym, self.tf, df, ctx)
            key = (self.sym, self.tf)
            local = None
            try:
                I = compute_indicators(df.iloc[:-1].reset_index(drop=True))
                if self.nn.needs_training(key):
                    ndf = self.feed.rates(self.sym, self.tf, CONFIG['train_bars'])
                    if ndf is not None and len(ndf) > 900:
                        self.nn.train_async(key, ndf)
                pr = self.nn.predict(self.sym, self.tf, I)
                if pr:
                    self.nn.last[key] = pr
                pr = self.nn.last.get(key)
                if pr and pr.get('state') == 'ok':
                    local = []
                    for nt in pr.get('nets') or []:
                        if nt.get('active'):
                            local.append({'id': f"loc_{nt['name']}", 'label': nt['label'], 'w': 0.8,
                                          'dir': 1 if nt['p'] >= 0.5 else -1,
                                          'conf': max(0.05, min(0.9, abs(nt['p'] - 0.5) * 2)),
                                          'reasons': [], 'kind': 'local'})
            except Exception as e:
                logger.debug(f'ai local nn: {e}')
            ai = self.cloud.analyze(self.sym, self.tf, snapshot)
            verdict = aggregate_ai_votes(ai['nets'], local)
            out.update(ok=True, ai=ai, verdict=verdict, res=self._result(verdict, price=mid or 0.0,
                       digits=self.feed.digits(self.sym), bar_time=int(epoch_seconds(df['time'])[-2])))
        except Exception as e:
            logger.error(f'ИИ-анализ: {e}')
            out['error'] = str(e)[:200]
        self.done.emit(self.sym, self.tf, out)

    def _result(self, verdict, price, digits, bar_time):
        d = verdict['dir']
        conf = verdict['conf']
        reasons = []
        for v in verdict['votes']:
            if v['dir'] == d and v['dir'] != 0:
                arrow = '▲' if d > 0 else '▼'
                reasons.append(f"{v['label']}: {arrow} {max(v['conf'], 0.05) * 100:.0f}%"
                               + (f" — {v['reasons'][0]}" if v['reasons'] else ''))
        reasons = reasons[:5] or ['Сети не дали направленных голосов']
        notes = []
        if verdict.get('state') == 'no_quorum':
            notes.append('мало голосов сетей для входа')
        if verdict.get('up') and verdict.get('down') and d != 0:
            notes.append(f"расклад сетей: {'▲' if d > 0 else '▼'}{verdict['up'] if d > 0 else verdict['down']} / "
                         f"{'▼' if d > 0 else '▲'}{verdict['down'] if d > 0 else verdict['up']}")
        signal = 'NEUTRAL'
        if d != 0 and verdict['state'] == 'ok':
            signal = 'BUY' if d > 0 else 'SELL'
        return {
            'signal': signal, 'strength': conf, 'confidence': conf, 'grade': verdict['grade'],
            'reasons': reasons, 'notes': notes, 'price': price, 'strategy': '🧠 AI Neural Ensemble',
            'regime': {'label': 'AI', 'name': 'AI'},
            'session': {'name': '—', 'emoji': '', 'quality': 1.0, 'open': True},
            'mtf': None, 'ml': {'state': 'off'}, 'lean': {'dir': d, 'pct': conf},
            'aligned': [v['label'] for v in verdict['votes'] if v['dir'] == d and d != 0],
            'against': [v['label'] for v in verdict['votes'] if v['dir'] == -d],
            'weights': {}, 'bar_time': bar_time, 'block': None,
            'vote_summary': {'buy_ratio': verdict.get('up', 0), 'sell_ratio': verdict.get('down', 0),
                             'total_votes': len(verdict['votes']), 'active_strategies': []},
            'plan': None, 'modules_total': 0, 'digits': digits, 'ai': True,
        }


def next_market_open(utc=None):
    """Ближайшее открытие рынка (воскресенье 17:00 по Нью-Йорку) в UTC"""
    utc = _as_utc(utc)
    ny = _local('America/New_York', utc)
    days = (6 - ny.weekday()) % 7
    d = ny.date() + timedelta(days=days)
    t = _local_to_utc('America/New_York', d.year, d.month, d.day, 17)
    if t <= utc:
        t += timedelta(days=7)
    return t


class AnalysisWorker(QThread):
    manual_done = pyqtSignal(str, str, object)
    tick = pyqtSignal(str, float, float)
    result = pyqtSignal(str, str, object)
    note = pyqtSignal(str)

    def __init__(self, feed, engine, tracker, ml, watch):
        super().__init__()
        self.feed, self.engine, self.tracker, self.ml = feed, engine, tracker, ml
        self.watch = list(watch)
        self.priority = set()
        self._seed_sem = threading.Semaphore(1)
        self._lock = threading.Lock()
        self.focus = ('', 'M1')
        self.force = set()
        self._stop = False
        self.last_bar = {}
        self.last_live = {}
        self.htf_cache = {}
        self.seeded = set()
        self._rr = 0
        self._last_resolve = 0.0
        self.intel = MarketIntel()
        self.auto = True
        self.manual_req = None
        self.nn = None

    def set_focus(self, symbol, tf):
        with self._lock:
            self.focus = (symbol, tf)
            self.force.add((symbol, tf))

    def set_watch(self, symbols, priority=()):
        with self._lock:
            self.watch = list(symbols)
            self.priority = set(priority)

    def _seed_job(self, sym, tf, tdf):
        with self._seed_sem:                      # прогрев весов — строго по одному, не нагружая процессор
            self.tracker.seed_from_history(self.engine, sym, tf, tdf)

    def stop(self):
        self._stop = True

    def run(self):
        while not self._stop:
            try:
                self._cycle()
            except Exception as e:
                logger.error(f'worker: {e}')
            self.msleep(int(CONFIG['worker_sleep'] * 1000))

    def set_auto(self, on):
        with self._lock:
            self.auto = bool(on)
            self.force.add(self.focus) if on and self.focus[0] else None

    def request_manual(self, sym, tf):
        with self._lock:
            self.manual_req = (sym, tf)

    def _tick_only(self, sym):
        try:
            self.feed.select(sym)
            tk = self.feed.tick(sym)
            if tk:
                self.tick.emit(sym, tk[0], tk[1])
        except Exception:
            pass

    def _manual(self, sym, tf, is_open):
        """Ручной анализ: полная проверка по кнопке + подтверждение со старших таймфреймов и нейросетей"""
        out = {'ok': False, 'closed': not is_open}
        try:
            if is_open:
                self.feed.select(sym)
                tk = self.feed.tick(sym)
                if tk:
                    self.tick.emit(sym, tk[0], tk[1])
                df = self.feed.rates(sym, tf, CONFIG['bars'] + 1)
                if df is None or len(df) < CONFIG['min_bars'] + 1:
                    out['nodata'] = True
                else:
                    mid = (tk[0] + tk[1]) / 2 if tk else None
                    spread = max(0.0, tk[1] - tk[0]) if tk else 0.0
                    key = (sym, tf)
                    if self.nn is not None and self.nn.enabled and self.nn.needs_training(key):
                        ndf = self.feed.rates(sym, tf, CONFIG['train_bars'])
                        if ndf is not None and len(ndf) > 900:
                            self.nn.train_async(key, ndf)
                    ctx = {'mid': mid, 'spread': spread, 'htf_df': self._htf(sym, HTF_MAP.get(tf, 'H1')),
                           'utc': datetime.now(timezone.utc), 'live': False}
                    res = self.engine.analyze(sym, tf, df, ctx)
                    if res is not None:
                        res['digits'] = self.feed.digits(sym)
                    mtf = []
                    order = ['M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1']
                    if tf in order:
                        for t2 in order[order.index(tf) + 1: order.index(tf) + 3]:
                            d2 = self.feed.rates(sym, t2, CONFIG['bars'] + 1)
                            if d2 is None or len(d2) < CONFIG['min_bars'] + 1:
                                continue
                            c2 = dict(ctx, htf_df=self._htf(sym, HTF_MAP.get(t2, 'D1')))
                            r2 = self.engine.analyze(sym, t2, d2, c2)
                            if r2:
                                mtf.append((t2, r2['lean']['dir'], r2['lean']['pct'], r2['signal']))
                    nn_res = self.nn.last.get(key) if (self.nn is not None and self.nn.enabled) else None
                    nn_state = self.nn.status(key) if (self.nn is not None and self.nn.enabled) else 'off'
                    out.update(ok=res is not None, res=res, mtf=mtf, nn=nn_res, nn_state=nn_state)
        except Exception as e:
            logger.error(f'ручной анализ: {e}')
        self.manual_done.emit(sym, tf, out)

    def _cycle(self):
        with self._lock:
            sym, tf = self.focus
            req, self.manual_req = self.manual_req, None
            auto = self.auto
            wl = list(self.watch)
        is_open = market_open()
        if req:
            self._manual(req[0], req[1], is_open)
        try:
            self.intel.step(self.feed, list(dict.fromkeys(([sym] if sym else []) + wl)), self.feed.digits)
        except Exception as e:
            logger.debug(f'intel: {e}')
        if not is_open:
            self.msleep(1500)                # рынок закрыт: анализ и сканирование не нужны
            return
        targets = []
        if sym:
            if auto:
                targets.append((sym, tf, True))
            else:
                self._tick_only(sym)
        if auto and CONFIG['scan_background']:
            with self._lock:
                rest = [s for s in self.watch if s != sym]
                prio = [s for s in rest if s in self.priority]
            pool = rest + prio                     # избранные пары проверяются вдвое чаще
            for _ in range(min(CONFIG['scan_per_cycle'], len(pool))):
                self._rr = (self._rr + 1) % len(pool)
                targets.append((pool[self._rr], tf, False))
        for s, t, is_focus in targets:
            if self._stop:
                return
            try:
                self._process(s, t, is_focus)
            except Exception as e:
                logger.error(f'Цикл {s}: {e}')
        if time.time() - self._last_resolve > 20:
            self._last_resolve = time.time()
            self.tracker.resolve_pending(self.feed)

    def _htf(self, sym, htf):
        key = (sym, htf)
        c = self.htf_cache.get(key)
        if c and time.time() - c[0] < 60:
            return c[1]
        df = self.feed.rates(sym, htf, 320)
        self.htf_cache[key] = (time.time(), df)
        return df

    def _process(self, sym, tf, is_focus):
        self.feed.select(sym)
        tk = self.feed.tick(sym)
        if tk:
            self.tick.emit(sym, tk[0], tk[1])
        head = self.feed.rates(sym, tf, 3)
        if head is None or len(head) < 3:
            self.result.emit(sym, tf, {'nodata': True})
            return
        closed_time = int(epoch_seconds(head['time'])[-2])
        key = (sym, tf)
        with self._lock:
            forced = key in self.force
            self.force.discard(key)
        live = False
        if not forced and self.last_bar.get(key) == closed_time:
            if time.time() - self.last_live.get(key, 0) < CONFIG['intrabar_scan_seconds']:
                return
            live = True
        df = self.feed.rates(sym, tf, CONFIG['bars'] + 1)
        if df is None or len(df) < CONFIG['min_bars'] + 1:
            self.result.emit(sym, tf, {'nodata': True})
            return
        if live:
            self.last_live[key] = time.time()
        else:
            self.last_bar[key] = closed_time
            self.last_live[key] = time.time()

        # обучение ML и «прогрев» весов по истории — в фоне
        try:
            if self.ml is not None and (is_focus or sym in self.priority) and self.ml.needs_training(key):
                tdf = self.feed.rates(sym, tf, CONFIG['train_bars'])
                if tdf is not None and len(tdf) > 900:
                    self.ml.submit(key, tdf)
                    if key not in self.seeded:
                        self.seeded.add(key)
                        threading.Thread(target=self._seed_job, args=(sym, tf, tdf.copy()), daemon=True).start()
        except Exception as e:
            logger.debug(f'ml submit: {e}')

        try:
            if self.nn is not None and self.nn.enabled and (is_focus or sym in self.priority) and self.nn.needs_training(key):
                ndf = self.feed.rates(sym, tf, CONFIG['train_bars'])
                if ndf is not None and len(ndf) > 900:
                    self.nn.train_async(key, ndf)
        except Exception as e:
            logger.debug(f'nn train: {e}')

        spread = 0.0
        mid = None
        if tk:
            spread = max(0.0, tk[1] - tk[0])
            mid = (tk[0] + tk[1]) / 2
        ctx = {'mid': mid, 'spread': spread, 'htf_df': self._htf(sym, HTF_MAP.get(tf, 'H1')),
               'utc': datetime.now(timezone.utc), 'live': live}
        res = self.engine.analyze(sym, tf, df, ctx)
        if res is not None:
            res['digits'] = self.feed.digits(sym)
        self.result.emit(sym, tf, res if res is not None else {'nodata': True})


# ============================================================
# ИНТЕРФЕЙС — QUANTUM EDGE TERMINAL
# Профессиональный торговый терминал: тёмная «графитовая» тема,
# моноширинные цифры, векторная отрисовка (кольцо уверенности,
# лестница сделки, живой график, карта консенсуса модулей).
# Вся логика (движок, поток, сигналы) осталась без изменений.
# ============================================================
import re
import html as _html

# ---------- дизайн-токены ----------
C = {
    'bg0': '#05070B', 'bg1': '#090D14', 'bg2': '#0E141F', 'bg3': '#141C2A',
    'line': '#18222F', 'line2': '#26354A',
    'tx': '#E7EEF8', 'tx2': '#8E9CB2', 'tx3': '#5A6A82',
    'buy': '#19E39A', 'sell': '#FF4D6A', 'gold': '#F2C14E',
    'cyan': '#22D3EE', 'acc2': '#5EEAD4', 'violet': '#8B7CFF', 'warn': '#FFA94D',
    'ov': '#FFFFFF', 'on_acc': '#05070B', 'on_col': '#05070B',
    'win_a': '#08101A', 'win_b': '#05070B', 'win_c': '#07101A',
}

UI_FAMILIES = ['Segoe UI Variable Text', 'Segoe UI', 'Inter', 'SF Pro Text', 'Helvetica Neue', 'Arial']
MONO_FAMILIES = ['Cascadia Mono', 'Consolas', 'JetBrains Mono', 'SF Mono', 'DejaVu Sans Mono', 'Courier New']
MONO_CSS = ','.join(f"'{f}'" for f in MONO_FAMILIES) + ',monospace'


def _theme(**kw):
    t = dict(C)
    t.update(kw)
    return t


THEMES = {
    'quantum': dict(name='Квант', sub='графит · циан', tokens=dict(C)),
    'midnight': dict(name='Полночь', sub='тёмно-синяя', tokens=_theme(
        bg0='#040A1C', bg1='#071229', bg2='#0B1A38', bg3='#112548', line='#14284F', line2='#23427F',
        tx='#E8F1FF', tx2='#90A9D4', tx3='#5873A3', buy='#22E0A5', sell='#FF5A78', gold='#F4C95D',
        cyan='#4DA8FF', acc2='#7DD3FC', violet='#9B8CFF', warn='#FFAE57', ov='#FFFFFF',
        on_acc='#031026', on_col='#03102A', win_a='#0B2358', win_b='#050D24', win_c='#030814')),
    'sky': dict(name='Небо', sub='светло-синяя', tokens=_theme(
        bg0='#E4EEFF', bg1='#EFF5FF', bg2='#FFFFFF', bg3='#DCE9FB', line='#CFDDF2', line2='#AEC5E8',
        tx='#0C1A33', tx2='#44597E', tx3='#7587AB', buy='#0A9D6B', sell='#DC2F4B', gold='#B7791F',
        cyan='#1F6FEB', acc2='#4DA3FF', violet='#6B5BE6', warn='#D9730D', ov='#1B3A78',
        on_acc='#FFFFFF', on_col='#FFFFFF', win_a='#F6FAFF', win_b='#DDEBFF', win_c='#C3D9F8')),
    'emerald': dict(name='Изумруд', sub='глубокий зелёный', tokens=_theme(
        bg0='#03100C', bg1='#071A13', bg2='#0B241A', bg3='#103123', line='#143327', line2='#23553F',
        tx='#E6F7EF', tx2='#8CB5A2', tx3='#56806C', buy='#4ADE80', sell='#FB7185', gold='#E9C46A',
        cyan='#2DD4BF', acc2='#86EFAC', violet='#A78BFA', warn='#FBBF24', ov='#FFFFFF',
        on_acc='#03140E', on_col='#03140E', win_a='#0B3B2B', win_b='#04140E', win_c='#020A07')),
    'amethyst': dict(name='Аметист', sub='королевский фиолетовый', tokens=_theme(
        bg0='#0A0716', bg1='#110B24', bg2='#181033', bg3='#21174A', line='#271C52', line2='#43318A',
        tx='#EFEAFF', tx2='#A296CF', tx3='#6C5F9E', buy='#34D399', sell='#FB6F92', gold='#F5C451',
        cyan='#A78BFA', acc2='#C4B5FD', violet='#F0ABFC', warn='#FDBA74', ov='#FFFFFF',
        on_acc='#0B0718', on_col='#0B0718', win_a='#2A1259', win_b='#0C0820', win_c='#070412')),
    'gold': dict(name='Чёрное золото', sub='премиум', tokens=_theme(
        bg0='#080604', bg1='#0F0C08', bg2='#17120B', bg3='#211A10', line='#2A2216', line2='#4A3B20',
        tx='#F4ECDD', tx2='#B3A68C', tx3='#7A6E58', buy='#3DDC97', sell='#FF5C6C', gold='#F0C25A',
        cyan='#E7B84B', acc2='#F7DC8C', violet='#C9A7FF', warn='#FF9F43', ov='#FFFFFF',
        on_acc='#120D05', on_col='#120D05', win_a='#2B1F0A', win_b='#0B0804', win_c='#050403')),
    'titan': dict(name='Титан', sub='стальной минимализм', tokens=_theme(
        bg0='#07090C', bg1='#0D1015', bg2='#141920', bg3='#1C232C', line='#222A35', line2='#3A4656',
        tx='#EEF2F7', tx2='#9AA7B8', tx3='#647184', buy='#2EE6A6', sell='#FF5D73', gold='#E6C77A',
        cyan='#B8C4D6', acc2='#E2E8F0', violet='#93A4FF', warn='#F5A65B', ov='#FFFFFF',
        on_acc='#07090C', on_col='#07090C', win_a='#1B222C', win_b='#0A0D11', win_c='#06080A')),
    'sunset': dict(name='Закат', sub='слива и янтарь', tokens=_theme(
        bg0='#0D0614', bg1='#150A1E', bg2='#1F0F2B', bg3='#2B1639', line='#33193F', line2='#5B2D6E',
        tx='#FBEAF2', tx2='#C79BB5', tx3='#8E6482', buy='#3DDC97', sell='#FF4D6D', gold='#FFC857',
        cyan='#FF8A5B', acc2='#FFB38A', violet='#C77DFF', warn='#FFD166', ov='#FFFFFF',
        on_acc='#1A0A12', on_col='#1A0A12', win_a='#3B0F3F', win_b='#14081C', win_c='#3A1022')),
}
THEME_ORDER = ['quantum', 'midnight', 'sky', 'emerald', 'amethyst', 'gold', 'titan', 'sunset']


def apply_theme_tokens(key):
    """Меняет палитру «на месте»: все виджеты, рисующие через C[...], подхватывают её при перерисовке"""
    t = THEMES.get(key) or THEMES['quantum']
    C.update(t['tokens'])


def _rgb(hexc):
    return int(hexc[1:3], 16), int(hexc[3:5], 16), int(hexc[5:7], 16)


def rgba(hexc, a):
    r, g, b = _rgb(hexc)
    return f'rgba({r},{g},{b},{a})'


def qc(hexc, a=1.0):
    c = QColor(hexc)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def ui_font(px, weight=QFont.DemiBold, spacing=0.0):
    f = QFont()
    f.setFamilies(UI_FAMILIES)
    f.setPixelSize(int(px))
    f.setWeight(int(weight))
    if spacing:
        f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    return f


def mono_font(px, bold=True):
    f = QFont()
    f.setFamilies(MONO_FAMILIES)
    f.setStyleHint(QFont.Monospace)
    f.setPixelSize(int(px))
    f.setWeight(QFont.Bold if bold else QFont.Normal)
    return f


def sp(text, color=None, bold=False, mono=False, size=None):
    st = []
    if color:
        st.append(f'color:{color}')
    if bold:
        st.append('font-weight:700')
    if mono:
        st.append(f'font-family:{MONO_CSS}')
    if size:
        st.append(f'font-size:{size}px')
    return f'<span style="{";".join(st)}">{text}</span>'


def esc(x):
    return _html.escape(str(x), quote=False)


def caption(text, color=None, px=11):
    l = QLabel(text)
    l.setFont(ui_font(px, QFont.DemiBold, 1.6))
    l.setStyleSheet(f'color: {color or C["tx3"]};')
    return l


def mono_label(text='', px=14, color=None, bold=True):
    l = QLabel(text)
    l.setFont(mono_font(px, bold))
    l.setStyleSheet(f'color: {color or C["tx"]};')
    return l


def hline():
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f'background: {C["line"]}; border: none;')
    return f


def vline(h=None):
    f = QFrame()
    f.setFixedWidth(1)
    if h:
        f.setFixedHeight(h)
    f.setStyleSheet(f'background: {C["line"]}; border: none;')
    return f


def pip_size(digits):
    return 10 ** -(digits - 1) if digits in (3, 5) else 10 ** -digits


def grade_color(grade):
    return {'A+': C['gold'], 'A': C['cyan'], 'B': C['tx2'], 'ЗАПРЕТ': C['warn']}.get(grade, C['tx3'])


def make_card(title, right=None, margins=(16, 12, 16, 14), spacing=10):
    f = QFrame()
    f.setObjectName('card')
    lay = QVBoxLayout(f)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    head = QHBoxLayout()
    head.setSpacing(8)
    acc = QLabel()
    acc.setFixedSize(3, 13)
    acc.setStyleSheet(f'background: {C["cyan"]}; border-radius: 1px;')
    head.addWidget(acc)
    head.addWidget(caption(title, C['tx2']))
    head.addStretch()
    if right is not None:
        head.addWidget(right)
    lay.addLayout(head)
    return f, lay


def draw_chip(p, x, y, text, fg, font, h=16, pad=6, bg_a=0.16, align_right=False):
    fm = QFontMetrics(font)
    w = fm.horizontalAdvance(text) + pad * 2
    if align_right:
        x = x - w
    r = QRectF(x, y, w, h)
    p.setPen(Qt.NoPen)
    p.setBrush(qc(fg, bg_a))
    p.drawRoundedRect(r, 4, 4)
    p.setPen(qc(fg))
    p.setFont(font)
    p.drawText(r, Qt.AlignCenter, text)
    return w


# ---------- общие часы анимации (один таймер на всё окно) ----------
class _AnimClock(QObject):
    tick = pyqtSignal(float)
    _inst = None

    @classmethod
    def get(cls):
        if cls._inst is None:
            cls._inst = cls()
        return cls._inst

    def __init__(self):
        super().__init__()
        self.t0 = time.time()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on)
        self.timer.start(33)

    def _on(self):
        self.tick.emit(time.time() - self.t0)


# ============================================================
# ВИДЖЕТЫ
# ============================================================
class BrandMark(QWidget):
    """Логотип — атом в шестиугольнике"""

    def __init__(self):
        super().__init__()
        self.setFixedSize(40, 40)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx = cy = 20.0
        pts = [QPointF(cx + 17 * math.cos(math.radians(60 * i - 30)),
                       cy + 17 * math.sin(math.radians(60 * i - 30))) for i in range(6)]
        g = QLinearGradient(0, 0, 40, 40)
        g.setColorAt(0, qc(C['gold']))
        g.setColorAt(1, qc(C['cyan']))
        p.setPen(QPen(QBrush(g), 1.6))
        p.setBrush(qc(C['bg0'], 0.9))
        p.drawPolygon(QPolygonF(pts))
        for ang in (-30, 30, 90):
            p.save()
            p.translate(cx, cy)
            p.rotate(ang)
            p.setPen(QPen(qc(C['cyan'], 0.85), 1.1))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(0, 0), 11.5, 4.3)
            p.restore()
        p.setPen(Qt.NoPen)
        p.setBrush(qc(C['gold']))
        p.drawEllipse(QPointF(cx, cy), 2.8, 2.8)


class LedDot(QWidget):
    def __init__(self, color=None, size=10, pulse=True):
        super().__init__()
        self.setFixedSize(size + 10, size + 10)
        self.size_ = size
        self.color = color or C['tx3']
        self.pulse = pulse
        self.k = 0.0
        _AnimClock.get().tick.connect(self._on)

    def set_color(self, color):
        self.color = color
        self.update()

    def _on(self, t):
        if self.pulse and self.isVisible():
            self.k = 0.5 + 0.5 * math.sin(t * 3.2)
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        r = self.size_ / 2
        p.setPen(Qt.NoPen)
        p.setBrush(qc(self.color, 0.10 + 0.20 * self.k))
        p.drawEllipse(c, r + 3 + 1.5 * self.k, r + 3 + 1.5 * self.k)
        p.setBrush(qc(self.color))
        p.drawEllipse(c, r - 1, r - 1)


class PriceTicker(QWidget):
    """Крупная живая цена: последние цифры выделены как на профессиональных терминалах"""

    def __init__(self):
        super().__init__()
        self.scale = 1.0
        self.setFixedSize(212, 56)
        self.text = '—'
        self.dir = 0
        self.flash = 0.0
        _AnimClock.get().tick.connect(self._on)

    def set_compact(self, on):
        self.scale = 0.84 if on else 1.0
        self.setFixedSize(int(212 * self.scale), 56)
        self.update()

    def set_price(self, text, direction):
        self.text = text
        if direction:
            self.dir = direction
            self.flash = 1.0
        self.update()

    def set_waiting(self):
        self.text = '…'
        self.dir = 0
        self.flash = 0.0
        self.update()

    def _on(self, t):
        if self.flash > 0:
            self.flash = max(0.0, self.flash - 0.06)
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        col = C['buy'] if self.dir > 0 else C['sell'] if self.dir < 0 else C['tx']
        if self.flash > 0:
            p.setPen(Qt.NoPen)
            p.setBrush(qc(col, 0.16 * self.flash))
            p.drawRoundedRect(QRectF(0, 4, self.width() - 2, self.height() - 8), 8, 8)
        t = self.text
        base = 39
        x = 10.0
        if len(t) >= 5 and t[0].isdigit():
            k = self.scale
            segs = [(t[:-3], 30 * k, QFont.DemiBold, 0.80), (t[-3:-1], 40 * k, QFont.Bold, 1.0),
                    (t[-1:], 24 * k, QFont.DemiBold, 0.85)]
        else:
            segs = [(t, 34 * self.scale, QFont.Bold, 1.0)]
        for s, px, wt, al in segs:
            f = mono_font(px, False)
            f.setWeight(wt)
            p.setFont(f)
            p.setPen(qc(col, al))
            p.drawText(QPointF(x, base), s)
            x += QFontMetrics(f).horizontalAdvance(s)
        if self.dir:
            tri = QPolygonF([QPointF(x + 8, 24), QPointF(x + 18, 24), QPointF(x + 13, 16)]) if self.dir > 0 else \
                QPolygonF([QPointF(x + 8, 20), QPointF(x + 18, 20), QPointF(x + 13, 28)])
            p.setPen(Qt.NoPen)
            p.setBrush(qc(col))
            p.drawPolygon(tri)


class TfBar(QWidget):
    """Сегментный переключатель таймфреймов"""
    currentTextChanged = pyqtSignal(str)

    def __init__(self, items, current=0):
        super().__init__()
        self.setObjectName('tfBar')
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons = []
        for i, t in enumerate(items):
            b = QPushButton(t)
            b.setObjectName('tfBtn')
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.group.addButton(b, i)
            lay.addWidget(b)
            self.buttons.append(b)
        self.buttons[current].setChecked(True)
        self.group.buttonClicked.connect(lambda b: self.currentTextChanged.emit(b.text()))

    def currentText(self):
        b = self.group.checkedButton()
        return b.text() if b else 'M1'

    def set_current(self, text):
        for b in self.buttons:
            if b.text() == text:
                b.setChecked(True)

    def set_compact(self, on):
        w = 30 if on else 34
        for b in self.buttons:
            b.setStyleSheet(f'min-width: {w}px; max-width: {w}px;')


class ConfidenceRing(QWidget):
    """Кольцевой индикатор уверенности с порогами B / A / A+ и радаром ожидания"""
    START, SPAN = 225.0, 270.0

    def __init__(self):
        super().__init__()
        self.setFixedSize(250, 250)
        self.target = 0.0
        self.disp = 0.0
        self.color = C['cyan']
        self.caption_txt = 'ГОТОВНОСТЬ'
        self.scanning = True
        self.badge = None
        self.phase = 0.0
        _AnimClock.get().tick.connect(self._on)

    def set_size(self, s):
        if self.width() != s:
            self.setFixedSize(s, s)

    def set_state(self, value, color, caption_txt, scanning, badge=None):
        self.target = max(0.0, min(1.0, float(value)))
        self.color = color
        self.caption_txt = caption_txt
        self.scanning = scanning
        self.badge = badge
        self.update()

    def _on(self, t):
        self.phase = t
        if not self.isVisible():
            return
        self.disp += (self.target - self.disp) * 0.16
        if abs(self.target - self.disp) < 0.0006:
            self.disp = self.target
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2
        k = min(w, h) / 240.0
        R = min(w, h) / 2 - 24 * k
        inner = R - 22 * k
        rect = QRectF(cx - R, cy - R, 2 * R, 2 * R)
        col = QColor(self.color)

        disc = QRadialGradient(cx, cy, inner)
        disc.setColorAt(0, qc(C['bg3']))
        disc.setColorAt(1, qc(C['bg1']))
        p.setPen(Qt.NoPen)
        p.setBrush(disc)
        p.drawEllipse(QPointF(cx, cy), inner, inner)

        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(qc(C['line2'], 0.55), 1))
        for kk in (0.34, 0.67):
            p.drawEllipse(QPointF(cx, cy), inner * kk, inner * kk)
        p.setPen(QPen(qc(C['line2'], 0.30), 1))
        p.drawLine(QPointF(cx - inner, cy), QPointF(cx + inner, cy))
        p.drawLine(QPointF(cx, cy - inner), QPointF(cx, cy + inner))

        if self.scanning:
            g = QConicalGradient(cx, cy, -(self.phase * 75.0) % 360.0)
            g.setColorAt(0.0, qc(C['cyan'], 0.30))
            g.setColorAt(0.17, qc(C['cyan'], 0.0))
            g.setColorAt(0.99, qc(C['cyan'], 0.0))
            g.setColorAt(1.0, qc(C['cyan'], 0.30))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(g))
            p.drawEllipse(QPointF(cx, cy), inner - 1, inner - 1)
            p.setBrush(Qt.NoBrush)

        p.setPen(QPen(qc(C['line2']), 9 * k, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(rect, int(self.START * 16), int(-self.SPAN * 16))

        if self.disp > 0.003:
            span = int(-self.SPAN * self.disp * 16)
            pulse = 0.5 + 0.5 * math.sin(self.phase * 2.6)
            p.setPen(QPen(qc(col, 0.10 + 0.08 * pulse), 18 * k, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(rect, int(self.START * 16), span)
            p.setPen(QPen(col, 9 * k, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(rect, int(self.START * 16), span)

        lf = ui_font(max(8, 9 * k), QFont.DemiBold)
        for thr, lab in ((CONFIG['min_confidence'], 'B'), (CONFIG['grade_a'], 'A'), (CONFIG['grade_aplus'], 'A+')):
            a = math.radians(self.START - self.SPAN * thr)
            ca, sa = math.cos(a), math.sin(a)
            p.setPen(QPen(qc(C['bg0']), 2.2))
            p.drawLine(QPointF(cx + (R - 7 * k) * ca, cy - (R - 7 * k) * sa),
                       QPointF(cx + (R + 7 * k) * ca, cy - (R + 7 * k) * sa))
            p.setFont(lf)
            p.setPen(qc(C['tx3']))
            tx, ty = cx + (R + 17 * k) * ca, cy - (R + 17 * k) * sa
            p.drawText(QRectF(tx - 14, ty - 8, 28, 16), Qt.AlignCenter, lab)

        pct = int(round(self.disp * 100))
        f1, f2 = mono_font(44 * k), mono_font(18 * k)
        fm1, fm2 = QFontMetrics(f1), QFontMetrics(f2)
        s1 = str(pct)
        total = fm1.horizontalAdvance(s1) + fm2.horizontalAdvance('%') + 2
        x0 = cx - total / 2
        p.setFont(f1)
        p.setPen(qc(col) if self.disp > 0.003 else qc(C['tx2']))
        p.drawText(QPointF(x0, cy + 12 * k), s1)
        p.setFont(f2)
        p.setPen(qc(col, 0.75) if self.disp > 0.003 else qc(C['tx3']))
        p.drawText(QPointF(x0 + fm1.horizontalAdvance(s1) + 2, cy + 12 * k), '%')
        p.setFont(ui_font(10 * k, QFont.DemiBold, 1.4))
        p.setPen(qc(C['tx3']))
        p.drawText(QRectF(cx - 70 * k, cy + 22 * k, 140 * k, 18 * k), Qt.AlignCenter, self.caption_txt)
        if self.badge:
            gc = grade_color(self.badge)
            bf = ui_font(10 * k, QFont.Bold, 0.8)
            bt = self.badge if len(self.badge) > 2 else f'КЛАСС {self.badge}'
            bw = QFontMetrics(bf).horizontalAdvance(bt) + 16 * k
            draw_chip(p, cx - bw / 2, cy - 54 * k, bt, gc, bf, h=18 * k, pad=8 * k, bg_a=0.16)


class PlanLadder(QWidget):
    """Лестница сделки: TP2 / TP1 / вход / SL с зонами прибыли и риска"""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(200, 214)
        self.plan = None
        self.typ = None
        self.digits = 5

    def set_plan(self, plan, typ, digits):
        self.plan = plan or None
        self.typ = typ
        self.digits = digits
        self.update()

    def clear(self):
        self.plan = None
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        w, h = self.width(), self.height()
        top, bottom = 16, h - 60
        ax = 64
        pl = self.plan
        d = self.digits
        pip = pip_size(d)
        names = [('TP2', C['buy']), ('TP1', C['buy']), ('ВХОД', C['gold']), ('SL', C['sell'])]
        if pl:
            prices = [pl['tp2'], pl['tp1'], pl['entry'], pl['sl']]
            hi, lo = max(prices), min(prices)
            span = (hi - lo) or 1e-12
            ys = [top + (hi - v) / span * (bottom - top) for v in prices]
        else:
            prices = [None] * 4
            ys = [top + i * (bottom - top) / 3 for i in range(4)]
        y_tp2, y_tp1, y_en, y_sl = ys

        p.setPen(QPen(qc(C['line2']), 1))
        p.drawLine(QPointF(ax, top - 6), QPointF(ax, bottom + 6))
        if pl:
            gz = QLinearGradient(0, min(y_en, y_tp2), 0, max(y_en, y_tp2))
            gz.setColorAt(0, qc(C['buy'], 0.55 if y_tp2 < y_en else 0.15))
            gz.setColorAt(1, qc(C['buy'], 0.15 if y_tp2 < y_en else 0.55))
            p.setPen(Qt.NoPen)
            p.setBrush(gz)
            p.drawRoundedRect(QRectF(ax - 3.5, min(y_en, y_tp2), 7, abs(y_tp2 - y_en)), 3, 3)
            gr = QLinearGradient(0, min(y_en, y_sl), 0, max(y_en, y_sl))
            gr.setColorAt(0, qc(C['sell'], 0.55 if y_sl < y_en else 0.15))
            gr.setColorAt(1, qc(C['sell'], 0.15 if y_sl < y_en else 0.55))
            p.setBrush(gr)
            p.drawRoundedRect(QRectF(ax - 3.5, min(y_en, y_sl), 7, abs(y_sl - y_en)), 3, 3)

        risk = abs(pl['entry'] - pl['sl']) if pl else 0
        lab_f = ui_font(10, QFont.Bold, 1.2)
        for i, (nm, colr) in enumerate(names):
            y = ys[i]
            dim = pl is None
            c_ = colr if not dim else C['tx3']
            p.setPen(Qt.NoPen)
            p.setBrush(qc(C['bg0']))
            p.drawEllipse(QPointF(ax, y), 7, 7)
            p.setBrush(qc(c_))
            p.drawEllipse(QPointF(ax, y), 4.2, 4.2)
            p.setFont(lab_f)
            p.setPen(qc(c_))
            p.drawText(QRectF(0, y - 9, ax - 14, 18), Qt.AlignRight | Qt.AlignVCenter, nm)
            ptxt = f'{prices[i]:.{d}f}' if pl else '— — — —'
            p.setFont(mono_font(16))
            p.setPen(qc(C['tx']) if pl else qc(C['tx3']))
            p.drawText(QRectF(ax + 16, y - 19, w - ax - 16, 20), Qt.AlignLeft | Qt.AlignVCenter, ptxt)
            sub = ''
            if pl:
                dist = abs(prices[i] - pl['entry'])
                rr = dist / risk if risk else 0
                pips = dist / pip if pip else 0
                if nm == 'ВХОД':
                    sub = 'ТОЧКА ВХОДА'
                elif nm == 'SL':
                    sub = f'−1.0R  ·  {pips:.1f} п.'
                else:
                    sub = f'+{rr:.1f}R  ·  {pips:.1f} п.'
            p.setFont(ui_font(10, QFont.DemiBold, 0.6))
            p.setPen(qc(c_, 0.85) if pl else qc(C['tx3']))
            p.drawText(QRectF(ax + 16, y + 1, w - ax - 16, 16), Qt.AlignLeft | Qt.AlignVCenter, sub)

        fy = h - 38
        p.setPen(QPen(qc(C['line']), 1))
        p.drawLine(QPointF(0, fy), QPointF(w, fy))
        if pl:
            pips = risk / pip if pip else 0
            p.setFont(ui_font(10, QFont.DemiBold, 1.0))
            p.setPen(qc(C['tx3']))
            p.drawText(QRectF(0, fy + 6, w / 2, 14), Qt.AlignLeft | Qt.AlignVCenter, 'РИСК')
            p.setFont(mono_font(13))
            p.setPen(qc(C['sell']))
            p.drawText(QRectF(0, fy + 19, w / 2, 16), Qt.AlignLeft | Qt.AlignVCenter, f'{pips:.1f} п.')
            p.setFont(ui_font(10, QFont.DemiBold, 1.0))
            p.setPen(qc(C['tx3']))
            p.drawText(QRectF(w / 2, fy + 6, w / 2, 14), Qt.AlignRight | Qt.AlignVCenter, 'R : R')
            p.setFont(mono_font(13))
            p.setPen(qc(C['buy']))
            p.drawText(QRectF(w / 2, fy + 19, w / 2, 16), Qt.AlignRight | Qt.AlignVCenter, '1 : 1.5 / 2.5')
        else:
            p.setFont(ui_font(10, QFont.DemiBold, 1.0))
            p.setPen(qc(C['tx3']))
            p.drawText(QRectF(0, fy + 4, w, 32), Qt.AlignCenter | Qt.TextWordWrap, 'ПЛАН ПОЯВИТСЯ ВМЕСТЕ С СИГНАЛОМ')


class TickChart(QWidget):
    """Живой график котировок (окно 3 минуты) с уровнями активного сигнала"""
    WINDOW = 180.0

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(96)
        self.ticks = deque(maxlen=6000)
        self.levels = []
        self.digits = 5
        self._n = 0
        _AnimClock.get().tick.connect(self._on)

    def _on(self, t):
        self._n += 1
        if self._n % 4 == 0 and self.isVisible():
            self.update()

    def reset(self):
        self.ticks.clear()
        self.levels = []
        self.update()

    def set_digits(self, d):
        self.digits = d

    def push(self, price):
        self.ticks.append((time.time(), float(price)))

    def set_levels(self, plan):
        if plan:
            self.levels = [('TP2', plan['tp2'], C['buy']), ('TP1', plan['tp1'], C['buy']),
                           ('ВХОД', plan['entry'], C['gold']), ('SL', plan['sl'], C['sell'])]
        else:
            self.levels = []
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        w, h = self.width(), self.height()
        L, Rm, T, B = 6, 88, 8, 22
        cw, ch = w - L - Rm, h - T - B
        now = time.time()
        t0 = now - self.WINDOW
        pts = [(t, v) for t, v in self.ticks if t >= t0]
        gf = mono_font(10, False)

        # вертикальная сетка по времени
        for k in range(0, 4):
            x = L + cw * (1 - k * 60.0 / self.WINDOW)
            p.setPen(QPen(qc(C['line']), 1, Qt.DotLine))
            p.drawLine(QPointF(x, T), QPointF(x, T + ch))
            p.setFont(gf)
            p.setPen(qc(C['tx3']))
            lbl = 'сейчас' if k == 0 else f'−{k} мин'
            if k == 3:
                p.drawText(QRectF(x, T + ch + 4, 60, 14), Qt.AlignLeft | Qt.AlignVCenter, lbl)
            elif k == 0:
                p.drawText(QRectF(x - 60, T + ch + 4, 60, 14), Qt.AlignRight | Qt.AlignVCenter, lbl)
            else:
                p.drawText(QRectF(x - 30, T + ch + 4, 60, 14), Qt.AlignCenter, lbl)

        if len(pts) < 2:
            for k in range(5):
                y = T + ch * k / 4
                p.setPen(QPen(qc(C['line']), 1))
                p.drawLine(QPointF(L, y), QPointF(L + cw, y))
            p.setFont(ui_font(11, QFont.DemiBold, 1.2))
            p.setPen(qc(C['tx3']))
            p.drawText(QRectF(L, T, cw, ch), Qt.AlignCenter, 'ОЖИДАНИЕ КОТИРОВОК…')
            return

        vals = [v for _, v in pts]
        lo, hi = min(vals), max(vals)
        pip = pip_size(self.digits)
        if hi - lo < pip * 4:
            mid = (hi + lo) / 2
            lo, hi = mid - pip * 2.5, mid + pip * 2.5
        pad = (hi - lo) * 0.16
        lo, hi = lo - pad, hi + pad
        X = lambda t: L + (t - t0) / self.WINDOW * cw
        Y = lambda v: T + (hi - v) / (hi - lo) * ch

        for k in range(5):
            y = T + ch * k / 4
            p.setPen(QPen(qc(C['line']), 1))
            p.drawLine(QPointF(L, y), QPointF(L + cw, y))
            p.setFont(gf)
            p.setPen(qc(C['tx3']))
            p.drawText(QRectF(L + cw + 6, y - 7, Rm - 8, 14), Qt.AlignLeft | Qt.AlignVCenter,
                       f'{hi - (hi - lo) * k / 4:.{self.digits}f}')

        up = vals[-1] >= vals[0]
        lc = C['buy'] if up else C['sell']
        path = QPainterPath()
        path.moveTo(X(pts[0][0]), Y(pts[0][1]))
        for t, v in pts[1:]:
            path.lineTo(X(t), Y(v))
        fill = QPainterPath(path)
        fill.lineTo(X(pts[-1][0]), T + ch)
        fill.lineTo(X(pts[0][0]), T + ch)
        fill.closeSubpath()
        g = QLinearGradient(0, T, 0, T + ch)
        g.setColorAt(0, qc(lc, 0.24))
        g.setColorAt(1, qc(lc, 0.0))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawPath(fill)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(qc(lc, 0.25), 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        p.setPen(QPen(qc(lc), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)

        # уровни сигнала
        lvf = ui_font(10, QFont.Bold, 0.6)
        items = []
        for nm, price, colr in self.levels:
            txt = f'{nm}  {price:.{self.digits}f}'
            if lo <= price <= hi:
                items.append([max(T + 1, Y(price) - 17), price, colr, txt, True])
            elif price > hi:
                items.append([T + 2, price, colr, '▲ ' + txt, False])
            else:
                items.append([T + ch - 17, price, colr, '▼ ' + txt, False])
        items.sort(key=lambda it: it[0])
        maxy = T + ch - 15
        for i in range(1, len(items)):
            if items[i][0] < items[i - 1][0] + 17:
                items[i][0] = items[i - 1][0] + 17
        for i in range(len(items) - 1, -1, -1):
            limit = maxy if i == len(items) - 1 else items[i + 1][0] - 17
            if items[i][0] > limit:
                items[i][0] = limit
        for cy_, price, colr, txt, inside in items:
            if inside:
                ly_ = Y(price)
                p.setPen(QPen(qc(colr, 0.85), 1, Qt.DashLine))
                p.drawLine(QPointF(L, ly_), QPointF(L + cw, ly_))
            draw_chip(p, L + 6, cy_, txt, colr, lvf, h=15)

        # последняя цена
        lx, ly = X(pts[-1][0]), Y(pts[-1][1])
        p.setPen(QPen(qc(lc, 0.6), 1, Qt.DotLine))
        p.drawLine(QPointF(lx, ly), QPointF(L + cw, ly))
        p.setPen(Qt.NoPen)
        p.setBrush(qc(lc, 0.25))
        p.drawEllipse(QPointF(lx, ly), 6, 6)
        p.setBrush(qc(lc))
        p.drawEllipse(QPointF(lx, ly), 3, 3)
        tag = QRectF(L + cw + 4, ly - 9, Rm - 6, 18)
        p.setBrush(qc(lc))
        p.drawRoundedRect(tag, 4, 4)
        p.setFont(mono_font(11))
        p.setPen(qc(C['on_col']))
        p.drawText(tag, Qt.AlignCenter, f'{pts[-1][1]:.{self.digits}f}')


class BiasBar(QWidget):
    """Баланс сил: продажа ←→ покупка"""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(60)
        self.share = 0.5
        self.disp = 0.5
        self.active = False
        _AnimClock.get().tick.connect(self._on)

    def set_data(self, buy, sell):
        tot = buy + sell
        self.active = tot > 0
        self.share = (buy / tot) if tot > 0 else 0.5
        self.update()

    def _on(self, t):
        if abs(self.share - self.disp) > 0.001 and self.isVisible():
            self.disp += (self.share - self.disp) * 0.18
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        w = self.width()
        s = self.disp
        bp = int(round(s * 100)) if self.active else None
        sp_ = (100 - bp) if bp is not None else None
        p.setFont(ui_font(12, QFont.Bold, 1.2))
        p.setPen(qc(C['sell'] if self.active else C['tx3']))
        p.drawText(QRectF(0, 0, w / 2, 18), Qt.AlignLeft | Qt.AlignVCenter, 'ПРОДАЖА')
        p.setPen(qc(C['buy'] if self.active else C['tx3']))
        p.drawText(QRectF(w / 2, 0, w / 2, 18), Qt.AlignRight | Qt.AlignVCenter, 'ПОКУПКА')
        p.setFont(mono_font(20))
        p.setPen(qc(C['sell'] if self.active else C['tx3']))
        p.drawText(QRectF(0, 16, w / 2, 22), Qt.AlignLeft | Qt.AlignVCenter, f'{sp_}%' if self.active else '—')
        p.setPen(qc(C['buy'] if self.active else C['tx3']))
        p.drawText(QRectF(w / 2, 16, w / 2, 22), Qt.AlignRight | Qt.AlignVCenter, f'{bp}%' if self.active else '—')
        y, hh = 49, 6
        if not self.active:
            p.setPen(Qt.NoPen)
            p.setBrush(qc(C['line2']))
            p.drawRoundedRect(QRectF(0, y, w, hh), 3, 3)
            return
        xs = w * (1 - s)
        p.setPen(Qt.NoPen)
        gs = QLinearGradient(0, 0, max(xs, 1), 0)
        gs.setColorAt(0, qc(C['sell'], 0.45))
        gs.setColorAt(1, qc(C['sell']))
        p.setBrush(gs)
        p.drawRoundedRect(QRectF(0, y, max(xs - 1.5, 0), hh), 3, 3)
        gb = QLinearGradient(xs, 0, w, 0)
        gb.setColorAt(0, qc(C['buy']))
        gb.setColorAt(1, qc(C['buy'], 0.45))
        p.setBrush(gb)
        p.drawRoundedRect(QRectF(xs + 1.5, y, max(w - xs - 1.5, 0), hh), 3, 3)
        p.setBrush(qc(C['tx']))
        p.drawRoundedRect(QRectF(xs - 1, y - 3, 2, hh + 6), 1, 1)


class ModuleGrid(QWidget):
    """Карта голосов 15 модулей анализа"""
    COLS, GAP = 4, 6
    ROW_MIN = 22

    def __init__(self):
        super().__init__()
        self.names = list(MODULES.keys())
        self.states = {n: 0 for n in self.names}
        self.weights = {}
        rows = math.ceil(len(self.names) / self.COLS)
        self.setMinimumHeight(rows * self.ROW_MIN + (rows - 1) * self.GAP)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_compact(self, on):
        self.GAP = 4 if on else 6
        self.COLS = 4
        self.update()

    def _row_h(self):
        rows = max(1, math.ceil(len(self.names) / self.COLS))
        return max(float(self.ROW_MIN), (self.height() - (rows - 1) * self.GAP) / rows)

    def set_states(self, states, weights=None):
        self.states = {n: states.get(n, 0) for n in self.names}
        self.weights = weights or {}
        self.update()

    def _hit(self, pos):
        cw = (self.width() - (self.COLS - 1) * self.GAP) / self.COLS
        row_h = self._row_h()
        c = int(pos.x() // (cw + self.GAP))
        r = int(pos.y() // (row_h + self.GAP))
        i = r * self.COLS + c
        return self.names[i] if 0 <= c < self.COLS and 0 <= i < len(self.names) else None

    def event(self, e):
        if e.type() == QEvent.ToolTip:
            n = self._hit(e.pos())
            if n:
                st = self.states.get(n, 0)
                word = 'голосует за ПОКУПКУ' if st > 0 else 'голосует за ПРОДАЖУ' if st < 0 else 'нет сигнала'
                w = self.weights.get(n)
                extra = ''
                if w:
                    extra = (f"\nВес сейчас: {w['w']:.2f}  (режим рынка ×{w['reg']:.2f}, "
                             f"обучение по результатам ×{w['perf']:.2f})")
                QToolTip.showText(e.globalPos(), f'{MODULE_TITLES.get(n, n)}: {word}{extra}', self)
            else:
                QToolTip.hideText()
            return True
        return super().event(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        cw = (self.width() - (self.COLS - 1) * self.GAP) / self.COLS
        row_h = self._row_h()
        f = ui_font(12, QFont.DemiBold)
        fm = QFontMetrics(f)
        for i, n in enumerate(self.names):
            r, c = divmod(i, self.COLS)
            rect = QRectF(c * (cw + self.GAP), r * (row_h + self.GAP), cw, row_h)
            st = self.states.get(n, 0)
            col = C['buy'] if st > 0 else C['sell'] if st < 0 else None
            grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            if col:
                grad.setColorAt(0, qc(col, 0.17))
                grad.setColorAt(1, qc(col, 0.05))
            else:
                grad.setColorAt(0, qc(C['ov'], 0.05))
                grad.setColorAt(1, qc(C['ov'], 0.01))
            p.setPen(QPen(qc(col, 0.45) if col else qc(C['line']), 1))
            p.setBrush(QBrush(grad))
            p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)
            p.setPen(Qt.NoPen)
            p.setBrush(qc(col) if col else qc(C['tx3'], 0.6))
            p.drawEllipse(QPointF(rect.left() + 10, rect.center().y()), 3, 3)
            p.setFont(f)
            p.setPen(qc(C['tx']) if col else qc(C['tx3']))
            txt = fm.elidedText(MODULE_TITLES.get(n, n), Qt.ElideRight, int(cw - 26))
            p.drawText(QRectF(rect.left() + 20, rect.top(), cw - 22, rect.height()), Qt.AlignVCenter | Qt.AlignLeft, txt)
            wd = self.weights.get(n)
            if wd:                                   # тонкая полоса внизу — текущий вес модуля
                frac = max(0.06, min(1.0, wd['w'] / 2.2))
                p.setPen(Qt.NoPen)
                p.setBrush(qc(col, 0.85) if col else qc(C['tx3'], 0.45))
                p.drawRoundedRect(QRectF(rect.left() + 8, rect.bottom() - 4, (cw - 16) * frac, 2), 1, 1)


class MetricBar(QWidget):
    def __init__(self, title):
        super().__init__()
        self.setMinimumHeight(36)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.title, self.text, self.frac, self.color = title, '—', 0.0, C['cyan']

    def set_value(self, text, frac, color):
        self.text, self.frac, self.color = text, max(0.0, min(1.0, frac)), color
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        w, h = self.width(), self.height()
        p.setFont(ui_font(13, QFont.DemiBold))
        p.setPen(qc(C['tx2']))
        p.drawText(QRectF(0, 0, w * 0.6, 22), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(mono_font(14))
        p.setPen(qc(C['tx']))
        p.drawText(QRectF(w * 0.4, 0, w * 0.6, 22), Qt.AlignRight | Qt.AlignVCenter, self.text)
        p.setPen(Qt.NoPen)
        p.setBrush(qc(C['line2'], 0.8))
        p.drawRoundedRect(QRectF(0, h - 13, w, 5), 2, 2)
        if self.frac > 0:
            g = QLinearGradient(0, 0, w, 0)
            g.setColorAt(0, qc(self.color, 0.45))
            g.setColorAt(1, qc(self.color))
            p.setBrush(g)
            p.drawRoundedRect(QRectF(0, h - 13, w * self.frac, 5), 2, 2)


class ContextTile(QFrame):
    def __init__(self, title):
        super().__init__()
        self.setObjectName('tile')
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(2)
        lay.addWidget(caption(title, px=10))
        self.val = QLabel('—')
        self.val.setFont(ui_font(17, QFont.Bold))
        self.val.setStyleSheet(f'color: {C["tx3"]};')
        self.val.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lay.addWidget(self.val)
        self.sub = QLabel('')
        self.sub.setFont(ui_font(11, QFont.Normal))
        self.sub.setStyleSheet(f'color: {C["tx3"]};')
        self.sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lay.addWidget(self.sub)
        self._val_txt, self._sub_txt = '—', ''

    def set(self, value, sub='', color=None):
        self._val_txt, self._sub_txt = value, sub
        self.val.setText(value)
        self.val.setStyleSheet(f'color: {color or C["tx"]};')
        self.sub.setText(sub)
        self._refit()

    def _refit(self):
        """Текст не налезает: шрифт плавно уменьшается, длинный хвост — с «…»"""
        w = max(30, self.width() - 20)
        for lbl, txt, base, bold in ((self.val, self._val_txt, 17, True),
                                     (self.sub, self._sub_txt, 11, False)):
            px = base
            f = ui_font(px, QFont.Bold if bold else QFont.Normal)
            fm = QFontMetrics(f)
            while px > 9 and fm.horizontalAdvance(txt) > w:
                px -= 1
                f = ui_font(px, QFont.Bold if bold else QFont.Normal)
                fm = QFontMetrics(f)
            lbl.setFont(f)
            lbl.setText(fm.elidedText(txt, Qt.ElideRight, w) if fm.horizontalAdvance(txt) > w else txt)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._refit()


class DockButton(QPushButton):
    """Положение окна: левая половина экрана → правая половина → большое окно"""

    def __init__(self):
        super().__init__()
        self.mode = 'left'
        self.setFixedSize(44, 36)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip('Положение окна: левая половина экрана → правая → большое окно')

    def set_mode(self, m):
        self.mode = m
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hv = self.underMouse()
        p.setPen(QPen(qc(C['cyan'], 0.60 if hv else 0.35), 1))
        p.setBrush(qc(C['cyan'], 0.12 if hv else 0.05))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 9, 9)
        sr = QRectF(self.width() / 2 - 11, self.height() / 2 - 7, 22, 14)
        p.setPen(QPen(qc(C['tx2']), 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(sr, 2.5, 2.5)
        half = sr.width() / 2 - 1.5
        fill = {'left': QRectF(sr.left() + 1.5, sr.top() + 1.5, half, sr.height() - 3),
                'right': QRectF(sr.center().x(), sr.top() + 1.5, half, sr.height() - 3),
                'full': sr.adjusted(1.5, 1.5, -1.5, -1.5)}[self.mode]
        p.setPen(Qt.NoPen)
        p.setBrush(qc(C['cyan']))
        p.drawRoundedRect(fill, 1.5, 1.5)


class ThemeTile(QWidget):
    """Плитка темы с живым миниатюрным предпросмотром (градиент, карточка, акценты)"""
    picked = pyqtSignal(str)

    def __init__(self, key, current):
        super().__init__()
        self.key, self.current, self.hover = key, current, False
        self.setFixedSize(176, 82)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)

    def enterEvent(self, e):
        self.hover = True
        self.update()

    def leaveEvent(self, e):
        self.hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.picked.emit(self.key)

    def paintEvent(self, e):
        t = THEMES[self.key]['tokens']
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        w, h = self.width(), self.height()
        r = QRectF(1.5, 1.5, w - 3, h - 3)
        g = QLinearGradient(0, 0, w, h)
        g.setColorAt(0, qc(t['win_a']))
        g.setColorAt(0.55, qc(t['win_b']))
        g.setColorAt(1, qc(t['win_c']))
        edge = t['cyan'] if self.current else (t['tx3'] if self.hover else t['line2'])
        p.setPen(QPen(qc(edge), 2.0 if self.current else 1.2))
        p.setBrush(g)
        p.drawRoundedRect(r, 11, 11)
        card = QRectF(10, 10, w - 20, 30)
        p.setPen(QPen(qc(t['line']), 1))
        p.setBrush(qc(t['bg2'], 0.95))
        p.drawRoundedRect(card, 6, 6)
        p.setPen(Qt.NoPen)
        ag = QLinearGradient(card.left(), 0, card.left() + 60, 0)
        ag.setColorAt(0, qc(t['cyan']))
        ag.setColorAt(1, qc(t['acc2']))
        p.setBrush(ag)
        p.drawRoundedRect(QRectF(card.left() + 8, card.top() + 8, 34, 5), 2.5, 2.5)
        p.setBrush(qc(t['tx3']))
        p.drawRoundedRect(QRectF(card.left() + 8, card.top() + 18, 56, 4), 2, 2)
        for i, col in enumerate((t['buy'], t['sell'])):
            p.setBrush(qc(col))
            p.drawEllipse(QPointF(card.right() - 14 - i * 14, card.center().y()), 4.5, 4.5)
        p.setFont(ui_font(12, QFont.Bold))
        p.setPen(qc(t['tx']))
        p.drawText(QRectF(12, h - 38, w - 24, 18), Qt.AlignLeft | Qt.AlignVCenter, THEMES[self.key]['name'])
        p.setFont(ui_font(10, QFont.Normal))
        p.setPen(qc(t['tx2']))
        p.drawText(QRectF(12, h - 22, w - 24, 14), Qt.AlignLeft | Qt.AlignVCenter, THEMES[self.key]['sub'])
        if self.current:
            p.setPen(Qt.NoPen)
            p.setBrush(qc(t['cyan']))
            p.drawEllipse(QPointF(w - 18, h - 20), 7, 7)
            p.setPen(QPen(qc(t['on_acc']), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline(QPolygonF([QPointF(w - 21.5, h - 20), QPointF(w - 18.5, h - 17), QPointF(w - 14, h - 23)]))


class ThemePicker(QFrame):
    chosen = pyqtSignal(str)

    def __init__(self, parent, current):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName('themePop')
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(10)
        lay.addWidget(caption('ТЕМА ОФОРМЛЕНИЯ', C['tx2']))
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, key in enumerate(THEME_ORDER):
            tile = ThemeTile(key, key == current)
            tile.picked.connect(self._pick)
            grid.addWidget(tile, i // 2, i % 2)
        lay.addLayout(grid)

    def _pick(self, key):
        self.chosen.emit(key)
        self.close()


class ThemeButton(QPushButton):
    """Кнопка в строке состояния: цветная точка текущей темы + название"""

    def __init__(self):
        super().__init__()
        self.label = ''
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(22)
        self.setToolTip('Выбор темы оформления')

    def set_label(self, text):
        self.label = text
        self.setFixedWidth(QFontMetrics(ui_font(11, QFont.DemiBold)).horizontalAdvance(text) + 40)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        hv = self.underMouse()
        p.setPen(QPen(qc(C['cyan'], 0.55 if hv else 0.30), 1))
        p.setBrush(qc(C['cyan'], 0.10 if hv else 0.04))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 7, 7)
        g = QLinearGradient(8, 5, 20, 17)
        g.setColorAt(0, qc(C['cyan']))
        g.setColorAt(1, qc(C['acc2']))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(QPointF(14, self.height() / 2), 5.5, 5.5)
        p.setFont(ui_font(11, QFont.DemiBold))
        p.setPen(qc(C['tx']))
        p.drawText(QRectF(26, 0, self.width() - 30, self.height()), Qt.AlignLeft | Qt.AlignVCenter, self.label)


class PairDelegate(QStyledItemDelegate):
    """Строка списка инструментов с бейджем сигнала («радар»)"""

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), 40)

    def paint(self, p, option, index):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        r = QRectF(option.rect).adjusted(2, 2, -2, -2)
        sel = bool(option.state & QStyle.State_Selected)
        hov = bool(option.state & QStyle.State_MouseOver)
        sym = index.data(Qt.UserRole) or ''
        radar = index.data(Qt.UserRole + 1)
        if sel:
            g = QLinearGradient(r.left(), 0, r.right(), 0)
            g.setColorAt(0, qc(C['cyan'], 0.20))
            g.setColorAt(1, qc(C['cyan'], 0.03))
            p.setPen(QPen(qc(C['cyan'], 0.28), 1))
            p.setBrush(g)
            p.drawRoundedRect(r, 8, 8)
            p.setPen(Qt.NoPen)
            p.setBrush(qc(C['cyan']))
            p.drawRoundedRect(QRectF(r.left(), r.top() + 8, 3, r.height() - 16), 1.5, 1.5)
        elif hov:
            p.setPen(Qt.NoPen)
            p.setBrush(qc(C['ov'], 0.06))
            p.drawRoundedRect(r, 8, 8)
        base, quote, rest = sym[:3], sym[3:6], sym[6:]
        small = r.width() < 150
        x = r.left() + (10 if small else 14)
        f1 = mono_font(13 if small else 14)
        p.setFont(f1)
        p.setPen(qc(C['tx'] if sel else C['tx2']))
        p.drawText(QPointF(x, r.center().y() + 5), base)
        x += QFontMetrics(f1).horizontalAdvance(base)
        f2 = mono_font(13 if small else 14, False)
        p.setFont(f2)
        p.setPen(qc(C['tx3']))
        p.drawText(QPointF(x, r.center().y() + 5), '/')
        x += QFontMetrics(f2).horizontalAdvance('/')
        p.setFont(f1)
        p.setPen(qc(C['tx'] if sel else C['tx2']))
        p.drawText(QPointF(x, r.center().y() + 5), quote)
        x += QFontMetrics(f1).horizontalAdvance(quote)
        if rest:
            f3 = mono_font(10, False)
            p.setFont(f3)
            p.setPen(qc(C['tx3']))
            p.drawText(QPointF(x + 3, r.center().y() + 5), rest)
        if radar:
            col = C['buy'] if radar[0] == 'BUY' else C['sell']
            txt = f"{'▲' if radar[0] == 'BUY' else '▼'} {radar[1]}"
            draw_chip(p, r.right() - 6, r.center().y() - 9, txt, col, ui_font(10 if small else 11, QFont.Bold),
                      h=18, pad=5 if small else 7, bg_a=0.18, align_right=True)
        p.restore()


class FitLabel(QLabel):
    """Крупный заголовок: автоматически уменьшает шрифт, чтобы поместиться по ширине"""

    def __init__(self, text=''):
        super().__init__(text)
        self.base_px, self.min_px = 30, 24
        self.weight, self.spacing = QFont.Bold, 1.0
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def set_heading(self, text, color, px, weight=QFont.Bold, spacing=1.0):
        self.base_px, self.weight, self.spacing = px, weight, spacing
        self.setStyleSheet(f'color: {color};')
        self.setText(text)
        self._fit()

    def _fit(self):
        avail = self.width() - 2
        px = self.base_px
        if avail > 60:
            while px > self.min_px and QFontMetrics(ui_font(px, self.weight, self.spacing)).horizontalAdvance(
                    self.text()) > avail:
                px -= 1
        self.setFont(ui_font(px, self.weight, self.spacing))
        self.setFixedHeight(QFontMetrics(self.font()).height() + 4)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()


# ============================================================
# ГЛАВНЫЙ ДИСПЛЕЙ СИГНАЛА
# ============================================================
class SignalDisplay(QFrame):
    """Главная карточка: кольцо уверенности • вердикт и обоснование • лестница сделки"""

    def __init__(self, signal_manager):
        super().__init__()
        self.setObjectName('hero')
        self.signal_manager = signal_manager
        self.signal_data = None
        self.symbol = ''
        self._build()
        self._style_hero(None)
        self.show_waiting()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_expiry)
        self.timer.start(250)

    def _build(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 22)
        root.setSpacing(24)

        c0 = QVBoxLayout()
        c0.setSpacing(10)
        self.ring = ConfidenceRing()
        c0.addWidget(self.ring, 0, Qt.AlignHCenter)
        self.expiry_label = mono_label('', 13, C['tx3'])
        self.expiry_label.setAlignment(Qt.AlignCenter)
        c0.addWidget(self.expiry_label)
        self.expiry_bar = QProgressBar()
        self.expiry_bar.setRange(0, 1000)
        self.expiry_bar.setTextVisible(False)
        self.expiry_bar.setFixedHeight(4)
        self.expiry_bar.setValue(0)
        c0.addWidget(self.expiry_bar)
        c0.addStretch()
        root.addLayout(c0)

        c1 = QVBoxLayout()
        c1.setSpacing(8)
        self.signal_text = FitLabel('ОЖИДАНИЕ СИГНАЛА')
        c1.addWidget(self.signal_text)
        self.meta_label = mono_label('', 15, C['tx2'], False)
        self.meta_label.setWordWrap(True)
        self.meta_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        c1.addWidget(self.meta_label)
        c1.addSpacing(4)
        c1.addWidget(hline())
        c1.addSpacing(2)
        self.body_caption = caption('ОБОСНОВАНИЕ')
        c1.addWidget(self.body_caption)
        self.reasons_text = QLabel()
        self.reasons_text.setTextFormat(Qt.RichText)
        self.reasons_text.setWordWrap(True)
        self.reasons_text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.reasons_text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        c1.addWidget(self.reasons_text, 1)
        self.notes_label = QLabel()
        self.notes_label.setTextFormat(Qt.RichText)
        self.notes_label.setWordWrap(True)
        self.notes_label.setMaximumHeight(44)
        self.notes_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        c1.addWidget(self.notes_label)
        root.addLayout(c1, 1)

    # ---------- оформление ----------
    def _style_hero(self, color):
        if color:
            r, g, b = _rgb(color)
            self.setStyleSheet(
                "QFrame#hero { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,"
                f"stop:0 rgba({r},{g},{b},0.13), stop:0.42 {C['bg2']}, stop:1 {C['bg1']});"
                f"border: 1px solid rgba({r},{g},{b},0.60); border-radius: 14px; }}")
        else:
            self.setStyleSheet(
                "QFrame#hero { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,"
                f"stop:0 {C['bg2']}, stop:1 {C['bg1']}); border: 1px solid {C['line']}; border-radius: 14px; }}")

    def _set_headline(self, text, color, px=44):
        self.signal_text.set_heading(text, color, px, QFont.Black if px > 30 else QFont.Bold, 1.0)

    def _set_badge(self, grade):
        self.ring.badge = grade if grade and grade != '-' else None
        self.ring.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = self.width()
        self.ring.set_size(250 if w >= 980 else 230 if w >= 840 else 200)

    def _set_expiry(self, text, frac, color):
        self.expiry_label.setText(text)
        self.expiry_label.setStyleSheet(f'color: {color};')
        self.expiry_bar.setValue(int(max(0.0, min(1.0, frac)) * 1000))
        self.expiry_bar.setStyleSheet(
            f'QProgressBar {{ background: {rgba(C["ov"], 0.10)}; border: none; border-radius: 2px; }}'
            f'QProgressBar::chunk {{ background: {color}; border-radius: 2px; }}')

    @staticmethod
    def _plain(title, lines):
        out = [f'<div style="font-size:18px;color:{C["tx"]};font-weight:600">{title}</div>']
        for ln in lines:
            out.append(f'<div style="font-size:15px;margin-top:8px">{ln}</div>')
        return ''.join(out)

    # ---------- состояния ----------
    def show_waiting(self):
        self.signal_data = None
        self._style_hero(None)
        self._set_badge(None)
        self.notes_label.setText('')
        self._set_expiry('', 0, C['tx3'])

    def check_expiry(self):
        if not self.signal_data:
            return
        remaining = (self.signal_data['expiry'] - datetime.now()).total_seconds()
        if remaining <= 0:
            self.signal_data = None
            self.show_waiting()
            self.ring.set_state(0, C['cyan'], 'ГОТОВНОСТЬ', True)
            self._set_headline('ПОИСК НОВОГО СИГНАЛА', C['warn'], 28)
            self.meta_label.setText('Сигнал истёк · идёт поиск нового входа')
            self.body_caption.setText('ДИАГНОСТИКА')
            self.reasons_text.setText(self._plain('Сигнал истёк', [sp('Система анализирует рынок…', C['tx3'])]))
            return
        total = max(1.0, (self.signal_data['expiry'] - self.signal_data['timestamp']).total_seconds())
        frac = remaining / total
        col = C['buy'] if frac > 0.5 else C['warn'] if frac > 0.25 else C['sell']
        m, s = divmod(int(remaining), 60)
        self._set_expiry(f'АКТУАЛЕН ЕЩЁ  {m:02d}:{s:02d}', frac, col)

    def show_active(self, data, bid=0.0):
        self.signal_data = data
        typ, strength, grade = data['type'], data['strength'], data.get('grade', 'B')
        digits = data.get('digits', 5)
        color = C['buy'] if typ == 'BUY' else C['sell']
        self._style_hero(color)
        self.ring.set_state(strength, color, 'УВЕРЕННОСТЬ', False)
        self._set_headline(('▲  ПОКУПКА' if typ == 'BUY' else '▼  ПРОДАЖА'), color, 46)
        self._set_badge(grade)
        self.meta_label.setText(f"{data['symbol']}  ·  {data['tf']}  ·  {data['timestamp_str']}  ·  вход {data['price']:.{digits}f}")
        self.body_caption.setText('ОБОСНОВАНИЕ СИГНАЛА')
        rows = []
        for i, r in enumerate(data['reasons'][:5], 1):
            rows.append(
                f'<tr><td style="padding:5px 14px 5px 0;color:{color}">{sp(f"{i:02d}", color, True, True, 15)}</td>'
                f'<td style="padding:5px 0;color:{C["tx"]};font-size:17px">{esc(r)}</td></tr>')
        self.reasons_text.setText(f'<table cellspacing="0" cellpadding="0">{"".join(rows)}</table>')
        notes = data.get('notes') or []
        if notes:
            parts = []
            for n in notes:
                good = 'подтверждает' in n
                parts.append(sp('● ' + esc(n), C['buy'] if good else C['warn'], False, False, 14))
            self.notes_label.setText('&nbsp;&nbsp;&nbsp;'.join(parts))
        else:
            self.notes_label.setText('')
        self.check_expiry()

    def show_neutral(self, symbol, res, bid=0.0, tf=''):
        self.show_waiting()
        digits = res.get('digits', 5)
        lean = res.get('lean', {'dir': 0, 'pct': 0})
        pct = int(min(lean['pct'] * 100, 100))
        ring_col = C['buy'] if lean['dir'] > 0 else C['sell'] if lean['dir'] < 0 else C['cyan']
        self.ring.set_state(min(lean['pct'], 1.0), ring_col, 'ГОТОВНОСТЬ', True)
        self._set_headline('ОЖИДАНИЕ СИГНАЛА', C['tx2'], 30)
        price = res.get('price') or bid
        self.meta_label.setText(f"{symbol}  ·  {tf}" + (f"  ·  {price:.{digits}f}" if price else ''))
        self.body_caption.setText('ДИАГНОСТИКА РЫНКА')
        lines = []
        if lean['dir'] != 0 and pct >= 25:
            sc = C['buy'] if lean['dir'] > 0 else C['sell']
            name = 'ПОКУПКА' if lean['dir'] > 0 else 'ПРОДАЖА'
            lines.append(f'Наклон рынка: {sp(("▲ " if lean["dir"] > 0 else "▼ ") + name, sc, True)}'
                         f'  {sp(f"{pct}%", sc, True, True)}'
                         f'  {sp("/ порог " + str(int(CONFIG["min_confidence"] * 100)) + "%", C["tx3"])}')
        if res.get('block'):
            lines.append(sp('■ ФИЛЬТР: ' + esc(res['block']), C['warn'], True))
        for r in res.get('reasons', [])[:3]:
            lines.append(sp('· ' + esc(r), C['tx2']))
        if not lines:
            lines.append(sp('Система анализирует рынок…', C['tx3']))
        self.reasons_text.setText(self._plain('Идёт анализ', lines))

    def show_verdict(self, symbol, tf, res):
        """Итог ручного анализа, когда сигнал не дотянул до порога входа или заблокирован фильтром"""
        self.signal_data = None
        self.show_waiting()
        lean = res.get('lean') or {'dir': 0, 'pct': 0.0}
        d, pct = lean['dir'], lean['pct']
        block = res.get('block')
        now = datetime.now().strftime('%H:%M:%S')
        self.meta_label.setText(f'{symbol}  ·  {tf}  ·  {now}  ·  ручной анализ')
        self.body_caption.setText('ОБОСНОВАНИЕ')
        if d == 0:
            self.ring.set_state(0, C['cyan'], 'УВЕРЕННОСТЬ', False)
            self._set_headline('НЕТ НАПРАВЛЕНИЯ', C['tx2'], 30)
            self.reasons_text.setText(self._plain('Системы не нашли подтверждений',
                                                  [sp('Дождитесь формирования свечи или выберите другой таймфрейм.', C['tx3'])]))
            return
        color = C['buy'] if d > 0 else C['sell']
        self.ring.set_state(min(pct, 1.0), color, 'УВЕРЕННОСТЬ', False)
        if block:
            self._set_headline('ВХОД НЕ РЕКОМЕНДУЕТСЯ', C['warn'], 28)
            self._set_badge('ЗАПРЕТ')
        else:
            self._set_headline(('▲  ВВЕРХ' if d > 0 else '▼  ВНИЗ'), color, 42)
            self._set_badge('СЛАБЫЙ')
        rows = []
        for i, r in enumerate((res.get('reasons') or [])[:5], 1):
            rows.append(f'<tr><td style="padding:5px 14px 5px 0">{sp(f"{i:02d}", color, True, True, 15)}</td>'
                        f'<td style="padding:5px 0;color:{C["tx"]};font-size:17px">{esc(r)}</td></tr>')
        self.reasons_text.setText(f'<table cellspacing="0" cellpadding="0">{"".join(rows)}</table>')
        if block:
            self.notes_label.setText(sp('■ ' + esc(block) + f" · перевес {'вверх' if d > 0 else 'вниз'} {pct * 100:.0f}%", C['warn'], True, False, 14))
        else:
            thr = CONFIG['min_confidence'] * 100
            self.notes_label.setText(sp(f"● уверенность {pct * 100:.0f}% ниже порога входа {thr:.0f}% — вход по этому сигналу рискованный", C['warn'], False, False, 14))

    def show_message(self, symbol, title, body):
        self.show_waiting()
        self.ring.set_state(0, C['cyan'], 'ГОТОВНОСТЬ', True)
        self._set_headline('ОЖИДАНИЕ СИГНАЛА', C['tx2'], 30)
        self.meta_label.setText(symbol)
        self.body_caption.setText('СОСТОЯНИЕ')
        self.reasons_text.setText(self._plain(title, [sp(body, C['tx2'])]))


# ============================================================
# ГЛОБАЛЬНАЯ ТЕМА (QSS)
# ============================================================
_QSS = """
QMainWindow { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 @win_a, stop:0.55 @win_b, stop:1 @win_c); }
QWidget#root { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 @win_a, stop:0.55 @win_b, stop:1 @win_c); }
QWidget { color: @tx; }
QLabel { background: transparent; }
QToolTip { background: @bg3; color: @tx; border: 1px solid @line2; padding: 6px 8px; }

QFrame#card { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 @bg2/0.93, stop:1 @bg1/0.93);
    border: 1px solid @line; border-radius: 12px; }
QFrame#topbar { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 @bg2/0.94, stop:1 @bg1/0.94);
    border: 1px solid @line; border-radius: 12px; }
QFrame#tile { background: @ov/0.035; border: 1px solid @line; border-radius: 9px; }
QFrame#pill { background: @ov/0.04; border: 1px solid @line; border-radius: 9px; }
QFrame#themePop { background: @bg1; border: 1px solid @line2; border-radius: 14px; }

QLineEdit { background: @bg0/0.6; color: @tx; border: 1px solid @line; border-radius: 8px; padding: 9px 12px;
    selection-background-color: @cyan/0.35; font-size: 13px; }
QLineEdit:focus { border: 1px solid @cyan; }
QDoubleSpinBox, QSpinBox { background: @bg0/0.6; color: @tx; border: 1px solid @line; border-radius: 8px;
    padding: 6px 8px; font-size: 13px; selection-background-color: @cyan/0.35; }
QDoubleSpinBox:focus, QSpinBox:focus { border: 1px solid @cyan; }
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button, QSpinBox::up-button, QSpinBox::down-button { width: 0; border: none; }

QListWidget { background: transparent; border: none; outline: none; }
QListWidget::item { border: none; }

QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; }
QScrollBar::handle:vertical { background: @line2; border-radius: 3px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: @tx3; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 8px; margin: 2px; }
QScrollBar::handle:horizontal { background: @line2; border-radius: 3px; min-width: 28px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QWidget#tfBar, QWidget#segBar { background: @bg0/0.55; border: 1px solid @line; border-radius: 9px; }
QPushButton#tfBtn { background: transparent; color: @tx2; border: none; border-radius: 6px;
    font-weight: 700; font-size: 12px; min-width: 34px; max-width: 34px; min-height: 26px; max-height: 26px; }
QPushButton#tfBtn:hover { color: @tx; background: @ov/0.07; }
QPushButton#tfBtn:checked { color: @on_acc; background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 @cyan, stop:1 @acc2); }
QPushButton#segBtn { background: transparent; color: @tx2; border: none; border-radius: 7px;
    font-weight: 700; font-size: 13px; min-height: 30px; max-height: 30px; padding: 0 10px; }
QPushButton#segBtn:hover { color: @tx; background: @ov/0.07; }
QPushButton#segBtn:checked { color: @on_acc; background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 @cyan, stop:1 @acc2); }

QPushButton#chip { background: @ov/0.04; color: @tx2; border: 1px solid @line; border-radius: 7px;
    padding: 8px 5px; font-weight: 700; font-size: 12px; }
QPushButton#chip:hover { color: @cyan; border-color: @cyan/0.55; background: @cyan/0.08; }
QPushButton#chip:pressed { background: @cyan/0.16; }
QPushButton#primary { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 @cyan, stop:1 @acc2); color: @on_acc;
    border: none; border-radius: 10px; padding: 0 24px; font-weight: 800; font-size: 14px; }
QPushButton#primary:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 @acc2, stop:1 @cyan); }
QPushButton#primary:disabled { background: @line2; color: @tx3; }
QPushButton#action { background: @cyan/0.12; color: @cyan; border: 1px solid @cyan/0.5; border-radius: 8px;
    padding: 9px 14px; font-weight: 700; font-size: 13px; }
QPushButton#action:hover { background: @cyan/0.22; }

QProgressBar { background: @ov/0.08; border: none; border-radius: 2px; }
QProgressBar::chunk { background: @cyan; border-radius: 2px; }

QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QWidget#rightPane { background: transparent; }
QWidget#sidePanel { background: transparent; }

QStatusBar { background: @bg0/0.7; color: @tx2; border-top: 1px solid @line; font-size: 12px; }
QStatusBar::item { border: none; }
"""


def _tok(m):
    v = C[m.group(1)]
    if m.group(2) is None:
        return v
    r, g, b = _rgb(v)
    return f'rgba({r},{g},{b},{m.group(2)})'


def build_style():
    return re.sub(r'@(\w+)(?:/([0-9.]+))?', _tok, _QSS)


PREMIUM_STYLE = build_style()


# ============================================================
# ГЛАВНОЕ ОКНО
# ============================================================
# ============================================================
# ВКЛАДКИ: «ВРЕМЯ И ПАРЫ», «РИСК»
# ============================================================
def local_offset_hours():
    try:
        return datetime.now().astimezone().utcoffset().total_seconds() / 3600.0
    except Exception:
        return 0.0


def fmt_next_open():
    """Ближайшее открытие рынка в вашем времени: «вс 22:00»"""
    t = next_market_open().astimezone()
    return ['пн', 'вт', 'ср', 'чт', 'пт', 'сб', 'вс'][t.weekday()] + ' ' + t.strftime('%H:%M')


def local_label():
    off = local_offset_hours()
    sign = '+' if off >= 0 else '−'
    h = int(abs(off))
    m = int(round((abs(off) - h) * 60))
    return f'UTC{sign}{h}' + (f':{m:02d}' if m else '')


def fmt_local(dt_utc):
    return dt_utc.astimezone().strftime('%H:%M')


def fmt_window(utc_now, start_hour, length):
    s = utc_now.replace(hour=start_hour, minute=0, second=0, microsecond=0)
    return f'{fmt_local(s)}–{fmt_local(s + timedelta(hours=length))}'


def merge_hours(hours):
    """Список часов UTC → непрерывные отрезки [(старт, длина)] с учётом перехода через полночь"""
    hs = sorted(set(hours))
    if not hs:
        return []
    out, start, prev = [], hs[0], hs[0]
    for h in hs[1:]:
        if h == prev + 1:
            prev = h
            continue
        out.append((start, prev - start + 1))
        start = prev = h
    out.append((start, prev - start + 1))
    if len(out) > 1 and out[0][0] == 0 and out[-1][0] + out[-1][1] == 24:
        a, b = out.pop(0), out.pop()
        out.insert(0, (b[0], b[1] + a[1]))
    return out


def score_word(score):
    if score >= 0.75:
        return 'ОТЛИЧНО', C['buy']
    if score >= 0.55:
        return 'ХОРОШО', C['cyan']
    if score >= 0.35:
        return 'СРЕДНЕ', C['warn']
    return 'СЛАБО', C['tx3']


class SegTabs(QWidget):
    changed = pyqtSignal(int)

    def __init__(self, items, current=0):
        super().__init__()
        self.setObjectName('segBar')
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.buttons = []
        for i, t in enumerate(items):
            b = QPushButton(t)
            b.setObjectName('segBtn')
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.clicked.connect(lambda _=False, k=i: self.changed.emit(k))
            lay.addWidget(b)
            self.buttons.append(b)
        self.buttons[current].setChecked(True)

    def set_current(self, i):
        if 0 <= i < len(self.buttons):
            self.buttons[i].setChecked(True)


class RankList(QWidget):
    """Рейтинг пар на текущий момент: оценка условий, сигнал, ход и спред"""
    picked = pyqtSignal(str)
    ROW = 44

    def __init__(self):
        super().__init__()
        self.rows, self.hover, self.current, self.note = [], -1, '', ''
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(self.ROW)

    def set_rows(self, rows, current, note=''):
        self.rows, self.current, self.note = rows, current, note
        self.setFixedHeight(max(1, len(rows)) * self.ROW)
        self.update()

    def _idx(self, y):
        i = int(y // self.ROW)
        return i if 0 <= i < len(self.rows) else -1

    def mouseMoveEvent(self, e):
        i = self._idx(e.y())
        if i != self.hover:
            self.hover = i
            self.update()

    def leaveEvent(self, e):
        self.hover = -1
        self.update()

    def mouseReleaseEvent(self, e):
        i = self._idx(e.y())
        if i >= 0 and e.button() == Qt.LeftButton:
            self.picked.emit(self.rows[i]['sym'])

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        w = self.width()
        if not self.rows:
            p.setFont(ui_font(11, QFont.DemiBold, 1.0))
            p.setPen(qc(C['tx3']))
            p.setPen(qc(C['warn'] if self.note else C['tx3']))
            p.drawText(QRectF(0, 0, w, self.ROW), Qt.AlignCenter, self.note or 'СОБИРАЮ ДАННЫЕ…')
            return
        for i, r in enumerate(self.rows):
            rect = QRectF(0, i * self.ROW, w, self.ROW - 5)
            cur = r['sym'] == self.current
            p.setPen(QPen(qc(C['cyan'], 0.45), 1) if cur else Qt.NoPen)
            p.setBrush(qc(C['cyan'], 0.08) if cur else qc(C['ov'], 0.06 if i == self.hover else 0.03))
            p.drawRoundedRect(rect, 8, 8)
            p.setFont(mono_font(11))
            p.setPen(qc(C['tx3']))
            p.drawText(QRectF(rect.left() + 8, rect.top(), 16, 26), Qt.AlignCenter, str(i + 1))
            sym = r['sym']
            base, quote, rest = sym[:3], sym[3:6], sym[6:]
            x = rect.left() + 30
            f1 = mono_font(14)
            p.setFont(f1)
            p.setPen(qc(C['tx']))
            p.drawText(QPointF(x, rect.top() + 19), f'{base}/{quote}')
            x += QFontMetrics(f1).horizontalAdvance(f'{base}/{quote}') + 6
            sig = r.get('sig')
            if sig:
                col = C['buy'] if sig[0] == 'BUY' else C['sell']
                x += draw_chip(p, x, rect.top() + 5, f"{'▲' if sig[0] == 'BUY' else '▼'} {sig[1]}", col,
                               ui_font(10, QFont.Bold), h=17, pad=6) + 4
            if r.get('wide'):
                draw_chip(p, x, rect.top() + 5, 'СПРЕД', C['warn'], ui_font(9, QFont.Bold, 0.6), h=17, pad=5)
            word, wc = score_word(r['score'])
            p.setFont(ui_font(10, QFont.Bold, 0.8))
            p.setPen(qc(wc))
            p.drawText(QRectF(rect.right() - 150, rect.top() + 4, 142, 18), Qt.AlignRight | Qt.AlignVCenter,
                       f"{word}  {r['score'] * 100:.0f}%")
            by = rect.top() + 28
            bw = rect.width() - 16
            p.setPen(Qt.NoPen)
            p.setBrush(qc(C['line2'], 0.7))
            p.drawRoundedRect(QRectF(rect.left() + 8, by, bw * 0.46, 4), 2, 2)
            g = QLinearGradient(rect.left() + 8, 0, rect.left() + 8 + bw * 0.46, 0)
            g.setColorAt(0, qc(wc, 0.55))
            g.setColorAt(1, qc(wc))
            p.setBrush(g)
            p.drawRoundedRect(QRectF(rect.left() + 8, by, bw * 0.46 * max(0.03, min(1.0, r['score'])), 4), 2, 2)
            p.setFont(mono_font(10, False))
            p.setPen(qc(C['tx2']))
            if 'range' in r:
                det = f"ход {r['range']:.1f} п/ч · спред {r.get('spread_live', r.get('spread_typ', 0)):.1f}"
            else:
                det = 'по расписанию сессий'
            p.drawText(QRectF(rect.left() + 8 + bw * 0.46 + 10, by - 7, bw * 0.54 - 10, 16),
                       Qt.AlignLeft | Qt.AlignVCenter, det)


class HourStrip(QWidget):
    """Суточная шкала выгодности по часам вашего часового пояса: лучшие окна, худшие часы, «сейчас»"""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(92)
        self.setMouseTracking(True)
        self.scores = None
        self.wins, self.low, self.prof = [], [], None
        self.now_utc = datetime.now(timezone.utc)
        self.off = 0

    def set_data(self, scores, wins, low, prof, now_utc):
        self.scores, self.wins, self.low, self.prof, self.now_utc = scores, wins, low, prof, now_utc
        self.off = int(round(local_offset_hours()))
        self.update()

    def _geom(self):
        L, R, T, B = 4, 4, 8, 24
        cw = (self.width() - L - R) / 24.0
        return L, T, cw, self.height() - T - B

    def event(self, e):
        if e.type() == QEvent.ToolTip and self.scores is not None:
            L, T, cw, ch = self._geom()
            i = int((e.pos().x() - L) // cw)
            if 0 <= i < 24:
                u = (i - self.off) % 24
                txt = f'{i:02d}:00–{(i + 1) % 24:02d}:00 · оценка {self.scores[u] * 100:.0f}%'
                if self.prof is not None and self.prof['n'][u] > 0:
                    txt += f"\nсредний ход {self.prof['range'][u]:.1f} п/ч · спред {self.prof['spread'][u]:.1f} п"
                QToolTip.showText(e.globalPos(), txt, self)
            return True
        return super().event(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        L, T, cw, ch = self._geom()
        if self.scores is None:
            p.setFont(ui_font(11, QFont.DemiBold, 1.0))
            p.setPen(qc(C['tx3']))
            p.drawText(QRectF(0, 0, self.width(), self.height()), Qt.AlignCenter, 'СЧИТАЮ ПРОФИЛЬ ЧАСОВ…')
            return
        best = [set((s + i) % 24 for i in range(n)) for s, n, _ in self.wins]
        for k in range(0, 5):
            y = T + ch * k / 4
            p.setPen(QPen(qc(C['line']), 1, Qt.DotLine))
            p.drawLine(QPointF(L, y), QPointF(L + cw * 24, y))
        for i in range(24):
            u = (i - self.off) % 24
            v = float(self.scores[u])
            hh = max(3.0, v * ch)
            x = L + i * cw + 1.5
            rect = QRectF(x, T + ch - hh, cw - 3, hh)
            if best and u in best[0]:
                g = QLinearGradient(0, rect.top(), 0, rect.bottom())
                g.setColorAt(0, qc(C['acc2']))
                g.setColorAt(1, qc(C['cyan']))
                p.setBrush(g)
            elif len(best) > 1 and u in best[1]:
                p.setBrush(qc(C['buy'], 0.80))
            elif u in self.low:
                p.setBrush(qc(C['sell'], 0.45))
            else:
                p.setBrush(qc(C['tx3'], 0.55))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(rect, 2.5, 2.5)
        p.setFont(mono_font(9, False))
        p.setPen(qc(C['tx3']))
        for i in range(0, 24, 3):
            p.drawText(QRectF(L + i * cw - 6, T + ch + 4, cw + 12, 12), Qt.AlignCenter, f'{i:02d}')
        ni = int(((self.now_utc.hour + self.off) % 24))
        nx = L + (ni + self.now_utc.minute / 60.0) * cw
        p.setPen(QPen(qc(C['tx'], 0.85), 1.2))
        p.drawLine(QPointF(nx, T - 2), QPointF(nx, T + ch))
        p.setPen(Qt.NoPen)
        p.setBrush(qc(C['tx']))
        p.drawPolygon(QPolygonF([QPointF(nx - 4, T + ch + 14), QPointF(nx + 4, T + ch + 14), QPointF(nx, T + ch + 7)]))


class IntelPanel(QWidget):
    """Вкладка «Время и пары»: что и когда торговать выгоднее всего"""
    pair_picked = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(10)
        self.rank_src = mono_label('', 10, C['tx3'], False)
        self.rank_card, rl = make_card('ЛУЧШИЕ ПАРЫ СЕЙЧАС', self.rank_src)
        self.rank = RankList()
        self.rank.picked.connect(self.pair_picked.emit)
        rl.addWidget(self.rank)
        rl.addStretch()
        self.strip_title = mono_label('', 11, C['tx3'], False)
        self.strip_card, sl = make_card('ЛУЧШЕЕ ВРЕМЯ', self.strip_title)
        self.strip = HourStrip()
        sl.addWidget(self.strip)
        self.win_label = QLabel()
        self.win_label.setTextFormat(Qt.RichText)
        self.win_label.setWordWrap(True)
        self.win_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        sl.addWidget(self.win_label)
        sl.addStretch()
        self.warn_card, wl = make_card('ВНИМАНИЕ  ·  БЛИЖАЙШИЕ СОБЫТИЯ')
        self.warn_label = QLabel()
        self.warn_label.setTextFormat(Qt.RichText)
        self.warn_label.setWordWrap(True)
        self.warn_label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.warn_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        wl.addWidget(self.warn_label)
        wl.addStretch()
        self.compact = None
        self.set_compact(False)

    def set_compact(self, on):
        if on == self.compact:
            return
        self.compact = on
        self.rank.ROW = 40 if on else 44
        self.strip.setFixedHeight(80 if on else 92)
        for w in (self.rank_card, self.strip_card, self.warn_card):
            self.grid.removeWidget(w)
        if on:
            self.grid.addWidget(self.rank_card, 0, 0, 2, 1)
            self.grid.addWidget(self.strip_card, 0, 1)
            self.grid.addWidget(self.warn_card, 1, 1)
            self.grid.setColumnStretch(0, 1)
            self.grid.setColumnStretch(1, 1)
        else:
            self.grid.addWidget(self.rank_card, 0, 0)
            self.grid.addWidget(self.strip_card, 1, 0)
            self.grid.addWidget(self.warn_card, 2, 0)
            self.grid.setColumnStretch(0, 1)
            self.grid.setColumnStretch(1, 0)

    def update_data(self, rows, current, sym, scores, wins, low, prof, src, cautions, events, now_utc, note=''):
        self.rank_src.setText('' if note else src)
        self.rank.set_rows(rows[:4 if self.compact else 5], current, note)
        self.strip_title.setText(f'{sym}  ·  {local_label()}')
        self.strip.set_data(scores, wins, low, prof, now_utc)
        lines = []
        medals = ['★', '☆']
        for k, (s, n, v) in enumerate(wins[:2]):
            lines.append(sp(medals[k] + ' ', C['gold'], True) + sp(fmt_window(now_utc, s, n), C['tx'], True, True, 13) +
                         sp('  ' + ('лучшее окно' if k == 0 else 'второе окно') + f'  {v * 100:.0f}%', C['tx2']))
        if low:
            parts = [fmt_window(now_utc, s, n) for s, n in merge_hours(low)[:3]]
            lines.append(sp('✕ ', C['sell'], True) + sp('избегать: ', C['tx2']) +
                         sp(', '.join(parts), C['tx'], False, True, 12) + sp('  низкая активность, шире спред', C['tx3']))
        if prof is not None and 'dow' in prof and not self.compact:
            dn = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт']
            d = list(prof['dow'])
            good = [dn[i] for i in np.argsort(-np.array(d))[:3]]
            lines.append(sp('Лучшие дни: ', C['tx2']) + sp(', '.join(sorted(good, key=dn.index)), C['tx'], True))
        self.win_label.setText(''.join(f'<div style="margin-top:5px">{x}</div>' for x in lines))
        cols = {'high': C['sell'], 'warn': C['warn'], 'info': C['tx2']}
        out = []
        for lv, tx, _ in cautions:
            out.append(sp('● ', cols.get(lv, C['tx2'])) + sp(esc(tx), C['tx'] if lv != 'info' else C['tx2']))
        for t, lv, tx in events[:2 if self.compact else 4]:
            out.append(sp(fmt_local(t) + '  ', C['cyan'], True, True, 12) + sp(esc(tx), cols.get(lv, C['tx2'])))
        if not out:
            out.append(sp('Особых событий в ближайшие сутки нет', C['tx3']))
        self.warn_label.setText(''.join(f'<div style="margin-top:4px">{x}</div>' for x in out))


class ToggleSwitch(QWidget):
    """Тумблер с подписью (состояние запоминается снаружи)"""
    toggled = pyqtSignal(bool)

    def __init__(self, text, checked=False, tip=''):
        super().__init__()
        self.text, self.on = text, bool(checked)
        self.k = 1.0 if self.on else 0.0
        self.setFixedHeight(34)
        self.setFixedWidth(68 + QFontMetrics(ui_font(13, QFont.Bold, 1.0)).horizontalAdvance(text))
        self.setCursor(Qt.PointingHandCursor)
        if tip:
            self.setToolTip(tip)
        _AnimClock.get().tick.connect(self._on)

    def isChecked(self):
        return self.on

    def setChecked(self, v):
        self.on = bool(v)
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.on = not self.on
            self.toggled.emit(self.on)
            self.update()

    def _on(self, t):
        tgt = 1.0 if self.on else 0.0
        if abs(self.k - tgt) > 0.01 and self.isVisible():
            self.k += (tgt - self.k) * 0.35
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        h = self.height()
        tr = QRectF(1, h / 2 - 12, 44, 24)
        g = QLinearGradient(tr.left(), 0, tr.right(), 0)
        if self.on:
            g.setColorAt(0, qc(C['cyan']))
            g.setColorAt(1, qc(C['acc2']))
        else:
            g.setColorAt(0, qc(C['line2']))
            g.setColorAt(1, qc(C['line2']))
        p.setPen(QPen(qc(C['cyan'], 0.5 if self.on else 0.0), 1))
        p.setBrush(g)
        p.drawRoundedRect(tr, 12, 12)
        p.setPen(Qt.NoPen)
        p.setBrush(qc(C['on_acc'] if self.on else C['tx2']))
        p.drawEllipse(QPointF(tr.left() + 13 + 20 * self.k, tr.center().y()), 9, 9)
        p.setFont(ui_font(13, QFont.Bold, 1.0))
        p.setPen(qc(C['tx'] if self.on else C['tx2']))
        p.drawText(QRectF(56, 0, self.width() - 56, h), Qt.AlignLeft | Qt.AlignVCenter, self.text)


class NetBars(QWidget):
    """Голоса четырёх сетей: вероятность роста и точность на проверке «вперёд»"""
    ROW = 46

    def __init__(self):
        super().__init__()
        self.nets = []
        self.setMinimumHeight(self.ROW * 4)

    def set_nets(self, nets):
        self.nets = nets or []
        self.setMinimumHeight(self.ROW * max(4, len(self.nets)))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        w = self.width()
        for i, v in enumerate(self.nets):
            y = i * self.ROW
            act = v['active']
            p.setFont(ui_font(13, QFont.DemiBold))
            p.setPen(qc(C['tx'] if act else C['tx3']))
            p.drawText(QRectF(0, y, w * 0.40, 24), Qt.AlignLeft | Qt.AlignVCenter, v['label'])
            p.setFont(mono_font(11, False))
            p.setPen(qc(C['tx3'] if act else C['warn']))
            p.drawText(QRectF(0, y + 21, w * 0.45, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       f"проверка {v['acc'] * 100:.0f}%" if act else f"{v['acc'] * 100:.0f}% · без преимущества")
            bx, bw = w * 0.46, w * 0.34
            cy = y + 17
            p.setPen(Qt.NoPen)
            p.setBrush(qc(C['line2'], 0.8))
            p.drawRoundedRect(QRectF(bx, cy - 3, bw, 6), 3, 3)
            frac = max(-1.0, min(1.0, (v['p'] - 0.5) / 0.30))
            col = C['buy'] if frac >= 0 else C['sell']
            if act:
                half = bw / 2
                if frac >= 0:
                    p.setBrush(qc(col))
                    p.drawRoundedRect(QRectF(bx + half, cy - 3, half * frac, 6), 3, 3)
                else:
                    p.setBrush(qc(col))
                    p.drawRoundedRect(QRectF(bx + half + half * frac, cy - 3, -half * frac, 6), 3, 3)
            p.setBrush(qc(C['tx'] if act else C['tx3'], 0.9))
            p.drawRoundedRect(QRectF(bx + bw / 2 - 1, cy - 6, 2, 12), 1, 1)
            p.setFont(mono_font(15))
            p.setPen(qc(col if act else C['tx3']))
            p.drawText(QRectF(bx + bw + 8, y, w - bx - bw - 8, 32), Qt.AlignRight | Qt.AlignVCenter,
                       f"{'▲' if v['p'] >= 0.5 else '▼'} {max(v['p'], 1 - v['p']) * 100:.0f}%")


def fmt_hms(td):
    """Интервал timedelta в строку ЧЧ:ММ:СС"""
    s = max(0, int(td.total_seconds()))
    h, m = divmod(s // 60, 60)
    return f'{h:02d}:{m:02d}:{s % 60:02d}'


def _sess_point(now_utc, zone, hour, day_shift=0):
    """Момент hh:00 по местному времени зоны (со сдвигом на день) в UTC"""
    if _ZI:
        loc = now_utc.astimezone(_ZI[zone]) + timedelta(days=day_shift)
        return loc.replace(hour=hour, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    return (now_utc + timedelta(days=day_shift)).replace(hour=hour, minute=0, second=0, microsecond=0)


class SessionStrip(QWidget):
    """24-часовая шкала UTC: полосы торговых сессий, маркер текущего времени"""
    LEFT, RIGHT_PAD, GAP = 86, 6, 4

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(70)
        self.now = None
        self.lanes = []

    def set_data(self, now, lanes):
        self.now, self.lanes = now, lanes
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        w, h = self.width(), self.height()
        now = self.now or datetime.now(timezone.utc)
        start = now - timedelta(hours=4)
        span = timedelta(hours=24)

        def x_of(t):
            return self.LEFT + (t - start).total_seconds() / span.total_seconds() * (w - self.LEFT - self.RIGHT_PAD)

        p.setFont(ui_font(10, QFont.Bold, 0.8))
        hh = start.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        while hh <= start + span:
            x = x_of(hh)
            p.setPen(QPen(qc(C['line'], 0.8), 1))
            p.drawLine(QPointF(x, 16), QPointF(x, h - 2))
            p.setPen(qc(C['tx3']))
            p.drawText(QRectF(x - 18, 0, 36, 14), Qt.AlignCenter, f'{hh:%H}')
            hh += timedelta(hours=2)
        rows = len(self.lanes) or 4
        rh = (h - 20 - (rows - 1) * self.GAP) / rows
        y = 18
        for ln in self.lanes:
            p.setFont(ui_font(12, QFont.DemiBold))
            p.setPen(qc(C['tx2']))
            p.drawText(QRectF(0, y, self.LEFT - 8, rh), Qt.AlignLeft | Qt.AlignVCenter, ln['name'])
            p.setPen(Qt.NoPen)
            p.setBrush(qc(C['line2'], 0.35))
            p.drawRoundedRect(QRectF(self.LEFT, y + rh / 2 - 3, w - self.LEFT - self.RIGHT_PAD, 6), 3, 3)
            for o, c in ln['segs']:
                x1, x2 = max(x_of(o), self.LEFT), min(x_of(c), w - self.RIGHT_PAD)
                if x2 <= x1:
                    continue
                g = QLinearGradient(x1, 0, x2, 0)
                g.setColorAt(0, qc(ln['color'], 0.55))
                g.setColorAt(1, qc(ln['color'], 0.95))
                p.setBrush(g)
                p.drawRoundedRect(QRectF(x1, y + rh / 2 - 4, x2 - x1, 8), 4, 4)
            y += rh + self.GAP
        x_now = x_of(now)
        if self.LEFT <= x_now <= w - self.RIGHT_PAD:
            p.setPen(Qt.NoPen)
            p.setBrush(qc(C['bg0'], 0.30))
            p.drawRect(QRectF(self.LEFT, 14, max(0.0, x_now - self.LEFT), h - 14))
            p.setPen(QPen(qc(C['tx']), 1.4))
            p.drawLine(QPointF(x_now, 14), QPointF(x_now, h - 2))
            p.setBrush(qc(C['tx']))
            p.drawEllipse(QPointF(x_now, 14), 2.5, 2.5)


class NNPanel(QWidget):
    """Вкладка «Нейросети»: вердикт, голоса четырёх сетей, главные причины — компактно"""

    def __init__(self):
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(10)
        self.state_lbl = mono_label('', 10, C['tx3'], False)
        self.v_card, vl = make_card('ВЕРДИКТ СЕТЕЙ', self.state_lbl)
        self.verdict = QLabel()
        self.verdict.setTextFormat(Qt.RichText)
        self.verdict.setWordWrap(True)
        self.verdict.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.verdict.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        vl.addWidget(self.verdict)
        vl.addStretch()
        self.n_card, nl = make_card('ГОЛОСА СЕТЕЙ')
        self.nets = NetBars()
        nl.addWidget(self.nets)
        nl.addStretch()
        self.d_card, dl = make_card('ПОЧЕМУ')
        self.drivers = QLabel()
        self.drivers.setTextFormat(Qt.RichText)
        self.drivers.setWordWrap(True)
        self.drivers.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.drivers.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        dl.addWidget(self.drivers)
        dl.addStretch()
        self.compact = None
        self.set_compact(False)

    def set_compact(self, on):
        if on == self.compact:
            return
        self.compact = on
        for w in (self.v_card, self.n_card, self.d_card):
            self.grid.removeWidget(w)
        if on:
            self.grid.addWidget(self.v_card, 0, 0)
            self.grid.addWidget(self.d_card, 1, 0)
            self.grid.addWidget(self.n_card, 0, 1, 2, 1)
            self.grid.setColumnStretch(0, 1)
            self.grid.setColumnStretch(1, 1)
        else:
            self.grid.addWidget(self.v_card, 0, 0)
            self.grid.addWidget(self.n_card, 1, 0)
            self.grid.addWidget(self.d_card, 2, 0)
            self.grid.setColumnStretch(0, 1)
            self.grid.setColumnStretch(1, 0)

    def show_message(self, title, body, color=None, state=''):
        self.state_lbl.setText(state)
        self.verdict.setText(sp(title, color or C['tx2'], True, False, 15) +
                             '<div style="margin-top:6px">' + sp(body, C['tx3'], False, False, 12) + '</div>')
        self.nets.set_nets([])
        self.drivers.setText(sp('—', C['tx3']))

    def update_pred(self, sym, tf, pr, training=False):
        n_act, n = pr['n_active'], len(pr['nets'])
        H = pr['H']
        mins = TF_SECONDS.get(tf, 60) * H / 60.0
        span = f'{mins:.0f} мин' if mins < 120 else f'{mins / 60:.0f} ч'
        age = max(0, int((time.time() - pr['ts']) / 60))
        self.state_lbl.setText(('обучение · ' if training else '') + f'обновлено {age} мин назад')
        self.nets.set_nets(pr['nets'])
        if pr['state'] == 'no_edge':
            txt = f'На проверке «вперёд» значимо работают {n_act} из {n} сетей — нужно минимум 2. Сигнал не выдаётся.'
            self.verdict.setText(sp('НЕТ ПРЕИМУЩЕСТВА', C['warn'], True, False, 20) +
                                 '<div style="margin-top:6px">' + sp(txt, C['tx2'], False, False, 12) + '</div>')
            self.drivers.setText(sp('Сети не нашли устойчивой закономерности на этой паре и таймфрейме. Попробуйте другой ТФ или пару.', C['tx3'], False, False, 12))
            return
        d, conf, p = pr['dir'], pr['conf'], max(pr['p'], 1 - pr['p'])
        agree = pr['agree']
        if conf < 0.08:
            txt = f'Сети не согласны или уверенность низкая ({agree}/{n_act}).'
            self.verdict.setText(sp('НЕЙТРАЛЬНО', C['tx2'], True, False, 22) + sp(f'  {p * 100:.0f}%', C['tx3'], True, True, 16) +
                                 '<div style="margin-top:6px">' + sp(txt, C['tx2'], False, False, 12) + '</div>')
            self.drivers.setText(sp('Для входа нужен перевес минимум 54% и согласие сетей.', C['tx3'], False, False, 12))
            return
        col = C['buy'] if d > 0 else C['sell']
        l1 = f'{agree} из {n_act} сетей согласны · прогноз ≈ {span}'
        l2 = f"точность на проверке {pr['acc'] * 100:.0f}%"
        self.verdict.setText(
            sp(('▲ ВВЕРХ' if d > 0 else '▼ ВНИЗ'), col, True, False, 26) + sp(f'  {p * 100:.0f}%', col, True, True, 20) +
            '<div style="margin-top:6px">' + sp(l1, C['tx'], False, False, 12) + '</div>' +
            '<div style="margin-top:2px">' + sp(l2, C['tx3'], False, False, 12) + '</div>')
        rows = ''.join('<div style="margin-top:5px">' + sp('● ', col) + sp(esc(t), C['tx'], False, False, 12) + '</div>'
                       for t in pr['drivers'])
        self.drivers.setText(rows or sp('—', C['tx3']))

    def update_ai(self, sym, tf, ai, verdict):
        """Режим «Чистый ИИ»: голоса облачных и локальных сетей."""
        votes = verdict.get('votes') or []
        nets_ui = []
        for v in votes:
            conf = max(0.0, min(1.0, float(v.get('conf', 0))))
            if v.get('dir', 0) > 0:
                p = 0.5 + 0.5 * conf
            elif v.get('dir', 0) < 0:
                p = 0.5 - 0.5 * conf
            else:
                p = 0.5
            nets_ui.append({'label': v.get('label', '?'), 'p': p, 'acc': conf, 'active': bool(v.get('dir'))})
        self.nets.set_nets(nets_ui)
        self.state_lbl.setText('чистый ИИ  ·  обновлено ' + datetime.now().strftime('%H:%M:%S'))
        if not votes:
            err = (ai.get('errors') or ['нет ответа от сетей'])[0]
            self.verdict.setText(sp('СЕТИ НЕ ОТВЕТИЛИ', C['warn'], True, False, 20) +
                                 '<div style="margin-top:6px">' + sp(esc(err) + '.<br>Проверьте интернет и повторите анализ.', C['tx3'], False, False, 12) + '</div>')
            self.drivers.setText(sp('—', C['tx3']))
            return
        d = verdict.get('dir', 0)
        n_act = sum(1 for v in votes if v.get('dir'))
        up, dn = verdict.get('up', 0), verdict.get('down', 0)
        if d > 0:
            col, headline, pct = C['buy'], '▲ ВВЕРХ', verdict.get('p_up', 0.5) * 100
        elif d < 0:
            col, headline, pct = C['sell'], '▼ ВНИЗ', (1 - verdict.get('p_up', 0.5)) * 100
        else:
            col, headline, pct = C['tx2'], '● НЕЙТРАЛЬНО', verdict.get('p_up', 0.5) * 100
        l1 = f'Расклад сетей: ▲ {up} · ▼ {dn}  ·  активных {n_act} из {len(votes)}'
        self.verdict.setText(sp(headline, col, True, False, 26) + sp(f'  {pct:.0f}%', col, True, True, 20) +
                             '<div style="margin-top:6px">' + sp(l1, C['tx'], False, False, 12) + '</div>')
        rows = []
        for v in votes:
            if v.get('dir') == d and d != 0 and v.get('reasons'):
                rows.append('<div style="margin-top:5px">' + sp('● ', col) +
                            sp(esc(f"{v['label']}: " + v['reasons'][0]), C['tx'], False, False, 12) + '</div>')
        if verdict.get('state') == 'no_quorum':
            rows.append('<div style="margin-top:5px">' + sp('● Мало направленных голосов — сигнал не выдаётся', C['warn'], False, False, 12) + '</div>')
        self.drivers.setText(''.join(rows) or sp('—', C['tx3']))


class QuantumBot(QMainWindow):
    TFS = ['M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1']

    def __init__(self, feed=None):
        super().__init__()
        self.current_symbol = ''
        self.sound_enabled = CONFIG['sound_enabled']
        self.real_time_data = {}
        self.last_results = {}
        self.radar = {}                  # symbol -> (type, grade)
        self.digits = {}

        self.feed = feed or MT5Feed()
        self.all_symbols = self.feed.symbols()
        self.filtered_symbols = self.all_symbols.copy()

        self.tracker = PerformanceTracker()
        self.ml = MLManager()
        self.engine = QuantumEngine(self.tracker, self.ml)
        self.nn = NNManager()
        self.engine.nn = self.nn
        self.cloud = CloudAIManager()
        self.ai_worker = None
        self._prev_auto = None
        self.manual_view = {}
        self._manual_busy = False
        self.signal_manager = SignalManager()
        self.sound_manager = SoundManager()

        self.init_ui()

        # избранные пары проверяются чаще; остальные сканируются по кругу (радар сигналов)
        prio = []
        for pair in CONFIG['watch_pairs']:
            m = [s for s in self.all_symbols if s.upper().startswith(pair)]
            if m:
                prio.append(m[0])
        pool = prio + [s for s in self.all_symbols if s not in prio]
        self.scan_symbols = pool[:CONFIG['scan_max_symbols']]
        self.worker = AnalysisWorker(self.feed, self.engine, self.tracker, self.ml, [])
        self.worker.set_watch(self.scan_symbols, prio)
        self.worker.nn = self.nn
        self.worker.auto = self.auto_mode
        self.worker.manual_done.connect(self.on_manual_done)
        self.worker.tick.connect(self.on_tick)
        self.worker.result.connect(self.on_result)
        self.worker.start()
        self.apply_focus()
        logger.info('⚛️ QUANTUM EDGE ULTIMATE запущен')

    # ---------- построение окна ----------
    def init_ui(self):
        self.setWindowTitle('QUANTUM EDGE ULTIMATE — Professional Trading Terminal v5.0')
        self.compact = False
        self._pending_rect = None
        self.settings = QSettings('QuantumEdge', 'Terminal')
        self.dock_mode = str(self.settings.value('dock', 'left'))
        if self.dock_mode not in ('left', 'right', 'full'):
            self.dock_mode = 'left'
        self.theme_key = str(self.settings.value('theme', 'quantum'))
        if self.theme_key not in THEMES:
            self.theme_key = 'quantum'
        self.auto_mode = str(self.settings.value('mode', 'auto')) != 'manual'
        self.nn.enabled = str(self.settings.value('nn_on', 'false')) == 'true'
        self.ai_mode = str(self.settings.value('ai_on', 'false')) == 'true'
        self._was_open = market_open()
        apply_theme_tokens(self.theme_key)
        self.setStyleSheet(build_style())
        self.setMinimumWidth(880)            # ниже — компактный режим (половина экрана)

        self._build_central()
        self._build_statusbar()
        self.statusBar().showMessage('QUANTUM EDGE ULTIMATE активен  ·  анализ выбранной пары')

        self.rebuild_pairs_list()
        for name, ms, fn in (('clock_timer', 1000, self.update_clock), ('stats_timer', 3000, self.update_stats),
                             ('cleaner', 1000, self.clean_signals), ('intel_timer', 2500, self.update_intel),
                             ('nn_timer', 2000, self.update_nn), ('ai_timer', 1500, self.update_ai_board),
                             ('ses_timer', 1000, self.update_sessions)):
            t = QTimer(self)
            t.timeout.connect(fn)
            t.start(ms)
            setattr(self, name, t)
        self.update_sound_button()
        if self.filtered_symbols:
            self.current_symbol = self.filtered_symbols[0]
            self.pairs_list.setCurrentRow(0)
        self.symbol_label.setText(self.current_symbol or '—')
        self.update_clock()
        self.update_stats()
        self.update_sessions()
        self.dock(self.dock_mode)
        self._apply_responsive(self.width())

    def _build_central(self):
        self.compact = False
        root = QWidget()
        root.setObjectName('root')
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(12, 12, 12, 8)
        outer.setSpacing(10)
        outer.addWidget(self._build_topbar())

        body = QHBoxLayout()
        body.setSpacing(10)
        body.addWidget(self._build_watchlist())

        mid = QVBoxLayout()
        mid.setSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(10)

        centre = QVBoxLayout()
        centre.setSpacing(10)
        centre.addWidget(self._build_controls())
        self.display = SignalDisplay(self.signal_manager)
        self.display.setMinimumHeight(255)
        centre.addWidget(self.display, 5)
        centre.addWidget(self._build_session_card(), 0)      # сессии + обратный отсчёт до перехода
        bottom = QWidget()                          # нижний блок: консенсус + контекст
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(10)
        self.cons_card = self._build_consensus_card()
        self.ctx_card = self._build_context_card()
        self._build_ai_board()                      # блок ИИ скрыт, логика работает в фоне
        self.ai_board.hide()
        bl.addWidget(self.cons_card, 1)
        bl.addWidget(self.ctx_card, 1)
        centre.addWidget(bottom, 4)
        self._build_chart_card()
        self._build_side_panel()                    # скрытые сервисные блоки (логика сохранена)
        row.addLayout(centre, 1)

        mid.addLayout(row, 1)
        body.addLayout(mid, 1)
        outer.addLayout(body, 1)


    def _build_controls(self):
        bar = QWidget()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        self.mode_tabs = SegTabs(['АВТО', 'РУЧНОЙ'], 0 if self.auto_mode else 1)
        self.mode_tabs.setFixedWidth(176)
        self.mode_tabs.setToolTip('АВТО — полный анализ выбранной пары идёт постоянно (22 модуля + нейросети + ML),\nсигналы появляются автоматически, кнопка анализа скрыта.\n'
                                  'РУЧНОЙ — тот же полный анализ, но запускается кнопкой «АНАЛИЗИРОВАТЬ РЫНОК», которая появляется рядом.\n'
                                  'В обоих режимах анализируется и озвучивается только выбранная валютная пара.')
        self.mode_tabs.changed.connect(self._on_mode)
        lay.addWidget(self.mode_tabs)
        self.nn_switch = ToggleSwitch('НЕЙРОСЕТИ', True,
                                      'Локальный комплекс из 4 бесплатных нейросетей (MLP, ESN, ELM + ML-модель).\n'
                                      'Работает всегда и скрыт из панели: сети постоянно учатся на истории выбранной пары\n'
                                      'и голосуют в общем анализе. Управление ими не требуется.')
        self.nn_switch.setChecked(True)
        self.nn_switch.toggled.connect(self._on_nn)
        self.nn_switch.hide()                       # нейросети включены постоянно, переключатель скрыт
        self.ai_switch = ToggleSwitch('ИИ НЕЙРОСЕТИ', self.ai_mode,
                                      'ОБЩИЙ тумблер ИИ + нейросети. Что в него входит:\n'
                                      '• НЕЙРОСЕТИ (всегда включены, скрыты): 4 локальные сети — MLP, ESN, ELM + ML-модель,\n'
                                      '  учатся на истории выбранной пары и голосуют постоянно.\n'
                                      '• ИИ (облачные GPT, бесплатно и без API-ключа): 3 голоса через Pollinations.\n'
                                      'ВЫКЛ — полный анализ: 22 модуля (RSI, MACD, объёмы…) + нейросети голосуют вместе.\n'
                                      'ВКЛ — чистый ИИ: по кнопке «АНАЛИЗИРОВАТЬ РЫНОК» снимок рынка уходит в ансамбль\n'
                                      'нейросетей (облачные GPT + локальные сети), их голоса сводятся в итоговый сигнал ↑/↓.')
        self.ai_switch.toggled.connect(self._on_ai_mode)
        lay.addWidget(self.ai_switch)
        lay.addStretch()
        self.analyze_btn = QPushButton('АНАЛИЗИРОВАТЬ РЫНОК')
        self.analyze_btn.setObjectName('primary')
        self.analyze_btn.setCursor(Qt.PointingHandCursor)
        self.analyze_btn.setFixedHeight(32)
        self.analyze_btn.setMinimumWidth(210)
        self.analyze_btn.clicked.connect(self._on_analyze)
        lay.addWidget(self.analyze_btn)
        self._update_controls()
        return bar

    def _update_controls(self):
        """Единая логика панели: АВТО — без кнопки; РУЧНОЙ и/или ИИ — кнопка появляется"""
        self.analyze_btn.setVisible(self.ai_mode or not self.auto_mode)
        self.nn_switch.setVisible(False)            # нейросети всегда включены — переключатель скрыт
        if not self.nn.enabled:
            self.nn.enabled = True

    def _on_mode(self, i):
        self.auto_mode = (i == 0)
        self.settings.setValue('mode', 'auto' if self.auto_mode else 'manual')
        self.worker.set_auto(self.auto_mode)
        self._update_controls()
        self.statusBar().showMessage('Режим АВТО: полный анализ выбранной пары идёт постоянно, сигналы — автоматически' if self.auto_mode
                                     else 'Режим РУЧНОЙ: нажмите «АНАЛИЗИРОВАТЬ РЫНОК» для полного анализа выбранной пары')
        self.refresh_display()
        self.update_stats()

    def _on_nn(self, on):
        self.nn.enabled = bool(on)
        self.settings.setValue('nn_on', 'true' if on else 'false')
        if on and self.current_symbol:
            self.worker.set_focus(self.current_symbol, self.timeframe_combo.currentText())
        self.statusBar().showMessage('Нейросети включены: обучение на истории выбранной пары…' if on else 'Нейросети выключены')
        self.update_nn()
        self.update_ai_board()

    def _on_ai_mode(self, on):
        self.ai_mode = bool(on)
        self.settings.setValue('ai_on', 'true' if on else 'false')
        if on:
            msg = ('ИИ НЕЙРОСЕТИ: полный анализ дополнен облачными GPT. Нажмите «АНАЛИЗИРОВАТЬ РЫНОК» — '
                   'снимок рынка уйдёт в нейросети и вернётся сигналом ↑/↓')
        else:
            msg = 'Полный анализ: 22 модуля + нейросети (включены постоянно). ИИ-опрос облачных сетей выключен'
        self.statusBar().showMessage(msg)
        self._update_controls()
        self.refresh_display()
        self.update_nn()
        self.update_ai_board()

    def _ai_timeout(self):
        if self._manual_busy and self.ai_mode:
            self._manual_busy = False
            self.analyze_btn.setEnabled(True)
            self.analyze_btn.setText('АНАЛИЗИРОВАТЬ РЫНОК')
            self.display.show_message(self.current_symbol, 'ИИ не ответил',
                                      'Сети не успели ответить (сеть или лимит бесплатного шлюза). Попробуйте ещё раз.')

    def on_ai_done(self, sym, tf, out):
        self._manual_busy = False
        self.analyze_btn.setEnabled(True)
        self.analyze_btn.setText('АНАЛИЗИРОВАТЬ РЫНОК')
        cur = (sym == self.current_symbol and tf == self.timeframe_combo.currentText())
        if not out.get('ok') or out.get('nodata'):
            if cur:
                self.display.show_message(sym, 'Нет данных', 'MetaTrader 5 не отдал котировки по этой паре.')
            return
        res = out['res']
        ai = out.get('ai') or {}
        verdict = out.get('verdict') or {}
        if ai.get('errors'):
            res['notes'] = (list(res.get('notes') or []) +
                            [f'{len(ai["errors"])} из {len(ai["errors"]) + len(ai["nets"])} сетей не ответило'])[:2]
        if cur:
            self.update_analytics(None)
            self.update_nn()
        self.update_ai_board()
        bid = self.real_time_data.get(sym, {}).get('bid', res['price'])
        if res['signal'] != 'NEUTRAL':
            data = self.signal_manager.add_signal(sym, tf, res, force=True)
            if data:
                self.radar[sym] = (data['type'], data['grade'])
                self.sound_manager.play(data['type'], data['grade'])
                self.rebuild_pairs_list()
                if cur:
                    self.display.show_active(data, bid)
                d = data.get('digits', 5)
                self.statusBar().showMessage(f"ИИ-СИГНАЛ  {sym}  {tf}  {data['type']}  [{data['grade']}]  ·  "
                                             f"сети {verdict.get('agree', 0)}/{verdict.get('up', 0) + verdict.get('down', 0)}  ·  "
                                             f"{data['price']:.{d}f}")
                return
        self.manual_view[(sym, tf)] = {'res': res, 't': time.time()}
        if cur:
            self.display.show_verdict(sym, tf, res)
        self.statusBar().showMessage(f'ИИ-АНАЛИЗ  {sym}  {tf}  ·  чёткого сигнала нет '
                                     f"(↑{verdict.get('up', 0)} / ↓{verdict.get('down', 0)})")

    def _on_analyze(self):
        sym, tf = self.current_symbol, self.timeframe_combo.currentText()
        if not sym or self._manual_busy:
            return
        if not market_open():
            self.display.show_message(sym, 'Рынок закрыт', f'Откроется в {fmt_next_open()} (ваше время).<br>Анализ и сигналы — только при открытом рынке.')
            return
        if self.ai_mode:
            if self.ai_worker is not None and self.ai_worker.isRunning():
                return
            self._manual_busy = True
            self.analyze_btn.setEnabled(False)
            self.analyze_btn.setText('ОПРАШИВАЮ СЕТИ…')
            self.display.show_message(sym, 'ИИ-анализ…',
                                      'Отправляю снимок рынка в нейросети (облачные GPT + локальные сети), собираю голоса…')
            self.ai_worker = AIWorker(self.feed, self.nn, self.cloud, sym, tf)
            self.ai_worker.done.connect(self.on_ai_done)
            self.ai_worker.start()
            QTimer.singleShot(150000, self._ai_timeout)
            return
        self._manual_busy = True
        self.analyze_btn.setEnabled(False)
        self.analyze_btn.setText('АНАЛИЗИРУЮ…')
        self.display.show_message(sym, 'Анализ…', f'Проверяю {len(MODULES)} систем, старшие таймфреймы' + (' и нейросети' if self.nn.enabled else '') + '.')
        self.worker.request_manual(sym, tf)
        QTimer.singleShot(30000, self._manual_timeout)

    def _manual_timeout(self):
        if self._manual_busy:
            self._manual_busy = False
            self.analyze_btn.setEnabled(True)
            self.analyze_btn.setText('АНАЛИЗИРОВАТЬ РЫНОК')

    def _manual_extra(self, res, mtf, nn, nn_state):
        """Две компактные строки подтверждения: старшие таймфреймы и нейросети"""
        d = (res.get('lean') or {}).get('dir', 0)
        out = []
        if d and mtf:
            parts, agree = [], 0
            for t2, dd, pct, _sg in mtf:
                parts.append(f"{t2} {'▲' if dd > 0 else '▼' if dd < 0 else '–'}{pct * 100:.0f}%")
                agree += 1 if dd == d else 0
            tail = ' — подтверждают' if agree == len(mtf) else (' — расходятся' if agree == 0 else '')
            out.append('Старшие ТФ: ' + ' · '.join(parts) + tail)
        if d and self.nn.enabled:
            if nn and nn.get('state') == 'ok' and nn.get('conf', 0) >= 0.08:
                p = max(nn['p'], 1 - nn['p'])
                out.append(f"Нейросети {'▲' if nn['dir'] > 0 else '▼'} {p * 100:.0f}% · {nn['agree']}/{nn['n_active']} сетей"
                           + ('' if nn['dir'] == d else ' — против'))
            elif nn and nn.get('state') == 'no_edge':
                out.append('Нейросети: нет преимущества на проверке')
            elif nn_state == 'training':
                out.append('Нейросети: идёт обучение')
            elif nn:
                out.append('Нейросети: нейтрально')
        return out

    def on_manual_done(self, sym, tf, out):
        self._manual_busy = False
        self.analyze_btn.setEnabled(True)
        self.analyze_btn.setText('АНАЛИЗИРОВАТЬ РЫНОК')
        cur = (sym == self.current_symbol and tf == self.timeframe_combo.currentText())
        if out.get('closed'):
            if cur:
                self.display.show_message(sym, 'Рынок закрыт', f'Откроется в {fmt_next_open()} (ваше время).<br>Анализ и сигналы — только при открытом рынке.')
            return
        res = out.get('res')
        if not out.get('ok') or not res or res.get('nodata'):
            if cur:
                self.display.show_message(sym, 'Нет данных', 'MetaTrader 5 не отдал котировки по этой паре. Проверьте, что терминал запущен.')
            return
        self.last_results[(sym, tf)] = res
        if cur:
            self.update_analytics(res)
            self.update_ai_board()
        extra = self._manual_extra(res, out.get('mtf') or [], out.get('nn'), out.get('nn_state'))
        res['reasons'] = (extra + list(res.get('reasons') or []))[:5]
        bid = self.real_time_data.get(sym, {}).get('bid', 0)
        if res['signal'] != 'NEUTRAL':
            data = self.signal_manager.add_signal(sym, tf, res, force=True)
            if data:
                self.tracker.register(sym, tf, res)
                self.radar[sym] = (data['type'], data['grade'])
                self.sound_manager.play(data['type'], data['grade'])
                self.rebuild_pairs_list()
                if cur:
                    self.display.show_active(data, bid)
                    self.chart.set_levels(data.get('plan'))
                d = data.get('digits', 5)
                self.statusBar().showMessage(f"РУЧНОЙ АНАЛИЗ  {sym}  {tf}  {data['type']}  [{data['grade']}]  ·  "
                                             f"уверенность {data['strength']:.0%}  ·  {data['price']:.{d}f}")
                return
        self.manual_view[(sym, tf)] = {'res': res, 't': time.time()}
        if cur:
            self.display.show_verdict(sym, tf, res)
            self.chart.set_levels(None)
        self.statusBar().showMessage(f'РУЧНОЙ АНАЛИЗ  {sym}  {tf}  ·  чёткого сигнала нет')

    # ---------- темы оформления ----------
    def open_theme_picker(self):
        pk = ThemePicker(self, self.theme_key)
        pk.chosen.connect(lambda k: QTimer.singleShot(40, lambda: self.set_theme(k)))
        pk.adjustSize()
        b = self.theme_btn
        pos = b.mapToGlobal(QPoint(b.width() - pk.width(), -pk.height() - 8))
        pk.move(max(0, pos.x()), max(0, pos.y()))
        pk.show()

    def set_theme(self, key):
        if key not in THEMES or key == self.theme_key:
            return
        self.theme_key = key
        self.settings.setValue('theme', key)
        apply_theme_tokens(key)
        self._rebuild_ui()

    def _rebuild_ui(self):
        """Пересобирает интерфейс в новой палитре, сохраняя пару, таймфрейм и историю цены"""
        tf = self.timeframe_combo.currentText()
        ticks = list(self.chart.ticks)
        digits = self.chart.digits
        sym = self.current_symbol
        self.setStyleSheet(build_style())
        self._build_central()
        self.setStatusBar(QStatusBar())
        self._build_statusbar()
        self.tf_bar.set_current(tf)
        self.rebuild_pairs_list()
        self.symbol_label.setText(sym or '—')
        self.chart.ticks.extend(ticks)
        self.chart.set_digits(digits)
        self.chart_info.setText(f'{sym}  ·  {tf}')
        rt = self.real_time_data.get(sym)
        if rt:
            d = self.digits.get(sym, 3 if 'JPY' in sym.upper() else 5)
            self.price_widget.set_price(f"{rt['bid']:.{d}f}", 0)
            self.ask_label.setText(f"ASK  {rt['ask']:.{d}f}")
        self.dock_btn.set_mode(self.dock_mode)
        self.update_sound_button()
        self.update_clock()
        self.update_stats()
        self.refresh_display()
        self._apply_responsive(self.width())

    # --- верхняя панель ---
    def _build_topbar(self):
        bar = QFrame()
        bar.setObjectName('topbar')
        bar.setFixedHeight(74)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(12)

        self.top_lay = lay
        lay.addWidget(BrandMark())
        self.brand_box = QWidget()
        bt = QVBoxLayout(self.brand_box)
        bt.setSpacing(1)
        bt.setContentsMargins(0, 0, 0, 0)
        brand = QLabel('QUANTUM EDGE')
        brand.setFont(ui_font(17, QFont.Black, 2.4))
        brand.setStyleSheet(f'color: {C["tx"]};')
        sub = QLabel('ULTIMATE  ·  v5.0')
        sub.setFont(ui_font(10, QFont.Bold, 2.0))
        sub.setStyleSheet(f'color: {C["cyan"]};')
        bt.addStretch()
        bt.addWidget(brand)
        bt.addWidget(sub)
        bt.addStretch()
        lay.addWidget(self.brand_box)
        lay.addWidget(vline(40))

        sv = QVBoxLayout()
        sv.setSpacing(0)
        sv.addStretch()
        sv.addWidget(caption('ИНСТРУМЕНТ', px=9))
        self.symbol_label = QLabel('—')
        self.symbol_label.setFont(mono_font(26))
        self.symbol_label.setStyleSheet(f'color: {C["gold"]};')
        sv.addWidget(self.symbol_label)
        sv.addStretch()
        lay.addLayout(sv)

        self.price_widget = PriceTicker()
        lay.addWidget(self.price_widget)

        self.quote_box = QWidget()
        qv = QVBoxLayout(self.quote_box)
        qv.setContentsMargins(0, 0, 0, 0)
        qv.setSpacing(3)
        qv.addStretch()
        self.ask_label = mono_label('ASK  —', 12, C['tx2'], False)
        self.spread_label = mono_label('SPR  —', 12, C['tx2'], False)
        qv.addWidget(self.ask_label)
        qv.addWidget(self.spread_label)
        qv.addStretch()
        lay.addWidget(self.quote_box)
        lay.addWidget(vline(40))

        tv = QVBoxLayout()
        tv.setSpacing(3)
        tv.addStretch()
        tv.addWidget(caption('ТАЙМФРЕЙМ', px=9))
        self.tf_bar = TfBar(self.TFS, 0)
        self.tf_bar.currentTextChanged.connect(self.on_timeframe_changed)
        self.timeframe_combo = self.tf_bar          # совместимость: currentText()
        tv.addWidget(self.tf_bar)
        tv.addStretch()
        lay.addLayout(tv)
        lay.addStretch()

        # ИИ-СЕТИ: сколько нейросетей сейчас голосуют (обновляется ai_timer)
        aip = QFrame()
        self.ai_pill = aip
        aip.setObjectName('pill')
        al = QHBoxLayout(aip)
        al.setContentsMargins(10, 6, 14, 6)
        al.setSpacing(2)
        self.ai_pill_led = LedDot(C['tx3'], 8)
        al.addWidget(self.ai_pill_led)
        ac = QVBoxLayout()
        ac.setSpacing(0)
        ac.addWidget(caption('ИИ-СЕТИ', px=9))
        self.ai_pill_val = QLabel('—')
        self.ai_pill_val.setFont(ui_font(13, QFont.Bold))
        self.ai_pill_val.setStyleSheet(f'color: {C["tx"]};')
        ac.addWidget(self.ai_pill_val)
        al.addLayout(ac)
        aip.setToolTip('Сколько нейросетей сейчас дали направление (из всех активных).\n'
                       'Облачные GPT + локальные сети (MLP, ESN, ELM) + ML-модель.')
        lay.addWidget(aip)

        # ДО ПЕРЕХОДА: мини-отсчёт до ближайшего открытия/закрытия сессии (обновляется ses_timer)
        nxp = QFrame()
        self.next_pill = nxp
        nxp.setObjectName('pill')
        nl = QHBoxLayout(nxp)
        nl.setContentsMargins(10, 6, 14, 6)
        nl.setSpacing(2)
        ncv = QVBoxLayout()
        ncv.setSpacing(0)
        ncv.addWidget(caption('ДО ПЕРЕХОДА', px=9))
        self.next_pill_val = QLabel('—')
        self.next_pill_val.setFont(mono_font(13, True))
        self.next_pill_val.setStyleSheet(f'color: {C["cyan"]};')
        ncv.addWidget(self.next_pill_val)
        nl.addLayout(ncv)
        nxp.setToolTip('Ближайшее событие: открытие или закрытие торговой сессии.\n'
                       'Полные данные — в карточке «ТОРГОВЫЕ СЕССИИ» ниже.')
        lay.addWidget(nxp)

        sess = QFrame()
        self.sess_pill = sess
        sess.setObjectName('pill')
        sl = QHBoxLayout(sess)
        sl.setContentsMargins(10, 6, 14, 6)
        sl.setSpacing(2)
        self.session_led = LedDot(C['tx3'], 8)
        sl.addWidget(self.session_led)
        sc = QVBoxLayout()
        sc.setSpacing(0)
        sc.addWidget(caption('СЕССИЯ', px=9))
        self.session_label = QLabel('—')
        self.session_label.setFont(ui_font(13, QFont.Bold))
        self.session_label.setStyleSheet(f'color: {C["tx"]};')
        sc.addWidget(self.session_label)
        sl.addLayout(sc)
        lay.addWidget(sess)

        self.clock_box = QWidget()
        clk = QVBoxLayout(self.clock_box)
        clk.setContentsMargins(0, 0, 0, 0)
        clk.setSpacing(0)
        clk.addStretch()
        self.clock_label = QLabel('--:--:--')
        self.clock_label.setFont(mono_font(21))
        self.clock_label.setStyleSheet(f'color: {C["tx"]};')
        self.clock_label.setAlignment(Qt.AlignRight)
        self.utc_label = mono_label('UTC --:--', 11, C['tx3'], False)
        self.utc_label.setAlignment(Qt.AlignRight)
        clk.addWidget(self.clock_label)
        clk.addWidget(self.utc_label)
        clk.addStretch()
        lay.addWidget(self.clock_box)

        self.sound_btn = QPushButton('ЗВУК  ВКЛ')
        self.sound_btn.setObjectName('soundBtn')
        self.sound_btn.setCursor(Qt.PointingHandCursor)
        self.sound_btn.setFixedHeight(36)
        self.sound_btn.clicked.connect(self.toggle_sound)
        lay.addWidget(self.sound_btn)

        # мини-статус для узкого окна: две лампочки — сессия и связь с MT5
        self.mini_box = QFrame()
        self.mini_box.setObjectName('pill')
        ml = QHBoxLayout(self.mini_box)
        ml.setContentsMargins(8, 5, 10, 5)
        ml.setSpacing(2)
        self.mini_ses_led = LedDot(C['tx3'], 7)
        self.mini_conn_led = LedDot(C['buy'] if getattr(self.feed, 'ok', False) else C['sell'], 7)
        ml.addWidget(self.mini_ses_led)
        ml.addWidget(caption('СЕС', C['tx2'], 9))
        ml.addSpacing(4)
        ml.addWidget(self.mini_conn_led)
        ml.addWidget(caption('MT5', C['tx2'], 9))
        lay.addWidget(self.mini_box)

        con = QFrame()
        self.conn_pill = con
        con.setObjectName('pill')
        cl = QHBoxLayout(con)
        cl.setContentsMargins(10, 6, 14, 6)
        cl.setSpacing(2)
        ok = bool(getattr(self.feed, 'ok', False))
        self.conn_led = LedDot(C['buy'] if ok else C['sell'], 8)
        cl.addWidget(self.conn_led)
        cc = QVBoxLayout()
        cc.setSpacing(0)
        cc.addWidget(caption('MT5', px=9))
        self.conn_label = QLabel('LIVE' if ok else 'OFFLINE')
        self.conn_label.setFont(ui_font(13, QFont.Bold))
        self.conn_label.setStyleSheet(f'color: {C["buy"] if ok else C["sell"]};')
        cc.addWidget(self.conn_label)
        cl.addLayout(cc)
        lay.addWidget(con)
        self.dock_btn = DockButton()
        self.dock_btn.set_mode(self.dock_mode)
        self.dock_btn.clicked.connect(self.cycle_dock)
        lay.addWidget(self.dock_btn)
        return bar

    # --- список инструментов ---
    def _build_watchlist(self):
        card, lay = make_card('ИНСТРУМЕНТЫ')
        self.watch_card = card
        card.setFixedWidth(250)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText('Поиск инструмента…')
        self.search_input.textChanged.connect(self.filter_symbols)
        lay.addWidget(self.search_input)

        self.pairs_list = QListWidget()
        self.pairs_list.setItemDelegate(PairDelegate(self.pairs_list))
        self.pairs_list.setMouseTracking(True)
        self.pairs_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.pairs_list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.pairs_list.currentItemChanged.connect(self.on_pair_selected)
        lay.addWidget(self.pairs_list, 1)

        self.quick_box = QWidget()
        ql = QVBoxLayout(self.quick_box)
        ql.setContentsMargins(0, 0, 0, 0)
        ql.setSpacing(10)
        ql.addWidget(hline())
        ql.addWidget(caption('БЫСТРЫЙ ДОСТУП'))
        grid = QGridLayout()
        grid.setSpacing(6)
        i = 0
        for pair in CONFIG['watch_pairs']:
            m = [s for s in self.all_symbols if s.upper().startswith(pair)]
            if m:
                btn = QPushButton(pair)
                btn.setObjectName('chip')
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(lambda checked, p=m[0]: self.select_pair(p))
                grid.addWidget(btn, i // 3, i % 3)
                i += 1
        ql.addLayout(grid)
        lay.addWidget(self.quick_box)
        self.pairs_count = mono_label('', 11, C['tx3'], False)
        self.pairs_count.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.pairs_count)
        return card

    # --- центральная карточка «ИИ НЕЙРОСЕТИ»: голоса всех сетей + сводка ---
    def _build_ai_board(self):
        self.ai_status = mono_label('ОЖИДАНИЕ', 11, C['tx3'], False)
        self.ai_status.setWordWrap(True)
        card, lay = make_card('ИИ НЕЙРОСЕТИ', self.ai_status, margins=(16, 12, 16, 14), spacing=12)
        self.ai_board = card
        self.ai_nets = NetBars()
        lay.addWidget(self.ai_nets, 1)
        col = QGridLayout()
        col.setHorizontalSpacing(10)
        col.setVerticalSpacing(10)
        self.tile_ai_verdict = ContextTile('ВЕРДИКТ СЕТЕЙ')
        self.tile_ai_verdict.setToolTip('Итог взвешенного голосования всех нейросетей ансамбля.')
        self.tile_ai_count = ContextTile('СЕТЕЙ АКТИВНО')
        self.tile_ai_count.setToolTip('Сколько сетей дали направленный голос из всех опрошенных.')
        self.tile_ai_when = ContextTile('ПОСЛЕДНИЙ АНАЛИЗ')
        self.tile_ai_when.setToolTip('Время последнего опроса сетей по выбранной паре и таймфрейму.')
        self.tile_ai_mode = ContextTile('РЕЖИМ')
        self.tile_ai_mode.setToolTip('ЧИСТЫЙ ИИ — анализируют только нейросети.\nСОВЕТНИК — нейросети помогают основным модулям.')
        col.addWidget(self.tile_ai_verdict, 0, 0)
        col.addWidget(self.tile_ai_count, 0, 1)
        col.addWidget(self.tile_ai_when, 1, 0)
        col.addWidget(self.tile_ai_mode, 1, 1)
        lay.addLayout(col)
        return card

    def _ai_local_votes(self, key):
        """Голоса локальных сетей (MLP/ESN/ELM) для выбранной пары."""
        out = []
        pr = self.nn.last.get(key)
        if pr and pr.get('state') == 'ok':
            for nt in pr.get('nets') or []:
                if nt.get('active'):
                    out.append({'label': nt['label'], 'w': 0.8,
                                'dir': 1 if nt['p'] >= 0.5 else -1,
                                'conf': max(0.05, min(0.9, abs(nt['p'] - 0.5) * 2)),
                                'reasons': [], 'kind': 'local'})
        return out

    @staticmethod
    def _ai_bar(v):
        conf = max(0.0, min(1.0, float(v.get('conf', 0))))
        d = v.get('dir', 0)
        p = 0.5 + 0.5 * conf if d > 0 else 0.5 - 0.5 * conf if d < 0 else 0.5
        return {'label': v.get('label', '?'), 'p': p, 'acc': conf, 'active': bool(d)}

    def update_ai_board(self):
        if not hasattr(self, 'ai_nets'):
            return
        sym, tf = self.current_symbol, self.timeframe_combo.currentText()
        key = (sym, tf)
        votes, errors, updated = [], [], '—'
        try:
            if self.ai_mode:
                self.tile_ai_mode.set('ИИ НЕЙРОСЕТИ', 'ансамбль: облачные GPT + локальные сети', C['cyan'])
                ai = self.cloud.last.get(key)
                if ai:
                    votes.extend(ai.get('nets') or [])
                    errors = ai.get('errors') or []
                    updated = datetime.fromtimestamp(ai.get('at', time.time())).strftime('%H:%M:%S')
                votes.extend(self._ai_local_votes(key))
                if self._manual_busy:
                    self.ai_status.setText('ОПРАШИВАЮ СЕТИ…')
                    self.ai_status.setStyleSheet(f'color: {C["cyan"]};')
                elif votes:
                    self.ai_status.setText('ОБНОВЛЕНО ' + updated)
                    self.ai_status.setStyleSheet(f'color: {C["tx3"]};')
                else:
                    self.ai_status.setText('ОЖИДАНИЕ — НАЖМИТЕ «АНАЛИЗИРОВАТЬ РЫНОК»')
                    self.ai_status.setStyleSheet(f'color: {C["tx3"]};')
            else:
                self.tile_ai_mode.set('СОВЕТНИК', 'нейросети помогают 22 модулям', C['gold'])
                if self.nn.enabled:
                    votes.extend(self._ai_local_votes(key))
                res = self.last_results.get(key)
                ml = (res or {}).get('ml') or {}
                if ml.get('state') == 'ok':
                    votes.append({'label': 'ML-модель', 'w': 1.0,
                                  'dir': 1 if ml['p_up'] > ml['p_dn'] else -1,
                                  'conf': min(0.9, max(0.05, abs(ml['p_up'] - ml['p_dn']) * 2)),
                                  'reasons': [], 'kind': 'local'})
                if not self.nn.enabled:
                    self.ai_status.setText('ВКЛЮЧИТЕ ТУМБЛЕР «ИИ НЕЙРОСЕТИ»')
                    self.ai_status.setStyleSheet(f'color: {C["tx3"]};')
                elif votes:
                    self.ai_status.setText('ГОЛОСА СЕТЕЙ · LIVE')
                    self.ai_status.setStyleSheet(f'color: {C["buy"]};')
                elif self.nn.status(key) == 'training':
                    self.ai_status.setText('ОБУЧЕНИЕ ЛОКАЛЬНЫХ СЕТЕЙ…')
                    self.ai_status.setStyleSheet(f'color: {C["cyan"]};')
                else:
                    self.ai_status.setText('СЕТИ ГОТОВЯТСЯ — ЖДЁМ ДАННЫХ')
                    self.ai_status.setStyleSheet(f'color: {C["tx3"]};')

            if votes:
                verdict = aggregate_ai_votes(votes, None)
                n_act = sum(1 for v in votes if v.get('dir'))
                if verdict['dir'] > 0:
                    pct = verdict['p_up'] * 100
                    self.tile_ai_verdict.set(f'▲ ВВЕРХ {pct:.0f}%', f'класс {verdict["grade"]}', C['buy'])
                elif verdict['dir'] < 0:
                    pct = (1 - verdict['p_up']) * 100
                    self.tile_ai_verdict.set(f'▼ ВНИЗ {pct:.0f}%', f'класс {verdict["grade"]}', C['sell'])
                elif verdict['state'] == 'no_quorum':
                    self.tile_ai_verdict.set('● БЕЗ КВОРУМА', 'мало голосов сетей', C['warn'])
                else:
                    self.tile_ai_verdict.set('● НЕЙТРАЛЬНО', 'консенсуса нет', C['tx3'])
                ec = ' · ошибки: ' + str(len(errors)) if errors else ''
                self.tile_ai_count.set(f'{n_act} / {len(votes)}', 'дали направление' + ec,
                                       C['cyan'] if n_act else C['tx3'])
                self.ai_nets.set_nets([self._ai_bar(v) for v in votes])
            else:
                self.tile_ai_verdict.set('—', 'нет данных', C['tx3'])
                self.tile_ai_count.set('0 / 0', 'сети не отвечали', C['tx3'])
                self.ai_nets.set_nets([])
            self.tile_ai_when.set(updated, f'{sym or "—"} · {tf}', C['tx'] if updated != '—' else C['tx3'])
            tip = ('\n'.join(errors[:4]) if errors else 'Ошибок опроса нет')
            self.tile_ai_count.setToolTip(tip)
            if hasattr(self, 'ai_pill_val'):
                if votes:
                    n_top = sum(1 for v in votes if v.get('dir'))
                    self.ai_pill_val.setText(f'{n_top} / {len(votes)}')
                    self.ai_pill_val.setStyleSheet(f'color: {C["cyan"] if n_top else C["tx2"]};')
                    self.ai_pill_led.set_color(C['buy'] if n_top else C['tx3'])
                elif self.ai_mode and self._manual_busy:
                    self.ai_pill_val.setText('ОПРОС…')
                    self.ai_pill_val.setStyleSheet(f'color: {C["cyan"]};')
                    self.ai_pill_led.set_color(C['cyan'])
                else:
                    self.ai_pill_val.setText('ОЖИДАНИЕ')
                    self.ai_pill_val.setStyleSheet(f'color: {C["tx3"]};')
                    self.ai_pill_led.set_color(C['tx3'])
        except Exception as e:
            logger.debug(f'ai board: {e}')

    # --- сервисные объекты прежнего графика (блок «Котировки» удалён) ---
    def _build_chart_card(self):
        self.chart_info = mono_label('', 11, C['tx3'], False)
        self.cond_label = QLabel('')
        self.cond_label.setTextFormat(Qt.RichText)
        self.chart = TickChart()

    # --- скрытые сервисные блоки: логика обновлений сохранена, интерфейс скрыт ---
    def _build_side_panel(self):
        panel = QWidget()
        self.intel_panel = IntelPanel()
        self.intel_panel.pair_picked.connect(self.select_pair)
        self.nn_panel = NNPanel()
        panel.hide()
        return panel

    # --- торговые сессии: обратный отсчёт до перехода + шкала ---
    def _build_session_card(self):
        self.ses_updated = mono_label('', 11, C['tx3'], False)
        card, lay = make_card('ТОРГОВЫЕ СЕССИИ', self.ses_updated, margins=(14, 10, 14, 10), spacing=8)
        top = QHBoxLayout()
        top.setSpacing(10)
        self.tile_ses_left = ContextTile('ДО БЛИЖАЙШЕГО ПЕРЕХОДА')
        self.tile_ses_left.setToolTip('Обратный отсчёт до открытия или закрытия ближайшей торговой сессии (UTC).\nОтсчёт обновляется каждую секунду.')
        self.tile_ses_left.val.setFont(mono_font(22))
        self.tile_ses_open = ContextTile('СЕЙЧАС АКТИВНЫ')
        self.tile_ses_open.setToolTip('Открытые сейчас торговые сессии и качество ликвидности.\nПересечение двух сессий — самая активная ликвидность.\nРынок открыт с воскресенья 17:00 до пятницы 17:00 по Нью-Йорку.')
        for t in (self.tile_ses_left, self.tile_ses_open):
            top.addWidget(t, 1)
        lay.addLayout(top)
        self.ses_strip = SessionStrip()
        self.ses_strip.setToolTip('Шкала в UTC: цветные полосы — торговые сессии, вертикальная линия — текущее время.\nСидней 07–16, Токио 09–18, Лондон 08–17, Нью-Йорк 08–17 (местное время).')
        lay.addWidget(self.ses_strip)
        self.ses_next = QLabel()
        self.ses_next.setTextFormat(Qt.RichText)
        self.ses_next.setWordWrap(True)
        self.ses_next.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.ses_next.hide()                        # перечень переходов скрыт, поле сохранено
        return card

    def _session_data(self, now):
        """Полосы сессий в UTC и отсортированный список ближайших переходов"""
        lanes, events = [], []
        colmap = {'SYD': C['acc2'], 'TOK': C['gold'], 'LON': C['cyan'], 'NY': C['buy']}
        for key, name, zone, a, b in SESSIONS:
            pts = sorted(_sess_point(now, zone, a, d) for d in (-1, 0, 1)) + \
                  sorted(_sess_point(now, zone, b, d) for d in (-1, 0, 1))
            pts.sort()
            segs = [(pts[i], pts[i + 1]) for i in range(0, len(pts) - 1, 2) if pts[i + 1] > pts[i]]
            lanes.append({'key': key, 'name': name, 'color': colmap[key], 'segs': segs})
            for d in (-1, 0, 1):
                events.append((_sess_point(now, zone, a, d), 'open', name))
                events.append((_sess_point(now, zone, b, d), 'close', name))
        events = [e for e in events if e[0] > now]
        events.sort(key=lambda e: e[0])
        return lanes, events

    def update_sessions(self):
        if not hasattr(self, 'ses_strip'):
            return
        try:
            now = _as_utc(None)
            lanes, events = self._session_data(now)
            self.ses_strip.set_data(now, lanes)
            names = {k: n for k, n, *_ in SESSIONS}
            opened = open_sessions(now)
            if market_open(now):
                q = _QUALITY.get(frozenset(opened), 0.60)
                if opened:
                    act = ' + '.join(names[k] for k in ('SYD', 'TOK', 'LON', 'NY') if k in opened)
                    sub = ('пересечение сессий · ' if len(opened) > 1 else 'рабочая сессия · ') + f'ликвидность {q * 100:.0f}%'
                    self.tile_ses_open.set(act, sub, C['buy'] if q >= 0.9 else C['cyan'])
                else:
                    self.tile_ses_open.set('—', f'низкая активность · ликвидность {q * 100:.0f}%', C['tx3'])
            else:
                nx = next_market_open()
                self.tile_ses_open.set('—', f'рынок закрыт · откроется через {fmt_hms(nx - now)}', C['warn'])
            if events:
                t0, kind0, name0 = events[0]
                word0 = 'открытия' if kind0 == 'open' else 'закрытия'
                self.tile_ses_left.set(fmt_hms(t0 - now), f'до {word0} сессии {name0}', C['cyan'])
                rows = []
                for t, kind, name in events[:4]:
                    word = 'открытие' if kind == 'open' else 'закрытие'
                    rows.append(sp(f'{t:%H:%M} UTC', C['tx'], True, True, 13) + '  ' + sp(esc(name), C['tx']) +
                                ' — ' + sp(word, C['tx2']) +
                                sp('  ·  через ' + fmt_hms(t - now), C['cyan'] if kind == 'open' else C['tx3'], False, True, 12))
                self.ses_next.setText(''.join(f'<div style="margin-top:4px">{r}</div>' for r in rows))
            else:
                self.tile_ses_left.set('—', 'нет данных', C['tx3'])
                self.ses_next.setText('')
            self.ses_updated.setText(datetime.now().strftime('ОБНОВЛЕНО %H:%M:%S'))
            if hasattr(self, 'next_pill_val'):
                if events:
                    t0, kind0, name0 = events[0]
                    keys = {n: k for k, n, *_ in SESSIONS}
                    k0 = keys.get(name0, '')
                    self.next_pill_val.setText(f'{k0} {fmt_hms(t0 - now)}')
                    col = C['cyan'] if kind0 == 'open' else C['tx2']
                    self.next_pill_val.setStyleSheet(f'color: {col};')
                else:
                    self.next_pill_val.setText('—')
                    self.next_pill_val.setStyleSheet(f'color: {C["tx3"]};')
        except Exception as e:
            logger.debug(f'sessions: {e}')

    # --- консенсус ---
    def _build_consensus_card(self):
        self.cons_count = mono_label('— / —', 14, C['tx2'])
        card, lay = make_card('КОНСЕНСУС МОДУЛЕЙ', self.cons_count, margins=(14, 10, 14, 10), spacing=10)
        self.bias = BiasBar()
        lay.addWidget(self.bias)
        self.modules_grid = ModuleGrid()          # растягивается на всю высоту блока
        lay.addWidget(self.modules_grid, 1)
        return card

    # --- контекст ---
    def _build_context_card(self):
        card, lay = make_card('РЫНОЧНЫЙ КОНТЕКСТ', margins=(14, 10, 14, 10), spacing=10)
        g = QGridLayout()
        g.setSpacing(10)
        self.tile_regime = ContextTile('РЕЖИМ РЫНКА')
        self.tile_htf = ContextTile('СТАРШИЙ ТФ')
        self.tile_session = ContextTile('ТОРГОВАЯ СЕССИЯ')
        self.tile_ml = ContextTile('ML-МОДЕЛЬ')
        self.tile_regime.setToolTip('Тип рынка: тренд, флэт, сжатие или всплеск волатильности.\nОт него зависят веса модулей анализа.')
        self.tile_htf.setToolTip('Направление тренда на старшем таймфрейме.\nСигналы по тренду старшего ТФ усиливаются, против — ослабляются.')
        self.tile_session.setToolTip('Зелёный — идёт основная торговая сессия (Сидней, Токио, Лондон, Нью-Йорк).\n«Высокая» — пересечение двух сессий, самая активная ликвидность.')
        self.tile_ml.setToolTip('Прогноз модели машинного обучения. «Нейтрально» — модель не нашла\nстатистического преимущества на проверочной выборке и не голосует.')
        g.addWidget(self.tile_regime, 0, 0)
        g.addWidget(self.tile_htf, 0, 1)
        g.addWidget(self.tile_session, 1, 0)
        g.addWidget(self.tile_ml, 1, 1)
        lay.addLayout(g, 1)
        lay.addSpacing(2)
        self.m_adx = MetricBar('Сила тренда')
        self.m_er = MetricBar('Чистота движения')
        self.m_vol = MetricBar('Волатильность')
        self.m_adx.setToolTip('ADX: ниже 20 — тренда нет (флэт), 25–40 — сильный тренд, выше 40 — очень сильный.')
        self.m_er.setToolTip('Доля «чистого» хода цены за 20 баров. Чем выше, тем меньше шума и откатов.')
        self.m_vol.setToolTip('Текущая волатильность относительно последних 100 баров.')
        for m in (self.m_adx, self.m_er, self.m_vol):
            lay.addWidget(m, 1)
        return card

    # --- строка состояния ---
    def _build_statusbar(self):
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.theme_btn = ThemeButton()
        self.theme_btn.set_label(THEMES[self.theme_key]['name'])
        self.theme_btn.clicked.connect(self.open_theme_picker)
        sb.addPermanentWidget(self.theme_btn)
        self.stats_label = QLabel('')
        self.stats_label.setTextFormat(Qt.RichText)
        self.stats_label.setFont(mono_font(11, False))
        self.stats_label.setStyleSheet('padding: 0 12px;')
        sb.addPermanentWidget(self.stats_label)
        box = QWidget()
        bl = QHBoxLayout(box)
        bl.setContentsMargins(6, 0, 12, 0)
        bl.setSpacing(0)
        self.scan_led = LedDot(C['buy'], 7)
        bl.addWidget(self.scan_led)
        self.scan_label = QLabel('СКАНИРОВАНИЕ  АКТИВНО')
        self.scan_label.setFont(ui_font(10, QFont.Bold, 1.2))
        self.scan_label.setStyleSheet(f'color: {C["buy"]};')
        bl.addWidget(self.scan_label)
        sb.addPermanentWidget(box)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply_responsive(self.width())

    def showEvent(self, e):
        super().showEvent(e)
        if self._pending_rect is not None:
            QTimer.singleShot(0, self._fit_frame)

    # ---------- положение окна: половина экрана ----------
    def dock(self, mode):
        """left / right — ровно половина доступной области экрана (чуть шире), full — большое окно"""
        scr = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
        if scr is None:
            return
        g = scr.availableGeometry()
        half = g.width() // 2
        extra = 10
        if mode == 'left':
            rect = QRect(g.left(), g.top(), half + extra, g.height())
        elif mode == 'right':
            rect = QRect(g.right() - half - extra + 1, g.top(), half + extra, g.height())
        else:
            rect = QRect(g.left() + 40, g.top() + 30, min(1600, g.width() - 80), min(960, g.height() - 60))
        self.dock_mode = mode
        self.settings.setValue('dock', mode)
        if hasattr(self, 'dock_btn'):
            self.dock_btn.set_mode(mode)
        if self.isMaximized():
            self.showNormal()
        self._pending_rect = rect
        self.setGeometry(rect)
        if self.isVisible():
            QTimer.singleShot(0, self._fit_frame)

    def _fit_frame(self):
        """Учитываем рамку и заголовок окна, чтобы окно в точности заняло нужную область"""
        r = self._pending_rect
        if r is None:
            return
        fg, cg = self.frameGeometry(), self.geometry()
        dx, dy = cg.x() - fg.x(), cg.y() - fg.y()
        dw, dh = fg.width() - cg.width(), fg.height() - cg.height()
        self.setGeometry(r.x() + dx, r.y() + dy, r.width() - dw, r.height() - dh)
        self._pending_rect = None

    def cycle_dock(self):
        order = ['left', 'right', 'full']
        self.dock(order[(order.index(self.dock_mode) + 1) % 3])

    # ---------- адаптивность ----------
    def _apply_responsive(self, w):
        compact = w < 1100
        self._set_compact(compact)
        if compact:
            self.watch_card.setFixedWidth(172)
        else:
            self.watch_card.setFixedWidth(214 if w < 1420 else 250)
        wide = (not compact) and w >= 1440
        self.brand_box.setVisible(not compact)
        self.clock_box.setVisible(not compact)
        self.quote_box.setVisible(w >= 1580)
        self.utc_label.setVisible(w >= 1300)
        self.sess_pill.setVisible(wide)
        self.conn_pill.setVisible(wide)
        self.mini_box.setVisible(not wide)
        self.ai_pill.setVisible(not compact)
        self.next_pill.setVisible(wide)

    def _set_compact(self, on):
        if on == self.compact:
            return
        self.compact = on
        self.quick_box.setVisible(not on)
        self.top_lay.setSpacing(8 if on else 12)
        self.symbol_label.setFont(mono_font(22 if on else 26))
        self.mode_tabs.setFixedWidth(150 if on else 176)
        self.analyze_btn.setMinimumWidth(150 if on else 210)
        self.price_widget.set_compact(on)
        self.tf_bar.set_compact(on)
        self.modules_grid.set_compact(on)
        self.update_sound_button()

    # ---------- список пар с «радаром» ----------
    def rebuild_pairs_list(self):
        cur = self.current_symbol
        self.pairs_list.blockSignals(True)
        self.pairs_list.clear()
        for s in self.filtered_symbols:
            it = QListWidgetItem(s)
            it.setData(Qt.UserRole, s)
            it.setData(Qt.UserRole + 1, self.radar.get(s))
            self.pairs_list.addItem(it)
            if s == cur:
                self.pairs_list.setCurrentItem(it)
        self.pairs_list.blockSignals(False)
        self.pairs_count.setText(f'ВСЕГО: {len(self.filtered_symbols)}')

    def filter_symbols(self, text):
        t = text.upper().strip()
        self.filtered_symbols = [s for s in self.all_symbols if t in s.upper()] if t else self.all_symbols.copy()
        self.rebuild_pairs_list()

    def select_pair(self, pair):
        if pair in self.all_symbols:
            self.current_symbol = pair
            self.rebuild_pairs_list()
            self.apply_focus()

    def on_pair_selected(self, item, prev=None):
        if item is None:
            return
        sym = item.data(Qt.UserRole) or item.text().split()[0]
        if sym == self.current_symbol:
            return
        self.current_symbol = sym
        self.apply_focus()

    def on_timeframe_changed(self, text):
        self.apply_focus()

    # ---------- работа с потоком ----------
    def apply_focus(self):
        if not self.current_symbol:
            return
        tf = self.timeframe_combo.currentText()
        self.symbol_label.setText(self.current_symbol)
        self.price_widget.set_waiting()
        self.ask_label.setText('ASK  —')
        self.spread_label.setText('SPR  —')
        self.chart.reset()
        self.chart_info.setText(f'{self.current_symbol}  ·  {tf}')
        self.worker.set_focus(self.current_symbol, tf)
        self.refresh_display()

    def refresh_display(self):
        sym = self.current_symbol
        tf = self.timeframe_combo.currentText()
        bid = self.real_time_data.get(sym, {}).get('bid', 0)
        if not market_open():
            self.update_analytics(None)
            self.chart.set_levels(None)
            self.display.show_message(sym, 'Рынок закрыт', f'Откроется в {fmt_next_open()} (ваше время).<br>'
                                      'Анализ и сигналы — только при открытом рынке.')
            return
        active = self.signal_manager.get_active(sym)
        res = self.last_results.get((sym, tf))
        good = res if (res and not res.get('nodata')) else None
        self.update_analytics(good)
        if active:
            self.chart.set_levels(active.get('plan'))
            self.display.show_active(active, bid)
            return
        self.chart.set_levels(None)
        if not self.auto_mode:
            v = self.manual_view.get((sym, tf))
            if v and time.time() - v['t'] < 600:
                self.display.show_verdict(sym, tf, v['res'])
            else:
                self.display.show_message(sym, 'Ручной режим', 'Нажмите «АНАЛИЗИРОВАТЬ РЫНОК» — программа проверит все системы '
                                          'и выдаст направление входа с обоснованием.')
            return
        if good:
            self.display.show_neutral(sym, good, bid, tf)
        elif not getattr(self.feed, 'ok', False):
            self.display.show_message(sym, 'MetaTrader 5 не подключён',
                                      'Запустите терминал MT5 и войдите в счёт, затем перезапустите бота.<br>'
                                      'Сигналы строятся только по реальным котировкам из MT5.')
        elif res and res.get('nodata'):
            self.display.show_message(sym, 'Нет данных', 'MetaTrader 5 не отдаёт котировки по этой паре.<br>'
                                      'Проверьте, что терминал запущен и символ доступен.')
        else:
            self.display.show_message(sym, 'Анализ…', 'Загружаю историю и считаю все модули')

    def on_tick(self, sym, bid, ask):
        old = self.real_time_data.get(sym, {}).get('bid', bid)
        self.real_time_data[sym] = {'bid': bid, 'ask': ask, 'time': datetime.now()}
        if sym != self.current_symbol:
            return
        d = self.digits.get(sym, 3 if 'JPY' in sym.upper() else 5)
        direction = 1 if bid > old else -1 if bid < old else 0
        self.price_widget.set_price(f'{bid:.{d}f}', direction)
        self.ask_label.setText(f'ASK  {ask:.{d}f}')
        self.spread_label.setText(f'SPR  {max(0.0, ask - bid) / pip_size(d):.1f} п.')
        self.chart.set_digits(d)
        self.chart.push(bid)

    def on_result(self, sym, tf, res):
        if not market_open():
            return
        self.last_results[(sym, tf)] = res
        if res is None:
            return
        if 'digits' in res:
            self.digits[sym] = res['digits']
        is_cur = (sym == self.current_symbol and tf == self.timeframe_combo.currentText())
        if res.get('nodata'):
            if is_cur and not self.signal_manager.get_active(sym):
                self.refresh_display()
            return
        if is_cur:
            self.update_analytics(res)
            self.update_ai_board()
        if res['signal'] != 'NEUTRAL':
            data = self.signal_manager.add_signal(sym, tf, res)
            if data:
                self.tracker.register(sym, tf, res)
                self.radar[sym] = (data['type'], data['grade'])
                if sym == self.current_symbol:      # звук — только по выбранной паре
                    self.sound_manager.play(data['type'], data['grade'])
                self.rebuild_pairs_list()
                if sym == self.current_symbol:
                    self.display.show_active(data, self.real_time_data.get(sym, {}).get('bid', 0))
                    self.chart.set_levels(data.get('plan'))
                d = data.get('digits', 5)
                self.statusBar().showMessage(
                    f"СИГНАЛ  {sym}  {tf}  {data['type']}  [{data['grade']}]  ·  уверенность {data['strength']:.0%}  ·  "
                    f"{data['price']:.{d}f}")
                return
        if is_cur and not self.signal_manager.get_active(sym):
            self.display.show_neutral(sym, res, self.real_time_data.get(sym, {}).get('bid', 0), tf)
            self.statusBar().showMessage(
                f"{sym}  {tf}  ·  {res['regime']['label']}  ·  готовность {res['strength']:.0%}")

    # ---------- аналитика (консенсус, контекст) ----------
    def update_analytics(self, res):
        if not res:
            self.bias.set_data(0, 0)
            self.modules_grid.set_states({})
            self.cons_count.setText('— / —')
            self.cons_count.setStyleSheet(f'color: {C["tx3"]};')
            for t in (self.tile_regime, self.tile_htf, self.tile_session, self.tile_ml):
                t.set('—', '')
            for m in (self.m_adx, self.m_er, self.m_vol):
                m.set_value('—', 0, C['tx3'])
            return
        try:
            vs = res.get('vote_summary') or {}
            self.bias.set_data(float(vs.get('buy_ratio', 0)), float(vs.get('sell_ratio', 0)))
            lean_dir = (res.get('lean') or {}).get('dir', 0)
            aligned = set(res.get('aligned') or [])
            active = set(vs.get('active_strategies') or [])
            states = {}
            if lean_dir:
                for n in MODULES:
                    states[n] = lean_dir if n in aligned else (-lean_dir if n in active else 0)
            self.modules_grid.set_states(states, res.get('weights'))
            total = res.get('modules_total', len(MODULES))
            self.cons_count.setText(f'{len(aligned)} / {total}')
            cc = (C['buy'] if lean_dir > 0 else C['sell']) if aligned else C['tx3']
            self.cons_count.setStyleSheet(f'color: {cc};')

            rg = res['regime']
            rc = {'Флэт': C['gold'], 'Сжатие': C['warn'], 'Высокая волатильность': C['sell']}.get(rg['label'], C['cyan'])
            desc = {'TREND': 'направленное движение', 'RANGE': 'боковое движение',
                    'SQUEEZE': 'сжатие волатильности', 'VOLATILE': 'всплеск волатильности'}.get(rg['name'], '')
            self.tile_regime.set(rg['label'], desc, rc)

            tf = self.timeframe_combo.currentText()
            mtf = res.get('mtf')
            if mtf is None:
                self.tile_htf.set('нет данных', HTF_MAP.get(tf, ''), C['tx3'])
            elif mtf['dir'] > 0:
                self.tile_htf.set('▲ ВВЕРХ', f"{HTF_MAP.get(tf, '')}  ·  ADX {mtf['adx']:.0f}", C['buy'])
            elif mtf['dir'] < 0:
                self.tile_htf.set('▼ ВНИЗ', f"{HTF_MAP.get(tf, '')}  ·  ADX {mtf['adx']:.0f}", C['sell'])
            else:
                self.tile_htf.set('● ФЛЭТ', f"{HTF_MAP.get(tf, '')}  ·  ADX {mtf['adx']:.0f}", C['tx2'])

            ses = res['session']
            keys = ses.get('sessions') or []
            if not ses.get('open', True):
                self.tile_session.set('ЗАКРЫТА', 'рынок закрыт до воскресенья', C['sell'])
            elif len(keys) >= 2:
                self.tile_session.set('ВЫСОКАЯ', ses.get('name', ''), C['buy'])
            elif keys:
                self.tile_session.set('АКТИВНА', ses.get('name', ''), C['buy'])
            else:
                self.tile_session.set('ТИХО', 'основные сессии закрыты', C['warn'])

            ml = res.get('ml') or {}
            st = ml.get('state')
            if st == 'ok':
                up = ml['p_up'] > ml['p_dn']
                self.tile_ml.set(f"{'▲' if up else '▼'} {max(ml['p_up'], ml['p_dn']) * 100:.0f}%",
                                 'вероятность роста' if up else 'вероятность падения', C['buy'] if up else C['sell'])
            elif st == 'training':
                self.tile_ml.set('ОБУЧЕНИЕ', 'идёт в фоне', C['cyan'])
            elif st == 'no_edge':
                self.tile_ml.set('НЕЙТРАЛЬНО', 'нет преимущества', C['tx2'])
            else:
                self.tile_ml.set('ВЫКЛ', '', C['tx3'])

            adx, er, ar = float(rg['adx']), float(rg['er']), float(rg['atr_rank'])
            w_adx = 'нет тренда' if adx < 20 else 'умеренный' if adx < 25 else 'сильный' if adx < 40 else 'очень сильный'
            w_er = 'шум' if er < 0.20 else 'умеренное' if er < 0.40 else 'чистое'
            w_vol = 'низкая' if ar < 0.30 else 'нормальная' if ar < 0.70 else 'повышенная' if ar < 0.90 else 'экстремальная'
            self.m_adx.set_value(f'{adx:.0f} · {w_adx}', adx / 50, C['cyan'] if adx >= 23 else C['tx3'])
            self.m_er.set_value(f'{er:.2f} · {w_er}', er, C['cyan'] if er > 0.30 else C['tx3'])
            self.m_vol.set_value(f'{ar * 100:.0f}% · {w_vol}', ar,
                                 C['warn'] if ar > 0.8 else C['gold'] if ar > 0.5 else C['cyan'])
        except Exception as e:
            logger.debug(f'analytics: {e}')

    # ---------- время и пары / риск ----------
    def update_intel(self):
        w = getattr(self, 'worker', None)
        intel = getattr(w, 'intel', None)
        if intel is None or not hasattr(self, 'intel_panel'):
            return
        try:
            utc = datetime.now(timezone.utc)
            syms = list(dict.fromkeys(([self.current_symbol] if self.current_symbol else []) + list(getattr(self, 'scan_symbols', []))))
            live = {}
            for s in syms:
                rt = self.real_time_data.get(s)
                if rt and rt['ask'] >= rt['bid']:
                    d = self.digits.get(s, 3 if 'JPY' in s.upper() else 5)
                    live[s] = (rt['ask'] - rt['bid']) / pip_size(d)
            closed = not market_open(utc)
            rows = [] if closed else intel.rank_now(syms, utc, live, self.radar)
            cur = self.current_symbol
            row_c = next((r for r in rows if r['sym'] == cur), None)
            if closed:
                self.cond_label.setText(sp('РЫНОК ЗАКРЫТ', C['warn'], True, False, 10))
            elif row_c:
                word, wc = score_word(row_c['score'])
                self.cond_label.setText(sp('УСЛОВИЯ  ', C['tx3'], True, False, 10) + sp(word, wc, True, False, 11) +
                                        sp(f"  {row_c['score'] * 100:.0f}%", wc, True, True, 11))
            sc, src, prof = intel.scores(cur, utc) if cur else (None, '', None)
            wins, low = intel.best_windows(cur, utc) if cur else ([], [])
            pen, cautions = time_caution(utc)
            note = ''
            if closed:
                note = f'РЫНОК ЗАКРЫТ · откроется {fmt_next_open()}'
                cautions = [('info', f'Рынок закрыт — откроется {fmt_next_open()} (ваше время)', '')]
            self.intel_panel.update_data(rows, cur, cur or '—', sc, wins, low, prof, src, cautions,
                                         [] if closed else upcoming_events(utc), utc, note)
        except Exception as e:
            logger.debug(f'update_intel: {e}')

    def update_nn(self):
        if not hasattr(self, 'nn_panel'):
            return
        try:
            sym, tf = self.current_symbol, self.timeframe_combo.currentText()
            key = (sym, tf)
            if self.ai_mode:
                ai = self.cloud.last.get(key)
                if ai:
                    verdict = aggregate_ai_votes(ai.get('nets') or [], self.nn.last.get(key))
                    self.nn_panel.update_ai(sym, tf, ai, verdict)
                else:
                    self.nn_panel.show_message('ГОТОВ К ИИ-АНАЛИЗУ',
                                               'Режим «ЧИСТЫЙ ИИ» активен. Нажмите «АНАЛИЗИРОВАТЬ РЫНОК» — снимок рынка '
                                               'уйдёт в ансамбль нейросетей, а вернётся сигналом ↑/↓.', C['cyan'])
                return
            if not self.nn.enabled:
                self.nn_panel.show_message('СЕТИ ВЫКЛЮЧЕНЫ', 'Включите тумблер «НЕЙРОСЕТИ» над сигналом — четыре бесплатные нейросети обучатся на истории выбранной пары и начнут давать прогноз.')
                return
            if not market_open():
                self.nn_panel.show_message('РЫНОК ЗАКРЫТ', 'Прогнозы строятся только при открытом рынке.', C['warn'])
                return
            st = self.nn.status(key)
            pr = self.nn.last.get(key)
            if pr is None:
                if st == 'training':
                    self.nn_panel.show_message('ОБУЧЕНИЕ…', f'Сети обучаются на истории {sym} {tf}. Обычно меньше минуты.', C['cyan'], 'обучение')
                elif st == 'insufficient':
                    self.nn_panel.show_message('МАЛО ИСТОРИИ', 'Для обучения не хватает баров по этой паре и таймфрейму.', C['warn'])
                elif not self.auto_mode:
                    self.nn_panel.show_message('ГОТОВО К АНАЛИЗУ', 'Нажмите «АНАЛИЗИРОВАТЬ РЫНОК» — сети дадут прогноз вместе с остальными системами.')
                else:
                    self.nn_panel.show_message('ОЖИДАНИЕ ПРОГНОЗА…', 'Сети готовы, прогноз появится со следующей свечой.', C['cyan'])
                return
            self.nn_panel.update_pred(sym, tf, pr, training=(st == 'training'))
        except Exception as e:
            logger.debug(f'update_nn: {e}')

    # ---------- служебное ----------
    def update_clock(self):
        now = datetime.now()
        self.clock_label.setText(now.strftime('%H:%M:%S'))
        self.utc_label.setText('UTC ' + datetime.now(timezone.utc).strftime('%H:%M'))
        if self.current_symbol:
            s = session_info(self.current_symbol)
            self.session_label.setText(s['name'])
            if not s.get('open', True):
                lc = C['sell']
            elif s.get('sessions'):
                lc = C['buy']
            else:
                lc = C['warn']
            self.session_led.set_color(lc)
            self.mini_ses_led.set_color(lc)
            self.mini_box.setToolTip(f"Сессия: {s['name']}\nMT5: {'подключён' if getattr(self.feed, 'ok', False) else 'нет связи'}")

    def toggle_sound(self):
        self.sound_enabled = not self.sound_enabled
        self.sound_manager.toggle(self.sound_enabled)
        self.update_sound_button()

    def update_sound_button(self):
        pad = 10 if self.compact else 16
        if self.sound_enabled:
            self.sound_btn.setText('ЗВУК' if self.compact else 'ЗВУК  ВКЛ')
            self.sound_btn.setStyleSheet(
                f'QPushButton#soundBtn {{ background: {rgba(C["cyan"], 0.10)}; color: {C["cyan"]};'
                f'border: 1px solid {rgba(C["cyan"], 0.45)}; border-radius: 9px; padding: 0 {pad}px;'
                'font-weight: 700; font-size: 12px; }'
                f'QPushButton#soundBtn:hover {{ background: {rgba(C["cyan"], 0.18)}; }}')
        else:
            self.sound_btn.setText('ЗВУК ✕' if self.compact else 'ЗВУК  ВЫКЛ')
            self.sound_btn.setStyleSheet(
                f'QPushButton#soundBtn {{ background: {rgba(C["sell"], 0.08)}; color: {C["sell"]};'
                f'border: 1px solid {rgba(C["sell"], 0.40)}; border-radius: 9px; padding: 0 {pad}px;'
                'font-weight: 700; font-size: 12px; }'
                f'QPushButton#soundBtn:hover {{ background: {rgba(C["sell"], 0.16)}; }}')

    def update_stats(self):
        st = self.signal_manager.get_stats()
        perf = self.tracker.stats()
        parts = [sp('СИГНАЛОВ ', C['tx3']) + sp(str(st['total']), C['tx'], True),
                 sp('АКТИВНЫХ ', C['tx3']) + sp(str(st['active']), C['cyan'], True),
                 sp('▲ ', C['buy']) + sp(str(st.get('buy', 0)), C['tx'], True) +
                 sp('  ▼ ', C['sell']) + sp(str(st.get('sell', 0)), C['tx'], True)]
        if perf['n'] >= 5 and perf['winrate'] is not None:
            wr = perf['winrate'] * 100
            parts.append(sp('WINRATE ', C['tx3']) + sp(f'{wr:.0f}%', C['buy'] if wr >= 50 else C['warn'], True) +
                         sp(f' ({perf["n"]})', C['tx3']))
        self.stats_label.setText(sp('   │   ', C['line2']).join(parts))
        ok = bool(getattr(self.feed, 'ok', False))
        if not ok:
            txt, col = 'НЕТ ПОДКЛЮЧЕНИЯ К MT5', C['sell']
        elif not market_open():
            txt, col = 'РЫНОК ЗАКРЫТ', C['warn']
        elif not self.auto_mode:
            txt, col = 'РУЧНОЙ РЕЖИМ', C['cyan']
        else:
            txt, col = f'АВТОСЛЕЖЕНИЕ · {self.current_symbol or "—"}', C['buy']
        self.scan_led.set_color(col)
        self.scan_label.setText(txt)
        self.scan_label.setStyleSheet(f'color: {col};')

    def clean_signals(self):
        is_open = market_open()
        if is_open != self._was_open:
            self._was_open = is_open
            self.refresh_display()
            self.update_stats()
        expired = self.signal_manager.check_and_expire()
        if expired:
            for s in expired:
                self.radar.pop(s, None)
            self.rebuild_pairs_list()
            if self.current_symbol in expired:
                self.refresh_display()

    def closeEvent(self, event):
        try:
            if self.ai_worker is not None:
                self.ai_worker.wait(1500)
            self.worker.stop()
            self.worker.wait(3000)
            self.signal_manager.save_history()
            self.tracker.save()
            self.feed.shutdown()
            logger.info('⚛️ QUANTUM EDGE ULTIMATE остановлен')
        except Exception:
            pass
        event.accept()


# ============================================================
# ЗАПУСК
# ============================================================
def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setFont(ui_font(13, QFont.Normal))
    bot = QuantumBot()
    bot.show()
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
