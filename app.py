"""
Stock Analyzer Pro — Flask Web Backend
stock_analyzer_v34.py ki saari logic ka web wrapper.
"""
import sys, os, threading, json, datetime, re, hashlib, secrets, time
# Limit per-request memory on the 512 MB web instance before NumPy loads.
if os.environ.get('RENDER'):
    for env_name in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
        os.environ[env_name] = '1'
BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import unittest.mock as _m
for _mod in ['tkinter','tkinter.ttk','tkinter.font','tkinter.messagebox']:
    sys.modules.setdefault(_mod, _m.MagicMock())

from stock_analyzer_v34 import (
    scrape_screener, fetch_stock, search_stock,
    fetch_nse_live, fetch_best_live_price,
    fetch_nse_market_data, fetch_chartink,
    fetch_nse_etf_list, fetch_nse_etf_screener,
    CRITERIA, APP_DATA, _save_data,
    NSE_SESSION,
)

# ── Screener.in saved screens integration ─────────────────────────────────────
from screener import (
    run_screener as _run_screener_in,
    load_results as _load_screener_results,
    get_progress as _get_screener_progress,
    results_are_fresh as _screener_results_fresh,
    _set_progress as _set_screener_progress,
)
from screener_scraper import (
    EXPLORE_SCREENS,
    fetch_explore_screen,
    cookies_valid as _screener_cookies_valid,
)
_screener_thread_lock = threading.Lock()
_explore_cache = {}  # key → {'data': [...], 'ts': datetime}

from flask import Flask, jsonify, render_template, request, session, redirect, url_for
from werkzeug.security import generate_password_hash, check_password_hash
import requests as _req

app = Flask(__name__)
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0  # static files cache disable
from stockpro_storage import (data_directory, read_json, session_key, write_json,
                              portfolio_path, valid_portfolio)
DATA_DIR = data_directory()
app.secret_key = session_key(DATA_DIR)
from datetime import timedelta
app.permanent_session_lifetime = timedelta(days=365)

# ── FNO Stocks List (Options Trading Enabled) ────────────────────────────────
FNO_STOCKS = {
    # Indices
    'NIFTY','BANKNIFTY','FINNIFTY','MIDCPNIFTY',
    # Top FNO Stocks (alphabetically)
    'ABB','ABBOTINDIA','ABCAPITAL','ABFRL','ACC','ADANIENT','ADANIPORTS','ALKEM','AMBUJACEM','APOLLOHOSP','APOLLOTYRE','ASHOKLEY','ASIANPAINT','ASTRAL','ATUL','AUBANK','AUROPHARMA','AXISBANK','BAJAJ-AUTO','BAJAJFINSV','BAJFINANCE','BALKRISIND','BALRAMCHIN','BANDHANBNK','BANKBARODA','BATAINDIA','BEL','BERGEPAINT','BHARATFORG','BHARTIARTL','BHEL','BIOCON','BOSCHLTD','BPCL','BRITANNIA','BSOFT','CANBK','CANFINHOME','CHAMBLFERT','CHOLAFIN','CIPLA','COALINDIA','COFORGE','COLPAL','CONCOR','COROMANDEL','CROMPTON','CUB','CUMMINSIND','DABUR','DALBHARAT','DEEPAKNTR','DELTACORP','DIVISLAB','DIXON','DLF','DRREDDY','EICHERMOT','ESCORTS','EXIDEIND','FEDERALBNK','GAIL','GLENMARK','GMRINFRA','GNFC','GODREJCP','GODREJPROP','GRANULES','GRASIM','GUJGASLTD','HAL','HAVELLS','HCLTECH','HDFCAMC','HDFCBANK','HDFCLIFE','HEROMOTOCO','HINDALCO','HINDCOPPER','HINDPETRO','HINDUNILVR','IBULHSGFIN','ICICIBANK','ICICIGI','ICICIPRULI','IDEA','IDFC','IDFCFIRSTB','IEX','IGL','INDHOTEL','INDIACEM','INDIAMART','INDIGO','INDUSINDBK','INDUSTOWER','INFY','IOC','IPCALAB','IRCTC','ITC','JINDALSTEL','JKCEMENT','JSWSTEEL','JUBLFOOD','KOTAKBANK','L&TFH','LALPATHLAB','LAURUSLABS','LICHSGFIN','LT','LTI','LTTS','LUPIN','M&M','M&MFIN','MANAPPURAM','MARICO','MARUTI','MCDOWELL-N','MCX','METROPOLIS','MFSL','MGL','MOTHERSON','MPHASIS','MRF','MUTHOOTFIN','NATIONALUM','NAUKRI','NAVINFLUOR','NESTLEIND','NMDC','NTPC','OBEROIRLTY','OFSS','ONGC','PAGEIND','PEL','PERSISTENT','PETRONET','PFC','PIDILITIND','PIIND','PNB','POLYCAB','POWERGRID','PVRINOX','RAIN','RAMCOCEM','RBLBANK','RECLTD','RELIANCE','SAIL','SBICARD','SBILIFE','SBIN','SHREECEM','SIEMENS','SRF','SUNPHARMA','SUNTV','SYNGENE','TATACHEM','TATACOMM','TATACONSUM','TATAMOTORS','TATAPOWER','TATASTEEL','TCS','TECHM','TITAN','TORNTPHARM','TORNTPOWER','TRENT','TVSMOTOR','UBL','ULTRACEMCO','UPL','VEDL','VOLTAS','WIPRO','ZEEL','ZYDUSLIFE'
}

BROAD = {'NIFTY 50','NIFTY NEXT 50','NIFTY 100','NIFTY 200','NIFTY 500','NIFTY MIDCAP 50','NIFTY MIDCAP 100','NIFTY MIDCAP 150','NIFTY SMLCAP 50','NIFTY SMLCAP 100','NIFTY SMLCAP 250','NIFTY MIDSML 400','NIFTY LARGEMID250','NIFTY MID SELECT','NIFTY MICROCAP250','NIFTY TOTAL MKT','INDIA VIX','NIFTY500 MULTICAP','NIFTY500 LMS EQL','NIFTY FPI 150'}
SECTORAL = {'NIFTY AUTO','NIFTY BANK','NIFTY FIN SERVICE','NIFTY FINSRV25 50','NIFTY FMCG','NIFTY IT','NIFTY MEDIA','NIFTY METAL','NIFTY PHARMA','NIFTY PSU BANK','NIFTY REALTY','NIFTY PVT BANK','NIFTY HEALTHCARE','NIFTY CONSR DURBL','NIFTY OIL AND GAS','NIFTY MIDSML HLTH','NIFTY CHEMICALS','NIFTY500 HEALTH','NIFTY FINSEREXBNK','NIFTY MS IT TELCM','NIFTY MS FIN SERV'}
THEMATIC = {'NIFTY COMMODITIES','NIFTY CONSUMPTION','NIFTY CPSE','NIFTY ENERGY','NIFTY INFRA','NIFTY MNC','NIFTY PSE','NIFTY SERV SECTOR','NIFTY100 LIQ 15','NIFTY MID LIQ 15','NIFTY IND DIGITAL','NIFTY100 ESG','NIFTY100ESGSECLDR','NIFTY INDIA MFG','NIFTY TATA 25 CAP','NIFTY MULTI MFG','NIFTY MULTI INFRA','NIFTY IND DEFENCE','NIFTY IND TOURISM','NIFTY CAPITAL MKT','NIFTY EV','NIFTY NEW CONSUMP','NIFTY CORP MAATR','NIFTY MOBILITY','NIFTY100 ENH ESG','NIFTY COREHOUSING','NIFTY HOUSING','NIFTY IPO','NIFTY MS IND CONS','NIFTY NONCYC CONS','NIFTY RURAL','NIFTY SHARIAH 25','NIFTY TRANS LOGIS','NIFTY50 SHARIAH','NIFTY500 SHARIAH','NIFTY SME EMERGE','NIFTY INTERNET','NIFTY WAVES','NIFTY INFRALOG','NIFTY RAILWAYSPSU','NIFTYCONGLOMERATE'}
STRATEGY = {'NIFTY DIV OPPS 50','NIFTY50 VALUE 20','NIFTY100 QUALTY30','NIFTY50 EQL WGT','NIFTY100 EQL WGT','NIFTY100 LOWVOL30','NIFTY ALPHA 50','NIFTY200 QUALTY30','NIFTY ALPHALOWVOL','NIFTY200MOMENTM30','NIFTY M150 QLTY50','NIFTY200 ALPHA 30','NIFTYM150MOMNTM50','NIFTY500MOMENTM50','NIFTYMS400 MQ 100','NIFTYSML250MQ 100','NIFTY TOP 10 EW','NIFTY AQL 30','NIFTY AQLV 30','NIFTY HIGHBETA 50','NIFTY LOW VOL 50','NIFTY QLTY LV 30','NIFTY SML250 Q50','NIFTY TOP 15 EW','NIFTY100 ALPHA 30','NIFTY200 VALUE 30','NIFTY500 EW','NIFTY MULTI MQ 50','NIFTY500 VALUE 50','NIFTY TOP 20 EW','NIFTY500 QLTY50','NIFTY500 LOWVOL50','NIFTY500 MQVLV50','NIFTY500 FLEXICAP','NIFTY TMMQ 50','NIFTY GROWSECT 15','NIFTY50 USD'}
SKIP_INDICES = {'NIFTY GS 8 13YR','NIFTY GS 10YR','NIFTY GS 10YR CLN','NIFTY GS 4 8YR','NIFTY GS 11 15YR','NIFTY GS 15YRPLUS','NIFTY GS COMPSITE','BHARATBOND-APR30','BHARATBOND-APR31','BHARATBOND-APR32','BHARATBOND-APR33','NIFTY50 TR 2X LEV','NIFTY50 PR 2X LEV','NIFTY50 TR 1X INV','NIFTY50 PR 1X INV','NIFTY50 DIV POINT'}

def _cat(sym):
    if sym in BROAD: return 'broad'
    if sym in SECTORAL: return 'sectoral'
    if sym in THEMATIC: return 'thematic'
    if sym in STRATEGY: return 'strategy'
    return 'thematic'

def _clean(v):
    import math
    if isinstance(v,bool): return bool(v)   # bool pehle check karo (bool is subclass of int)
    if isinstance(v,float) and (math.isnan(v) or math.isinf(v)): return None
    return v

def _clean_dict(d):
    if isinstance(d,dict): return {k:_clean_dict(v) for k,v in d.items()}
    if isinstance(d,list): return [_clean_dict(i) for i in d]
    return _clean(d)

def _evaluate_checklist(data, tab):
    crit=CRITERIA.get(tab,[]); items=[]; passed=0; total=0
    for name,key,cond,fn in crit:
        if fn is None:
            items.append({'name':name,'condition':cond,'status':'manual','value':None,'icon':'❓'}); continue
        total+=1; val=data.get(key)
        if val is None:
            items.append({'name':name,'condition':cond,'status':'nodata','value':None,'icon':'⚠️'})
        else:
            try:
                ok=fn(float(val))
                if ok: passed+=1
                items.append({'name':name,'condition':cond,'status':'pass' if ok else 'fail','value':round(float(val),2),'icon':'✅' if ok else '❌'})
            except:
                items.append({'name':name,'condition':cond,'status':'nodata','value':val,'icon':'⚠️'})
    return {'items':items,'passed':passed,'total':total,'score':round(passed/total*100) if total else 0}

_daily_cache = {}
_daily_lock = threading.Lock()

def _daily_hist_cached(sym, ttl=300):
    """5Y daily candles (ek hi source) — Day/Week/Month teeno tab isi se bante hain, taki price same rahe."""
    now = time.time()
    with _daily_lock:
        c = _daily_cache.get(sym)
        if c and now - c[0] < ttl: return c[1].copy()
    import yfinance as yf
    hist = yf.download(f"{sym}.NS", period='5y', interval='1d', auto_adjust=True, progress=False)
    if hist is None or hist.empty:
        hist = yf.Ticker(f"{sym}.NS").history(period='5y', interval='1d', auto_adjust=True, actions=False)
    if hist is None or hist.empty: return None
    if hasattr(hist.columns, 'levels'): hist.columns = hist.columns.get_level_values(0)
    try: hist.index = hist.index.tz_localize(None) if hist.index.tzinfo else hist.index
    except: pass
    hist = hist.dropna(subset=['Close', 'High', 'Low'])
    with _daily_lock:
        if len(_daily_cache) >= 24: _daily_cache.clear()
        _daily_cache[sym] = (now, hist)
    return hist.copy()

def _live_price_quick(sym):
    """Upstox LTP (header wale price se match karne ke liye). Na mile to None."""
    try:
        if not _upstox_token: return None
        ikey = _get_instrument_key(sym)
        if not ikey: return None
        import requests as _rq
        r = _rq.get('https://api.upstox.com/v2/market-quote/quotes?instrument_key=' +
                    ikey.replace('|', '%7C').replace(' ', '%20'), headers=_upstox_headers(), timeout=6)
        if r.status_code == 200:
            d = r.json().get('data', {})
            if d:
                p = float(list(d.values())[0].get('last_price', 0) or 0)
                return p if p > 0 else None
    except Exception as ex:
        print(f'[live_quick] {sym}: {ex}')
    return None

def _calc_returns(close, live=None):
    """1D = last close vs pichli close (date-threshold wala bug nahi). Baaki: us date par ya usse pehle ki close."""
    s_ = close.dropna()
    if len(s_) < 2: return {}
    idx_dates = s_.index.date
    ist = datetime.datetime.utcnow() + datetime.timedelta(hours=5, minutes=30)
    mkt_open = ist.weekday() < 5 and (9, 15) <= (ist.hour, ist.minute) <= (15, 30)
    if live and mkt_open and idx_dates[-1] < ist.date():
        ep = float(live); base1 = float(s_.iloc[-1])
    else:
        ep = float(s_.iloc[-1]); base1 = float(s_.iloc[-2])
    def pct(base): return round((ep - base) / base * 100, 2) if base and base > 0 else None
    def at_or_before(d):
        sub = s_[idx_dates <= d]
        return float(sub.iloc[-1]) if len(sub) else None
    td = ist.date()
    out = {'1D': pct(base1)}
    for lbl, d in [('1W', td - datetime.timedelta(days=7)), ('1M', td - datetime.timedelta(days=30)),
                   ('YTD', datetime.date(td.year - 1, 12, 31)), ('1Y', td - datetime.timedelta(days=365)),
                   ('3Y', td - datetime.timedelta(days=365 * 3)), ('5Y', td - datetime.timedelta(days=365 * 5))]:
        out[lbl] = pct(at_or_before(d))
    out['MAX'] = pct(float(s_.iloc[0]))
    return out

def _swing_highs(h, k=3, lookback=250):
    """Asli swing highs (local maxima) — pivot formula nahi. k candle dono taraf se chhota ho to swing high."""
    n = len(h); out = []
    for i in range(max(k, n - lookback), n - k):
        w = [float(x) for x in h[i - k:i + k + 1]]
        if float(h[i]) == max(w): out.append(float(h[i]))
    return out


def _detect_candles(o, h, l, c, pct_from_52h):
    """Candlestick patterns — strict geometry + trend context. Day/Week/Month teeno me yahi chalta hai."""
    pats = []
    n = len(c)
    if o is None or n < 12: return pats
    F = float
    o1, h1, l1, c1 = F(o[-1]), F(h[-1]), F(l[-1]), F(c[-1])
    o2, h2, l2, c2 = F(o[-2]), F(h[-2]), F(l[-2]), F(c[-2])
    o3, h3, l3, c3 = F(o[-3]), F(h[-3]), F(l[-3]), F(c[-3])
    body1, body2, body3 = abs(c1 - o1), abs(c2 - o2), abs(c3 - o3)
    rng1 = h1 - l1
    ctx_down = c2 < F(c[-7]); ctx_up = c2 > F(c[-7])       # pattern se pehle ka trend
    top_zone = pct_from_52h >= -10
    tol = 0.001                                              # 0.1% tolerance
    lw = min(o1, c1) - l1; uw = h1 - max(o1, c1)
    P = pats.append

    if rng1 > 0 and body1 / rng1 < 0.1:
        P({'name': 'Doji', 'icon': '⚖️', 'signal': 'neutral', 'desc': 'Indecision — confirmation ka wait'})

    # Hammer / Hanging Man: chhoti body upar, lambi neeche wick (>= 2x body aur range ka >= 50%), upar wick na ke barabar
    if rng1 > 0 and lw >= 2 * body1 and lw >= 0.5 * rng1 and uw <= 0.5 * body1 + 0.05 * rng1:
        if ctx_down and not top_zone: P({'name': 'Hammer', 'icon': '🔨', 'signal': 'bullish', 'desc': 'Girawat ke baad — bullish reversal (confirmation chahiye)'})
        elif top_zone: P({'name': 'Hanging Man', 'icon': '⚠️', 'signal': 'bearish', 'desc': '52W high ke paas — reversal warning, agli candle confirm kare'})
        else: P({'name': 'Hammer-like (weak context)', 'icon': '🔨', 'signal': 'neutral', 'desc': 'Support/downtrend context nahi — signal mat maano'})
    # Shooting Star: chhoti body neeche, lambi upar wick
    if rng1 > 0 and uw >= 2 * body1 and uw >= 0.5 * rng1 and lw <= 0.5 * body1 + 0.05 * rng1:
        if ctx_up: P({'name': 'Shooting Star', 'icon': '⭐', 'signal': 'bearish', 'desc': 'Tezi ke baad — bearish reversal signal'})
        else: P({'name': 'Inverted Hammer-like', 'icon': '⭐', 'signal': 'neutral', 'desc': 'Uptrend context nahi — weak signal'})

    # Engulfing: aaj ki body pichli body ko POORI dhake (open/close dono level par)
    if c2 < o2 and c1 > o1 and o1 <= c2 * (1 + tol) and c1 >= o2 * (1 - tol) and body1 > body2:
        P({'name': 'Bullish Engulfing', 'icon': '🟢', 'signal': 'bullish' if ctx_down else 'neutral',
           'desc': 'Pichli red candle poori dhak gayi — strong bullish' if ctx_down else 'Downtrend ke bina weak signal'})
    if c2 > o2 and c1 < o1 and o1 >= c2 * (1 - tol) and c1 <= o2 * (1 + tol) and body1 > body2:
        P({'name': 'Bearish Engulfing', 'icon': '🔴', 'signal': 'bearish' if ctx_up else 'neutral',
           'desc': 'Pichli green candle poori dhak gayi — strong bearish' if ctx_up else 'Uptrend ke bina weak signal'})

    # Morning / Evening Star (3 candle): bada body, chhoti body (gap ke saath), phir bada ulta body jo pehli ke aadhe se aage jaye
    if c3 < o3 and body2 <= 0.5 * body3 and max(o2, c2) <= c3 * (1 + tol) and c1 > o1 and c1 >= (o3 + c3) / 2 and ctx_down:
        P({'name': 'Morning Star', 'icon': '🌅', 'signal': 'bullish', 'desc': 'Bullish reversal — 3-candle pattern'})
    if c3 > o3 and body2 <= 0.5 * body3 and min(o2, c2) >= c3 * (1 - tol) and c1 < o1 and c1 <= (o3 + c3) / 2 and ctx_up:
        P({'name': 'Evening Star', 'icon': '🌇', 'signal': 'bearish', 'desc': 'Bearish reversal — 3-candle pattern'})

    # Gap-up Fade: gap-up khula par red band hua, upar lambi wick = resistance par rejection (engulfing nahi, par caution)
    if c1 < o1 and o1 > c2 * 1.002 and uw >= 0.6 * body1 and body1 >= 0.25 * rng1:
        P({'name': 'Gap-up Fade (rejection)', 'icon': '🔻', 'signal': 'bearish',
           'desc': 'Gap-up ke baad bechne wale aaye (upar wick). Engulfing nahi hai, par caution — agli candle ka wait'})
    return pats


def _compute_technical(sym, fdata=None, mode='swing'):
    # mode: swing=daily 1Y (Day), positional=weekly 2Y (Week), longterm=monthly 5Y (Month)
    import math, statistics as _stats
    try:
        import numpy as np, pandas as pd, calendar
        hist = _daily_hist_cached(sym)
        if hist is None or hist.empty: return {'error': f'{sym} ka data nahi mila'}
        if 'Volume' not in hist.columns: hist['Volume'] = 0

        # ── Split-adjusted data filter ──
        if len(hist) > 0:
            cur_price = float(hist['Close'].iloc[-1])
            if cur_price > 0:
                hist = hist[(hist['Close'] >= cur_price / 20) & (hist['Close'] <= cur_price * 20)].copy()

        # ── Last candle ko live price se sync (header ke price se match) ──
        price_note = None
        live_px = _live_price_quick(sym)
        if live_px and len(hist):
            lc = float(hist['Close'].iloc[-1])
            if lc > 0 and abs(live_px - lc) / lc > 0.002:
                li = hist.index[-1]
                hist.loc[li, 'High'] = max(float(hist.loc[li, 'High']), live_px)
                hist.loc[li, 'Low'] = min(float(hist.loc[li, 'Low']), live_px)
                hist.loc[li, 'Close'] = live_px
                price_note = f'Last candle live price Rs {live_px:.2f} se sync kiya'
        daily = hist
        last_day = daily.index[-1].date()
        d252 = daily.tail(252)
        high52_d = round(float(d252['High'].max()), 2); low52_d = round(float(d252['Low'].min()), 2)

        # ── Teeno timeframe ek hi daily data se ──
        agg = {'Close': 'last', 'High': 'max', 'Low': 'min', 'Volume': 'sum'}
        if 'Open' in daily.columns: agg['Open'] = 'first'
        partial_frac = 1.0
        if mode == 'positional':
            hist = daily.tail(520).resample('W-FRI').agg(agg).dropna(subset=['Close'])
            wd = last_day.weekday()
            if wd < 4: partial_frac = (wd + 1) / 5
        elif mode == 'longterm':
            hist = daily.resample('ME').agg(agg).dropna(subset=['Close'])
            dim = calendar.monthrange(last_day.year, last_day.month)[1]
            if last_day.day < dim - 2: partial_frac = max(last_day.day / dim, 0.1)
        else:
            hist = daily.tail(260)

        hist = hist.dropna(subset=['Close','High','Low'])
        if 'Volume' not in hist.columns: hist['Volume'] = 0
        if len(hist) < 20:
            return {'error': f'Data bahut kam hai ({len(hist)} candles) — stock naya listed ho sakta hai'}
        c=hist['Close'].values.astype(float); h=hist['High'].values.astype(float)
        l=hist['Low'].values.astype(float); v=hist['Volume'].values.astype(float)
        valid=~(np.isnan(c)|np.isnan(h)|np.isnan(l))
        c,h,l,v=c[valid],h[valid],l[valid],v[valid]; n=len(c)
        if n < 20: return {'error': f'Valid data bahut kam hai ({n} candles)'}
        has_open='Open' in hist.columns
        o_arr=hist['Open'].values.astype(float)[valid] if has_open else None

        def ema(arr,period):
            k=2/(period+1); e=[arr[0]]
            for x in arr[1:]: e.append(x*k+e[-1]*(1-k))
            return e

        def rsi_calc(arr,p=14):
            deltas=[arr[i]-arr[i-1] for i in range(1,len(arr))]
            gains=[max(d,0) for d in deltas]; losses=[abs(min(d,0)) for d in deltas]
            ag=sum(gains[:p])/p; al=sum(losses[:p])/p
            for i in range(p,len(deltas)):
                ag=(ag*(p-1)+gains[i])/p; al=(al*(p-1)+losses[i])/p
            if al==0: return 100
            return round(100-(100/(1+ag/al)),1)

        rsi_val=rsi_calc(c.tolist()) if n>14 else 50.0
        ema12=ema(c.tolist(),12); ema26=ema(c.tolist(),26)
        macd_line=[ema12[i]-ema26[i] for i in range(n)]
        signal_line=ema(macd_line[25:],9) if n>25 else []
        macd_val=round(macd_line[-1],2); signal_val=round(signal_line[-1],2) if signal_line else 0
        macd_cross="Bullish" if macd_val>signal_val else "Bearish"
        ema20a=ema(c.tolist(),20); ema50a=ema(c.tolist(),50)
        ema200a=ema(c.tolist(),200) if n>=200 else None
        cur=float(c[-1]); e20=round(ema20a[-1],2); e50=round(ema50a[-1],2)
        e200=round(ema200a[-1],2) if ema200a else None
        ema_align=bool((cur>e20>e50) and (e200 is None or e50>e200))
        bb_upper=bb_lower=bb_mid=None; bb_pct=50
        if n>=20:
            window=[float(x) for x in c[-20:]]
            bb_mid=round(sum(window)/20,2); bb_std=_stats.stdev(window)
            bb_upper=round(bb_mid+2*bb_std,2); bb_lower=round(bb_mid-2*bb_std,2)
            bb_pct=round((cur-bb_lower)/(bb_upper-bb_lower)*100,1) if (bb_upper-bb_lower)>0 else 50
        tr_list=[max(h[-i]-l[-i],abs(h[-i]-c[-i-1]),abs(l[-i]-c[-i-1])) for i in range(1,min(15,n))]
        atr=round(sum(tr_list)/len(tr_list),2) if tr_list else 0; atr_pct=round(atr/cur*100,2) if cur else 0
        if partial_frac<1.0 and n>=21: base_vol=sum(v[-21:-1])/20      # adhoora candle: pichle 20 poore candle se compare
        else: base_vol=sum(v[-20:])/20 if n>=20 else sum(v)/n
        exp_vol=base_vol*partial_frac
        vol_ratio=round(v[-1]/exp_vol,2) if exp_vol>0 else 1; vol_surge=bool(vol_ratio>=1.5)
        pivot=(h[-1]+l[-1]+c[-1])/3
        r1=round(2*pivot-l[-1],2); r2=round(pivot+(h[-1]-l[-1]),2)
        s1=round(2*pivot-h[-1],2); s2=round(pivot-(h[-1]-l[-1]),2); pivot=round(pivot,2)
        high52=max(high52_d,round(cur,2)); low52=min(low52_d,round(cur,2))
        pct_from_52h=round((cur-high52)/high52*100,1)
        # ── Structure-based SL + resistance-based target (R:R ab asli, 1:1 fixed nahi) ──
        look=min(10,n); swing_low=float(min(l[-look:]))
        entry=cur; entry_type='market'
        if pct_from_52h>=-3 and cur<high52:                 # 52W high ke paas: breakout entry maano
            entry=round(high52*1.002,2); entry_type='breakout'
        sl_v=min(swing_low-0.25*atr, entry-1.0*atr)          # kam se kam 1 ATR ka room
        max_risk=min(2.0*atr, 0.25*entry)
        sl_v=max(sl_v, entry-max_risk)                       # bahut door SL nahi
        risk=max(entry-sl_v,1e-9)
        if entry_type=='breakout': res=[]                    # 52W high ke upar asli resistance nahi -> 2R
        else:
            kk={'swing':8,'positional':4}.get(mode,3)            # mazboot swing high: dono taraf kk candles se upar
            res=[x for x in _swing_highs(h,k=kk) if x>entry+0.75*atr]   # noise (0.75 ATR ke andar) ignore
            if high52>entry*1.005: res.append(high52)
        tgt1_v=min(res) if res else entry+2*risk             # resistance nahi = price discovery, 2R
        tgt2_v=max(entry+3*risk, tgt1_v+atr)
        sl_atr=round(sl_v,2); tgt1_atr=round(tgt1_v,2); tgt2_atr=round(tgt2_v,2)
        rr_ratio=round((tgt1_v-entry)/risk,2); rr2=round((tgt2_v-entry)/risk,2)
        risk_pct=round(risk/entry*100,1) if entry else 0
        # Pullback par R:R kya banega (EMA20 / pivot zone ka mid)
        zl_=[x for x in (e20,pivot) if x and x<cur*0.995 and x>sl_v]
        pb_entry=round(sum(zl_)/len(zl_),2) if zl_ else None
        rr_pb=round((tgt1_v-pb_entry)/(pb_entry-sl_v),2) if (pb_entry and tgt1_v>pb_entry and pb_entry>sl_v) else None

        patterns=_detect_candles(o_arr,h,l,c,pct_from_52h)
        if not patterns: patterns.append({'name':'No Strong Pattern','icon':'➖','signal':'neutral','desc':'Neutral — no clear signal'})

        chart_patterns=[]
        if n>=30:
            ranges=[h[-i]-l[-i] for i in range(1,31)]
            if sum(ranges[:15])/15<sum(ranges[15:])/15*0.7 and vol_ratio<1.0:
                chart_patterns.append({'name':'VCP — Volatility Contraction','icon':'🔺','signal':'bullish','desc':'Breakout ready!'})
        if pct_from_52h>=-3: chart_patterns.append({'name':'Near 52W High Breakout','icon':'🚀','signal':'bullish','desc':f'{abs(pct_from_52h):.1f}% below 52W high'})
        if n>=10:
            cp=(max(h[-10:])-min(l[-10:]))/cur*100 if cur else 100
            if cp<8: chart_patterns.append({'name':'Consolidation / Base Building','icon':'📦','signal':'neutral','desc':f'{cp:.1f}% range — tight base'})
        if n>=60:
            lh_=max(h[-60:-40].tolist()); bot=min(l[-40:-15].tolist()); rz=max(h[-15:].tolist())
            depth=(lh_-bot)/lh_*100
            if 10<depth<35 and rz>lh_*0.95: chart_patterns.append({'name':'Cup & Handle','icon':'☕','signal':'bullish','desc':f'Cup depth {depth:.1f}%'})
        if not chart_patterns: chart_patterns.append({'name':'No Major Chart Pattern','icon':'➖','signal':'neutral','desc':'Wait karo'})

        score=0; rb=[]; bear=[]
        if 40<=rsi_val<=70:
            score+=20
            if rsi_val>55: rb.append(f"RSI {rsi_val} — bullish zone")
        elif rsi_val>70: score+=8; bear.append(f"RSI {rsi_val} — overbought")
        else: score+=5; bear.append(f"RSI {rsi_val} — weak momentum")
        if macd_cross=="Bullish": score+=20; rb.append("MACD bullish crossover")
        else: bear.append("MACD bearish")
        if ema_align: score+=25; rb.append(f"EMA20>EMA50{'>EMA200' if e200 else ''} — uptrend")
        elif cur>e20: score+=12; rb.append("Price EMA20 ke upar")
        else: bear.append("Price EMAs ke neeche")
        if vol_surge: score+=15; rb.append(f"Volume {vol_ratio}x — strong interest")
        else: score+=5
        if bb_pct>60: score+=10; rb.append("Bollinger upper band — momentum")
        elif bb_pct<30: score+=3; bear.append("Bollinger lower band — weak")
        else: score+=6
        if pct_from_52h>=-5: score+=10; rb.append(f"52W high ke paas")
        elif pct_from_52h<-20: bear.append(f"52W high se {abs(pct_from_52h):.1f}% neeche")
        score=min(score,100)

        fd=fdata or {}
        fund_score=int(bool(fd.get('net_profit',0) and fd['net_profit']>0))+int(bool(fd.get('roe',0) and fd['roe']>15))+int(bool(fd.get('debt_to_equity') is not None and fd['debt_to_equity']<1))+int(bool(fd.get('promoter_holding',0) and fd['promoter_holding']>50))
        # Verdict purely on technical score — fdata optional hai
        if score>=75: verdict="⚡ STRONG BUY"; vtype="strong_buy"; vreason=f"Technical score {score}/100 — Strong momentum!"
        elif score>=60: verdict="✅ BUY with Caution"; vtype="buy"; vreason=f"Technical score {score}/100 — Decent setup. Volume aur S/R confirm karo."
        elif score>=45: verdict="⏳ WAIT / WATCH"; vtype="wait"; vreason=f"Technical score {score}/100 — Mixed signals. Breakout ka wait karo."
        else: verdict="❌ AVOID for Now"; vtype="avoid"; vreason=f"Technical score {score}/100 — Weak momentum."
        # Extended ya low R:R: alag-alag label (pehle sab "EXTENDED" dikhta tha)
        extended=bool((rsi_val>70 and (bb_pct>95 or pct_from_52h>=-3)) or (atr>0 and (cur-e20)/atr>3.5))
        if vtype in ('strong_buy','buy'):
            zl=[x for x in (e20,pivot) if x and x<cur]
            zone=f" Pullback zone: Rs {min(zl)} - Rs {max(zl)}." if zl else ""
            if extended:
                why=[]
                if rsi_val>70: why.append(f"RSI {rsi_val}")
                if bb_pct>95: why.append("price upper Bollinger par")
                if pct_from_52h>=-3: why.append("52W high ke bilkul paas")
                if atr>0 and (cur-e20)/atr>3.5: why.append(f"EMA20 se {round((cur-e20)/atr,1)} ATR upar")
                verdict="⏳ STRONG TREND — EXTENDED, pullback ka wait"; vtype="wait"
                vreason=f"Trend mazboot (score {score}/100), par " + ", ".join(why) + " (extended)." + zone + " Ya breakout retest par entry dekho."
            elif rr_ratio<1.5:
                dist=round((tgt1_v/entry-1)*100,1)
                if rr_pb and rr_pb>=2: tail=f" Pullback (~Rs {pb_entry}) par R:R ~{rr_pb}:1 ban sakta hai."
                else: tail=" Resistance ke upar close (breakout) ya pullback ka wait karo."
                verdict="🟡 TREND ACCHA — par R:R kam, entry ka wait"; vtype="wait"
                vreason=f"Score {score}/100 achha hai, par nearest resistance Rs {tgt1_atr} sirf {dist}% door hai aur risk {risk_pct}% — R:R {rr_ratio}:1." + tail
            elif vtype=='strong_buy' and rr_ratio<2:
                verdict="✅ BUY — R:R theek, par STRONG nahi"; vtype="buy"
                vreason=f"Score {score}/100, R:R {rr_ratio}:1. Position size chhota rakho; pullback par R:R behtar hoga."

        # Valuation
        pe=fd.get('pe')
        if pe:
            if pe<15: val_label="Cheap 🟢"; val_type="cheap"
            elif pe<25: val_label="Fair 🟡"; val_type="fair"
            elif pe<40: val_label="Expensive 🔴"; val_type="expensive"
            else: val_label="Very Expensive ❌"; val_type="very_expensive"
        else: val_label="P/E N/A"; val_type="unknown"

        price_history=[]
        try:
            dates=hist.index[-90:].strftime('%d %b').tolist()
            closes=[round(float(x),2) for x in hist['Close'].values[-90:]]
            price_history=[{'date':d,'price':p} for d,p in zip(dates,closes)]
        except: pass

        try: returns=_calc_returns(daily['Close'], live_px)
        except Exception: returns={}

        chart_label=f"{len(price_history)} " + {'swing':'din','positional':'hafte','longterm':'mahine'}.get(mode,'din')

        return _clean_dict({'rsi':rsi_val,'macd':macd_val,'signal':signal_val,'macd_cross':macd_cross,'ema20':e20,'ema50':e50,'ema200':e200,'ema_align':ema_align,'cur':round(cur,2),'bb_upper':bb_upper,'bb_lower':bb_lower,'bb_mid':bb_mid,'bb_pct':bb_pct,'atr':atr,'atr_pct':atr_pct,'vol_ratio':vol_ratio,'vol_surge':vol_surge,'pivot':pivot,'r1':r1,'r2':r2,'s1':s1,'s2':s2,'high52':high52,'low52':low52,'pct_from_52h':pct_from_52h,'sl':sl_atr,'tgt1':tgt1_atr,'tgt2':tgt2_atr,'rr':rr_ratio,'rr2':rr2,'rr_pb':rr_pb,'pb_entry':pb_entry,'entry':round(entry,2),'entry_type':entry_type,'risk_pct':risk_pct,'price_note':price_note,'chart_label':chart_label,'vol_partial':bool(partial_frac<1.0),'patterns':patterns,'chart_patterns':chart_patterns,'score':score,'reasons_bull':rb,'reasons_bear':bear,'verdict':verdict,'verdict_type':vtype,'verdict_reason':vreason,'val_label':val_label,'val_type':val_type,'price_history':price_history,'returns':returns})
    except Exception as ex:
        import traceback; traceback.print_exc()
        return {'error':str(ex)}

def _fetch_all_indices():
    rows=[]
    try:
        NSE_SESSION.get("https://www.nseindia.com",timeout=8)
        r=NSE_SESSION.get("https://www.nseindia.com/api/allIndices",timeout=12)
        if r.status_code!=200: return rows
        for item in r.json().get('data',[]):
            sym=(item.get('indexSymbol') or item.get('index','')).strip()
            if not sym or sym in SKIP_INDICES: continue
            try: chg=float(item.get('percentChange',item.get('pChange',0)))
            except: chg=0.0
            try: last=float(item.get('last',item.get('lastPrice',0)))
            except: last=0.0
            rows.append({'name':sym,'last':last,'chg':chg,'cat':_cat(sym)})
    except Exception as ex: print(f"[allIndices] {ex}")
    return rows

def _calc_ipo_score(ipo):
    score=0; reasons=[]
    gmp=ipo.get('gmp'); price_num=ipo.get('price_num',0) or 0
    sub=ipo.get('subscription') or 0; issue_size=ipo.get('issue_size',0) or 0
    category=ipo.get('category',''); registrar=(ipo.get('registrar') or '').lower()
    if gmp is not None and price_num>0:
        gp=(gmp/price_num)*100
        if gp>20: score+=2; reasons.append(f"✅ GMP {gp:.0f}% > 20%")
        elif gp>0: score+=1; reasons.append(f"✅ GMP {gp:.0f}% > 0%")
        else: reasons.append(f"❌ GMP negative ({gp:.0f}%)")
    else: reasons.append("❓ GMP unknown")
    if sub>10: score+=2; reasons.append(f"✅ Subscribed {sub:.1f}x > 10x")
    elif sub>2: score+=1; reasons.append(f"✅ Subscribed {sub:.1f}x > 2x")
    elif sub>0: reasons.append(f"❌ Only {sub:.1f}x subscribed")
    else: reasons.append("❓ Subscription data nahi")
    if price_num and 0<price_num<=500: score+=1; reasons.append(f"✅ Price ≤ ₹500")
    elif price_num and price_num>500: reasons.append(f"⚠️ Price ₹{price_num:.0f} > 500")
    if category=='Mainboard': score+=1; reasons.append("✅ Mainboard IPO")
    else: reasons.append(f"⚠️ {category or 'SME'} IPO")
    if issue_size>=500: score+=1; reasons.append(f"✅ Issue ≥ 500Cr")
    elif issue_size>=100: reasons.append(f"⚠️ Issue ₹{issue_size:.0f}Cr")
    else: reasons.append("❌ Small issue size")
    if any(r in registrar for r in ['intime','kfin','bigshare','skyline','cameo']):
        score+=1; reasons.append(f"✅ Reputed Registrar")
    else: reasons.append(f"❓ Registrar: {ipo.get('registrar','') or 'Unknown'}")
    return min(score,10), reasons

def _nse_ipo_rows(today, have_names, cutoff):
    """NSE ke IPO endpoints (Current / Upcoming / Past) se rows banao. ipowatch fail ho to ye fallback hai.
    NSE ke exact field names mujhe pakke nahi pata, isliye flexible keys use hote hain aur pehli row ke keys diag me jaate hain."""
    import datetime as _dt, re as _re
    rows = []
    def pick(d, *ks):
        for k in ks:
            v = d.get(k)
            if v not in (None, '', [], {}): return v
        return ''
    def parse_d(v):
        v = str(v or '').strip()
        for fmt in ('%d-%b-%Y', '%d %b %Y', '%d-%B-%Y', '%d %B %Y', '%d-%m-%Y', '%Y-%m-%d', '%d/%m/%Y', '%d-%b-%y', '%d-%b-%Y %H:%M:%S'):
            try: return _dt.datetime.strptime(v, fmt).date()
            except Exception: pass
        return None
    def nums(txt): return [float(x) for x in _re.findall(r'\d+(?:\.\d+)?', str(txt).replace(',', ''))]
    def norm(n): return _re.sub(r'[^a-z0-9]', '', (n or '').lower())
    try:
        NSE_SESSION.get("https://www.nseindia.com", timeout=8)
        NSE_SESSION.get("https://www.nseindia.com/market-data/all-upcoming-issues-ipo", timeout=6)
    except Exception as ex:
        _ipo_diag.append({'url': 'nse warmup', 'error': repr(ex)[:100]})
    endpoints = [('current', 'https://www.nseindia.com/api/ipo-current-issue'),
                 ('upcoming', 'https://www.nseindia.com/api/all-upcoming-issues?category=ipo'),
                 ('past', 'https://www.nseindia.com/api/public-past-issues')]
    seen = set(have_names)
    for tag, url in endpoints:
        try:
            r = NSE_SESSION.get(url, timeout=12)
            _ipo_diag.append({'url': 'nse ' + tag, 'status': r.status_code, 'bytes': len(r.content)})
            if r.status_code != 200: continue
            js = r.json()
            items = js if isinstance(js, list) else (js.get('data') or js.get('Table') or js.get('items') or [])
            if not items: continue
            _ipo_diag.append({'nse_' + tag + '_count': len(items), 'nse_' + tag + '_keys': list(items[0].keys())[:25]})
            for it in items:
                if not isinstance(it, dict): continue
                name = str(pick(it, 'companyName', 'company', 'name', 'Company Name', 'issuerName')).strip()
                if not name or norm(name) in seen: continue
                sym = str(pick(it, 'symbol', 'Symbol')).strip()
                od = parse_d(pick(it, 'issueStartDate', 'openDate', 'issueOpenDate', 'Issue Start Date', 'biddingStartDate'))
                cd = parse_d(pick(it, 'issueEndDate', 'closeDate', 'issueCloseDate', 'Issue End Date', 'biddingEndDate'))
                if cd and cd < cutoff: continue                      # bahut purana
                if od and cd:
                    status = 'Open' if od <= today <= cd else ('Closed' if today > cd else 'Upcoming')
                else:
                    st = str(pick(it, 'status', 'Status')).lower()
                    status = 'Open' if st in ('active', 'open') else ('Closed' if 'clos' in st else 'Upcoming')
                if tag == 'past' and status != 'Closed': status = 'Closed'
                ptxt = str(pick(it, 'issuePrice', 'priceBand', 'price', 'Issue Price', 'priceRange')).strip()
                pn = nums(ptxt); price_num = max(pn) if pn else 0
                sz = nums(pick(it, 'issueSize', 'Issue Size', 'totalIssueSize')); issue_size = None
                if sz:
                    issue_size = sz[0] / 1e7 if sz[0] > 1e6 else sz[0]
                ser = str(pick(it, 'series', 'securityType', 'Security type', 'Security Type')).lower()
                category = 'SME' if ('sm' == ser or 'sme' in ser or 'emerge' in ser) else 'Mainboard'
                sub = pick(it, 'noOfTime', 'subscription')
                try: sub = round(float(sub), 2) if sub not in ('', None) and float(sub) > 0 else None
                except Exception: sub = None
                rows.append({'company': name, 'symbol': sym, 'status': status, 'price_band': ptxt, 'price_num': price_num,
                             'open_date': od.strftime('%d %b %Y') if od else '', 'close_date': cd.strftime('%d %b %Y') if cd else '',
                             'issue_size': issue_size, 'lot_size': 0, 'subscription': sub, 'registrar': '', 'category': category,
                             'gmp': None, 'detail_url': '', 'source': 'NSE'})
                seen.add(norm(name))
        except Exception as ex:
            _ipo_diag.append({'url': 'nse ' + tag, 'error': repr(ex)[:110]})
    return rows


def _upstox_ipo_rows(today, cutoff):
    """Upstox Developer API se IPO rows: GET /v2/ipos (list) + GET /v2/ipos/{id} (details).
    Token na ho / expire ho / koi dikkat aaye to None return karta hai -> caller purane scrapers par fallback karta hai.
    NOTE: Upstox GMP (grey market premium) nahi deta; wo ipowatch se hi aata rahega."""
    import datetime as _dt, concurrent.futures as _cf
    if not _upstox_token:
        _ipo_diag.append({'upstox_ipo': 'skipped - token set nahi hai'}); return None
    URL = 'https://api.upstox.com/v2/ipos'

    def _d(v):
        try: return _dt.datetime.strptime(str(v)[:10], '%Y-%m-%d').date()
        except Exception: return None
    def _fmt(d): return d.strftime('%d %b %Y') if d else ''
    def _f(v, default=0.0):
        try: return float(v)
        except Exception: return default

    # ── 1. List: open / upcoming / closed / listed (paginated, max 30 per page) ──
    keep = []; seen_ids = set()
    for st, max_pages in (('open', 2), ('upcoming', 2), ('closed', 2), ('listed', 3)):
        page = 1
        while page <= max_pages:
            r = _req.get(URL, params={'status': st, 'page_number': page, 'records': 30},
                         headers=_upstox_headers(), timeout=12)
            _ipo_diag.append({'url': f'upstox ipos {st} p{page}', 'status': r.status_code, 'bytes': len(r.content)})
            if r.status_code in (401, 403):
                _ipo_diag.append({'upstox_ipo': 'auth fail - token expire/invalid, dobara login karo', 'body': r.text[:120]})
                return None
            if r.status_code != 200: break          # 429 / 5xx etc. -> is status ko chhodo
            js = r.json() or {}
            items = [x for x in (js.get('data') or []) if isinstance(x, dict) and x.get('id')]
            if page == 1 and items:                 # ordering verify karne ke liye diag
                _ipo_diag.append({f'upstox_{st}_first_end': items[0].get('bidding_end_date'),
                                  f'upstox_{st}_last_end': items[-1].get('bidding_end_date'),
                                  f'upstox_{st}_total': ((js.get('meta_data') or {}).get('page') or {}).get('total_records')})
            for it in items:
                if it['id'] in seen_ids: continue
                cd = _d(it.get('bidding_end_date'))
                if st in ('closed', 'listed') and (cd is None or cd < cutoff): continue   # bahut purana
                seen_ids.add(it['id']); keep.append((st, it))
            tp = ((js.get('meta_data') or {}).get('page') or {}).get('total_pages') or 1
            if page >= tp: break
            page += 1
    if not keep:
        _ipo_diag.append({'upstox_ipo': 'list khali aayi'}); return None

    # ── 2. Har IPO ki details (lot size, registrar, timeline, subscription) ──
    def _detail(it):
        try:
            rr = _req.get(f"{URL}/{it['id']}", headers=_upstox_headers(), timeout=12)
            if rr.status_code == 200: return (rr.json() or {}).get('data') or {}
            _ipo_diag.append({'upstox_detail_fail': it['id'], 'status': rr.status_code})
        except Exception as ex:
            _ipo_diag.append({'upstox_detail_err': it['id'], 'err': repr(ex)[:80]})
        return {}
    with _cf.ThreadPoolExecutor(max_workers=2 if os.environ.get('RENDER') else 5) as ex:
        details = list(ex.map(_detail, [it for _, it in keep]))

    # ── 3. Apne app ke existing row-format me map karo ──
    rows = []
    for (st, it), det in zip(keep, details):
        d = {**it, **det}                                   # detail ko priority
        name = (d.get('name') or '').strip()
        if not name: continue
        od = _d(d.get('bidding_start_date')); cd = _d(d.get('bidding_end_date'))
        tl = d.get('timeline') or {}; reg = d.get('registrar_info') or {}
        lo = _f(d.get('minimum_price')); hi = _f(d.get('maximum_price'))
        if hi > 0: price_txt = f"\u20b9{hi:g}" if (lo <= 0 or lo == hi) else f"\u20b9{lo:g}-{hi:g}"
        else:      price_txt = ''                           # price band abhi announce nahi
        sub = _f(d.get('total_subscription'))
        rows.append({
            'company': name, 'symbol': d.get('symbol') or '',
            'status': {'open': 'Open', 'upcoming': 'Upcoming'}.get(st, 'Closed'),   # closed + listed -> 'Closed' (purane behaviour jaisa)
            'price_band': price_txt, 'price_num': hi,
            'open_date': _fmt(od), 'close_date': _fmt(cd),
            'issue_size': _f(d.get('issue_size')) or None,
            'lot_size': int(_f(d.get('lot_size'))),
            'subscription': round(sub, 2) if sub > 0 else None,
            'registrar': (reg.get('name') or '').strip(),
            'category': 'Mainboard' if d.get('issue_type') == 'regular' else 'SME',
            'gmp': None, 'detail_url': '', 'source': 'Upstox',
            'est_listing': _fmt(_d(tl.get('listing_date'))),
            # extra fields (frontend chahe to use kare)
            'upstox_status': st, 'upstox_id': d.get('id'), 'isin': d.get('isin'), 'industry': d.get('industry'),
            'min_qty': d.get('minimum_quantity'), 'allotment_date': _fmt(_d(tl.get('allotment_date'))),
            'listing_price': d.get('listing_price'), 'listing_exchange': d.get('listing_exchange'),
            'prospectus_url': d.get('rhp_url') or d.get('drhp_url'),
        })
    _ipo_diag.append({'upstox_ipo_rows': len(rows)})
    return rows or None


def _fetch_ipo_data_internal():
    import datetime as _dt
    today=_dt.date.today(); cutoff=today-_dt.timedelta(days=60)
    HEADERS={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/122.0.0.0','Accept':'text/html,*/*;q=0.9','Referer':'https://www.google.com/'}
    _ipo_diag.clear()
    def _sess():
        s=_req.Session(); s.headers.update(HEADERS)
        _orig_get=s.get
        def _get(url,**kw):
            try:
                r=_orig_get(url,**kw); _ipo_diag.append({'url':url[:70],'status':r.status_code,'bytes':len(r.content)}); return r
            except Exception as ex:
                _ipo_diag.append({'url':url[:70],'error':repr(ex)[:110]}); raise
        s.get=_get; return s
    from bs4 import BeautifulSoup
    ipos=[]
    def _parse_date(date_txt):
        date_txt=date_txt.strip(); open_s=date_txt; close_s=''; status='Upcoming'; close_obj=None
        try:
            m=re.match(r'(\d+)\s*[-–]\s*(\d+)\s+(\w+)\s*(\d{4})?',date_txt)
            if m:
                d1=int(m.group(1)); d2=int(m.group(2)); mon=m.group(3); year=int(m.group(4)) if m.group(4) else today.year
                od=None
                for fmt in ('%d %B %Y','%d %b %Y'):
                    try: od=_dt.datetime.strptime(f"{d1} {mon} {year}",fmt).date(); break
                    except: pass
                if od is None: return date_txt,'','Upcoming',None
                cd=None
                for fmt in ('%d %B %Y','%d %b %Y'):
                    try: cd=_dt.datetime.strptime(f"{d2} {mon} {year}",fmt).date(); break
                    except: pass
                if cd is None: cd=od
                if d2<d1:
                    nm=(od.month%12)+1; ny=year if nm>1 else year+1; cd=_dt.date(ny,nm,d2)
                open_s=od.strftime('%d %b %Y'); close_s=cd.strftime('%d %b %Y'); close_obj=cd
                if od<=today<=cd: status='Open'
                elif today>cd: status='Closed'
        except: pass
        return open_s,close_s,status,close_obj

    # ── Upstox API primary source; fail ho to neeche purane scrapers (ipowatch/NSE) chalenge ──
    _up_rows = None
    try: _up_rows = _upstox_ipo_rows(today, cutoff)
    except Exception as ex: _ipo_diag.append({'upstox_ipo_error': repr(ex)[:140]})
    if _up_rows:
        ipos.extend(_up_rows)
    else:
        try:
            r=_sess().get("https://ipowatch.in/upcoming-ipo-list/",timeout=18)
            if r.status_code==200:
                soup=BeautifulSoup(r.text,'html.parser')
                for tbl in soup.select('table'):
                    ths=[th.get_text(strip=True) for th in tbl.select('th')]
                    ths_lower=[h.lower() for h in ths]
                    if not any(w in ' '.join(ths_lower) for w in ['ipo','stock','company','date']): continue
                    ci={'name':0,'date':1,'size':2,'price':3,'type':-1}
                    for i,h in enumerate(ths_lower):
                        if 'company' in h or 'stock' in h: ci['name']=i
                        elif 'date' in h: ci['date']=i
                        elif 'size' in h: ci['size']=i
                        elif 'price' in h or 'band' in h: ci['price']=i
                        elif 'type' in h: ci['type']=i
                    for row in tbl.select('tr')[1:]:
                        tds=row.select('td')
                        if len(tds)<3: continue
                        def _cell(k,fb=0):
                            idx=ci.get(k,fb); return tds[idx].get_text(strip=True) if idx>=0 and idx<len(tds) else ''
                        name=_cell('name',0)
                        if not name or len(name)<2: continue
                        det_url=''; ni=ci.get('name',0)
                        if ni<len(tds):
                            a=tds[ni].find('a')
                            if a and a.get('href'):
                                h2=a['href']; det_url=h2 if h2.startswith('http') else 'https://ipowatch.in'+h2
                        date_txt=_cell('date',1); type_txt=_cell('type',-1) if ci.get('type',-1)>=0 else ''
                        size_txt=_cell('size',2); price_txt=_cell('price',3)
                        open_s,close_s,status,close_obj=_parse_date(date_txt)
                        if status=='Closed' and close_obj and close_obj<cutoff: continue
                        price_num=0
                        try:
                            pb=price_txt.replace('₹','').replace(',','').replace(' to ','-').replace('to','-')
                            parts=[p.strip() for p in pb.split('-') if p.strip()]
                            price_num=float(parts[-1]) if parts else 0
                        except: pass
                        issue_size=0
                        try:
                            st=size_txt.replace('₹','').replace(',','').replace('Cr.','').replace('Cr','').strip()
                            m4=re.search(r'[\d.]+',st)
                            if m4: issue_size=float(m4.group())
                        except: pass
                        category='SME' if (type_txt and 'sme' in type_txt.lower()) or (not type_txt and issue_size and issue_size<250) else 'Mainboard'
                        ipos.append({'company':name.strip(),'symbol':'','status':status,'price_band':price_txt,'price_num':price_num,'open_date':open_s,'close_date':close_s,'issue_size':issue_size,'lot_size':0,'subscription':None,'registrar':'','category':category,'gmp':None,'detail_url':det_url})
                    if ipos: break
        except Exception as ex: print(f"[ipo-list] {ex}")

    gmp_map={}
    try:
        r2=_sess().get("https://ipowatch.in/ipo-grey-market-premium-latest-ipo-gmp/",timeout=15)
        if r2.status_code==200:
            soup2=BeautifulSoup(r2.text,'html.parser')
            for tbl in soup2.select('table'):
                rows2 = tbl.select('tr')
                if len(rows2) < 2: continue
                first_tds = rows2[0].select('td')
                if len(first_tds) < 4: continue
                # Column layout (confirmed from live scrape, no <th> headers):
                # 0=Company  1=GMP(₹)  2=Signal  3=Price  4=Est.Listing  5=Date  6=Type  7=Status
                # First row is a pseudo-header row with text like "IPO Name", "IPO GMP" — skip it
                for row in rows2:
                    tds = row.select('td')
                    if len(tds) < 4: continue
                    name = tds[0].get_text(strip=True)
                    # Skip header-like rows
                    if not name or len(name) < 2: continue
                    if 'ipo name' in name.lower() or 'company' in name.lower(): continue
                    # GMP — col 1
                    gv = None
                    try:
                        raw_gmp = tds[1].get_text(strip=True).replace('₹','').replace('+','').replace(',','').strip()
                        if raw_gmp and raw_gmp.lower() not in ('ipo gmp','gmp','n/a','-','–'):
                            gv = float(raw_gmp)
                            # Price — col 3 for sanity check
                            pv = 0
                            try:
                                pnums = re.findall(r'\d+', tds[3].get_text(strip=True).replace('₹',''))
                                if pnums: pv = float(pnums[-1])
                            except: pass
                            if 2000 <= gv <= 2099: gv = None
                            elif pv > 0 and abs(gv) > pv * 3: gv = None
                    except: gv = None
                    gmp_map[name.lower()] = {'gmp': gv, 'sub': None}
                if gmp_map: break
    except Exception as ex: print(f"[gmp] {ex}")

    def _fuzzy(name,dmap):
        nl=name.lower().strip()
        if nl in dmap: return dmap[nl]
        for k in dmap:
            if nl[:8] in k or k[:8] in nl: return dmap[k]
        words=set(nl.split())
        for k in dmap:
            if len(words & set(k.split()))>=2: return dmap[k]
        return None

    for ipo in ipos:
        g=_fuzzy(ipo['company'],gmp_map)
        if g:
            ipo['gmp']=g.get('gmp')
            if not ipo.get('subscription'): ipo['subscription']=g.get('sub')

    def _sort_key(x):
        order={'Open':0,'Upcoming':1,'Closed':2}; base=order.get(x.get('status','Upcoming'),1)
        try: days=(_dt.datetime.strptime(x['open_date'],'%d %b %Y').date()-today).days
        except: days=999
        return (base,days)
    # ── NSE fallback/merge: ipowatch fail ho ya koi IPO miss ho to NSE ki list se jodo ──
    if not _up_rows:   # Upstox se data aaya ho to dusre source se merge nahi (duplicate names se bachne ke liye)
        try:
            _have = [re.sub(r'[^a-z0-9]', '', (x.get('company') or '').lower()) for x in ipos]
            _nse_rows = _nse_ipo_rows(today, _have, cutoff)
            if _nse_rows: ipos.extend(_nse_rows)
            _ipo_diag.append({'ipowatch_rows': len(_have), 'nse_added': len(_nse_rows)})
        except Exception as ex:
            _ipo_diag.append({'nse_fallback_error': repr(ex)[:120]})
    ipos.sort(key=_sort_key)

    # ── NSE API: subscription (noOfTime) for current IPOs ────────────────────
    if not _up_rows:   # Upstox ka total_subscription already aa chuka hai
        try:
            NSE_SESSION.get("https://www.nseindia.com", timeout=8)
            NSE_SESSION.get("https://www.nseindia.com/market-data/all-upcoming-issues-ipo", timeout=6)
            rn = NSE_SESSION.get("https://www.nseindia.com/api/ipo-current-issue", timeout=10)
            _ipo_diag.append({'url':'nse ipo-current-issue','status':rn.status_code})
            if rn.status_code == 200:
                nse_items = rn.json()
                if isinstance(nse_items, dict): nse_items = nse_items.get('data', [])
                # Build map: company_name_lower → {symbol, noOfTime}
                nse_map = {}
                for ni in (nse_items or []):
                    cname = (ni.get('companyName') or '').lower().strip()
                    sym_n = ni.get('symbol','')
                    sub_t = ni.get('noOfTime')
                    try: sub_t = float(sub_t) if sub_t else None
                    except: sub_t = None
                    if cname: nse_map[cname] = {'symbol': sym_n, 'sub': sub_t}
                # Fuzzy match IPOs to NSE data
                for ipo in ipos:
                    nl = ipo['company'].lower().strip()
                    match = None
                    if nl in nse_map: match = nse_map[nl]
                    else:
                        words = [w for w in nl.split() if len(w) > 3]
                        for k, v in nse_map.items():
                            if any(w in k for w in words):
                                match = v; break
                    if match:
                        if not ipo.get('symbol') and match.get('symbol'):
                            ipo['symbol'] = match['symbol']
                        if not ipo.get('subscription') and match.get('sub') and match['sub'] > 0:
                            ipo['subscription'] = round(match['sub'], 2)
        except Exception as ex: print(f"[nse-sub] {ex}")

    # ── Detail page fetch: lot_size, registrar, subscription, gmp ────────────
    from bs4 import BeautifulSoup as _BS
    def _fetch_detail(ipo):
        try:
            det_url = ipo.get('detail_url','')
            if not det_url:
                slug = re.sub(r'[^a-z0-9]+','-',ipo['company'].lower()).strip('-')
                det_url = f"https://ipowatch.in/{slug}-ipo-date-review-price-allotment-details/"
            r = _sess().get(det_url, timeout=15)
            if r.status_code != 200: return
            soup = _BS(r.text,'html.parser')
            full_text = soup.get_text(' ')
            price_num = ipo.get('price_num',0) or 0

            # ── Lot Size ─────────────────────────────────────────────────
            for tbl in soup.select('table'):
                hdrs = [th.get_text(strip=True).lower() for th in tbl.select('tr:first-child th,tr:first-child td')]
                if not any('lot' in h or 'share' in h for h in hdrs): continue
                shares_idx = next((i for i,h in enumerate(hdrs) if 'share' in h and 'offered' not in h), 2)
                for drow in tbl.select('tr')[1:]:
                    cells = drow.select('td')
                    candidates = []
                    for ci2,cell in enumerate(cells):
                        txt = cell.get_text(strip=True).replace(',','')
                        nums = re.findall(r'^\d+$', txt.strip())
                        if nums:
                            v = int(nums[0])
                            if 1 < v <= 10000: candidates.append((ci2,v))
                    if candidates:
                        preferred = [c for c in candidates if c[0]==shares_idx]
                        ipo['lot_size'] = (preferred[0][1] if preferred else max(candidates,key=lambda x:x[1])[1])
                        break
                if ipo.get('lot_size'): break

            # ── Registrar ────────────────────────────────────────────────
            registrar = ''
            for heading in soup.find_all(['h2','h3','h4','strong','b']):
                if 'registrar' in heading.get_text(strip=True).lower():
                    for sib in heading.find_next_siblings():
                        txt = sib.get_text(strip=True)
                        if txt and 3 < len(txt) < 100 and any(c.isalpha() for c in txt):
                            registrar = txt.split('\n')[0].strip(); break
                        if sib.name in ['h2','h3','h4']: break
                    if registrar: break
            if not registrar:
                rm = re.search(r'(?:ipo\s*)?registrar\s*[:\-–]?\s*([A-Za-z][A-Za-z\s\.&]+(?:Ltd|Limited|Pvt|Services|Technologies|Intime|Fintech)[\.A-Za-z\s]*)',full_text,re.IGNORECASE)
                if rm: registrar = rm.group(1).strip()[:60]
            if not registrar:
                for kr in ['Link Intime India','KFin Technologies','Kfin Technologies','Bigshare Services','Skyline Financial','Cameo Corporate','Mas Services','Beetal Financial','Purva Sharegistry','Integrated Registry']:
                    if kr.lower() in full_text.lower(): registrar = kr; break
            if registrar:
                registrar = registrar.split('\n')[0].split('Phone')[0].split('Email')[0].strip()
                ipo['registrar'] = registrar

            # ── Subscription (text fallback) ──────────────────────────────
            if not ipo.get('subscription'):
                for pat in [r'total\s*subscription[^0-9]*(\d+\.?\d*)\s*(?:times|x)',
                             r'overall\s*(?:subscription|subscribed)[^0-9]*(\d+\.?\d*)\s*(?:times|x)?',
                             r'subscribed\s*(\d+\.?\d*)\s*(?:times|x)']:
                    sm = re.search(pat, full_text, re.IGNORECASE)
                    if sm:
                        try:
                            sv = float(sm.group(1))
                            if 0 < sv <= 5000: ipo['subscription'] = sv; break
                        except: pass

            # ── GMP from detail page (if still missing) ───────────────────
            if ipo.get('gmp') is None:
                for pat in [r'(?:today\'?s?\s*)?gmp\s*(?:is\s*)?[₹\s]*([-+]?\d{1,4})',
                             r'grey\s*market\s*premium\s*(?:is\s*)?[₹\s]*([-+]?\d{1,4})']:
                    gm = re.search(pat, full_text, re.IGNORECASE)
                    if gm:
                        try:
                            gv = float(gm.group(1))
                            if not (2000 <= gv <= 2099) and (price_num == 0 or abs(gv) <= price_num*3):
                                ipo['gmp'] = gv; break
                        except: pass

            # ── Listing date ──────────────────────────────────────────────
            if not ipo.get('est_listing'):
                lm = re.search(r'listing\s*(?:date|day)?\s*[:\-–]?\s*(\w+\s+\d{1,2},?\s*\d{4}|\d{1,2}\s+\w+\s+\d{4})',full_text,re.IGNORECASE)
                if lm: ipo['est_listing'] = lm.group(1).strip()

        except Exception as ex:
            print(f"[detail] {ipo.get('company','')} → {ex}")

    # Fetch details for all IPOs (parallel threads)
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(max_workers=2 if os.environ.get('RENDER') else 8) as ex:
        list(ex.map(_fetch_detail, [i for i in ipos if i.get('source') != 'Upstox']))   # Upstox rows me details already hain

    for ipo in ipos:
        score,reasons=_calc_ipo_score(ipo)
        ipo['score']=score; ipo['score_reasons']=reasons
    return ipos

# ══════════════════════════════════════════════════════════════════════════════
# AUTH SYSTEM — Email + Password
# ══════════════════════════════════════════════════════════════════════════════

from stockpro_db import AccountStore, StorageUnavailable, Conflict, Portfolio
_DATABASE_URL = os.environ.get('STOCKPRO_DATABASE_URL', '').strip()
if os.environ.get('RENDER') and not _DATABASE_URL:
    raise RuntimeError('Set STOCKPRO_DATABASE_URL before deploying on Render')
_accounts = AccountStore(_DATABASE_URL) if _DATABASE_URL else None
USERS_FILE = DATA_DIR / 'users.json'
_registration_lock = threading.Lock()


@app.errorhandler(StorageUnavailable)
def database_unavailable(_error):
    return jsonify(error='Database abhi available nahi hai. Thodi der baad try karo.'), 503


@app.errorhandler(Conflict)
def portfolio_conflict(_error):
    return jsonify(error='Portfolio badal gaya hai. Refresh karke dobara try karo.'), 409


def _register_user(email, name, password_hash):
    if _accounts:
        return _accounts.register(email, name, password_hash)
    with _registration_lock:
        users = _load_users()
        if email in users:
            return False
        users[email] = dict(name=name, email=email, password=password_hash,
                            created=datetime.datetime.now().isoformat())
        _save_users(users)
        return True


def _load_users():
    return read_json(USERS_FILE)

def _save_users(users):
    write_json(USERS_FILE, users)

def _current_user_id():
    """Get logged-in user's ID from session"""
    return session.get('user_id', '')

def _login_required(f):
    """Decorator — redirect to login if not logged in"""
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('user_id'):
            if request.is_json or request.path.startswith('/api/'):
                return jsonify({'error': 'Login required', 'redirect': '/login'}), 401
            return redirect('/login')
        return f(*args, **kwargs)
    return decorated

# ── Auth Routes ───────────────────────────────────────────────────────────────

@app.route('/login', methods=['GET', 'POST'])
def login_page():
    if session.get('user_id'):
        return redirect('/')
    if request.method == 'GET':
        return render_template('auth.html', mode='login')
    # POST — login
    data  = request.get_json(silent=True) or {}
    email = data.get('email', '').strip().lower()
    pwd   = data.get('password', '')
    if not email or not pwd:
        return jsonify({'error': 'Email aur password dono chahiye'}), 400
    user = _accounts.account(email) if _accounts else _load_users().get(email)
    if not user or not check_password_hash(user['password'], pwd):
        return jsonify({'error': 'Email ya password galat hai'}), 401
    session['user_id']    = email
    session['user_name']  = user.get('name', email.split('@')[0])
    session.permanent     = True
    return jsonify({'ok': True, 'name': session['user_name']})

@app.route('/register', methods=['GET', 'POST'])
def register_page():
    if session.get('user_id'):
        return redirect('/')
    if request.method == 'GET':
        return render_template('auth.html', mode='register')
    # POST — register
    data  = request.get_json(silent=True) or {}
    email = data.get('email', '').strip().lower()
    pwd   = data.get('password', '')
    name  = data.get('name', '').strip()
    if not email or not pwd or not name:
        return jsonify({'error': 'Naam, email aur password sab chahiye'}), 400
    if len(pwd) < 6:
        return jsonify({'error': 'Password kam se kam 6 characters ka hona chahiye'}), 400
    if '@' not in email or '.' not in email.split('@')[-1]:
        return jsonify({'error': 'Valid email address daalo'}), 400
    if not _register_user(email, name, generate_password_hash(pwd)):
        return jsonify({'error': 'Yeh email already registered hai'}), 409
    session['user_id']   = email
    session['user_name'] = name
    session.permanent    = True
    return jsonify({'ok': True, 'name': name})

@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')

@app.route('/api/me')
def api_me():
    uid = session.get('user_id', '')
    if not uid:
        return jsonify({'logged_in': False})
    return jsonify({
        'logged_in': True,
        'email':     uid,
        'name':      session.get('user_name', uid.split('@')[0]),
    })

def _account_id():
    from flask import abort
    uid = _current_user_id()
    if not uid:
        abort(401)
    return uid

# JSON fallback uses the same compare-and-save contract as Postgres.
# The local app runs in one process; serialize its HTTP and alert-worker writes.
_local_portfolio_lock = threading.RLock()

def _local_revision(record):
    return hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()

def _load_local_portfolio(path):
    with _local_portfolio_lock:
        record = read_json(path)
        return Portfolio(record or {'watchlist': {}, 'notes': {}, 'trades': {}},
                         _local_revision(record))

def _save_local_portfolio(path, data):
    with _local_portfolio_lock:
        if _local_revision(read_json(path)) != data.revision:
            raise Conflict()
        write_json(path, data)
        data.revision = _local_revision(data)

def _user_data():
    uid = _account_id()
    if _accounts:
        return _accounts.load(uid)
    return _load_local_portfolio(portfolio_path(DATA_DIR, uid))

def _save_user_data(data):
    uid = _account_id()
    if _accounts:
        _accounts.save(uid, data)
    else:
        _save_local_portfolio(portfolio_path(DATA_DIR, uid), data)

# ═══════════════════ ROUTES ═══════════════════════════════════════════════════

@app.route('/')
@_login_required
def home():
    return render_template('index.html')

@app.route('/api/search')
def api_search():
    q = request.args.get('q', '').strip()
    fno_only = request.args.get('fno', '').lower() in ('1', 'true', 'yes')
    if not q: return jsonify([])

    q_up = q.upper()

    try:
        # ── Local FNO match first (instant, no network) ───────────────────
        local_fno = []
        for sym in sorted(FNO_STOCKS):
            if sym.startswith(q_up) or q_up in sym:
                local_fno.append({
                    'name': sym,
                    'symbol': sym,
                    'url': f'/company/{sym}/',
                    'is_fno': True,
                    '_local': True,
                })
        # Also check instruments cache for name match
        with _instruments_lock:
            inst_copy = dict(_upstox_instruments)
        for sym, ikey in inst_copy.items():
            if sym not in FNO_STOCKS and (sym.startswith(q_up) or q_up in sym):
                local_fno.append({
                    'name': sym,
                    'symbol': sym,
                    'url': f'/company/{sym}/',
                    'is_fno': False,
                    '_local': True,
                })

        # ── Screener.in search (network) ──────────────────────────────────
        remote = []
        try:
            results = search_stock(q)
            if not results: results = search_stock(q_up)
            if not results: results = search_stock(q.lower())
            for r in (results or [])[:12]:
                item = dict(r)
                url_sym = ''
                if item.get('url'):
                    m = re.search(r'/company/([^/]+)/', item['url'])
                    if m: url_sym = m.group(1).upper()
                item['symbol'] = url_sym or item.get('symbol', '')
                item['is_fno'] = item['symbol'] in FNO_STOCKS
                item['_local'] = False
                remote.append(item)
        except Exception as se:
            print(f'[search] screener error: {se}')

        # ── Merge: remote first, then local not already in remote ─────────
        seen_syms = {r['symbol'] for r in remote if r.get('symbol')}
        merged = list(remote)
        for item in local_fno:
            if item['symbol'] not in seen_syms:
                merged.append(item)
                seen_syms.add(item['symbol'])

        # FNO filter
        if fno_only:
            merged = [x for x in merged if x.get('is_fno')]

        # Sort: FNO first, then exact prefix match first
        def sort_key(x):
            sym = x.get('symbol', '')
            is_fno = x.get('is_fno', False)
            exact_prefix = sym.startswith(q_up)
            return (0 if is_fno else 1, 0 if exact_prefix else 1, sym)

        merged.sort(key=sort_key)
        return jsonify(merged[:15])
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/fno_stocks')
def api_fno_stocks():
    """Return full FNO stocks list for option chain symbol picker"""
    q = request.args.get('q','').strip().upper()
    stocks = sorted(FNO_STOCKS)
    if q:
        stocks = [s for s in stocks if q in s]
    return jsonify(stocks)

# ── Screener.in rate-limit (HTTP 429 "Too many requests") se bachav ─────────────────────────────────
# Pehle error page ka heading hi company ka naam ban jata tha. Ab: throttle + retry + cache (+ purana data fallback).
_scr_lock = threading.Lock()
_scr_last = {'t': 0.0}
_scr_cache = {}                      # url -> (time, data)
_SCR_MIN_GAP = 1.2                   # do Screener requests ke beech kam se kam itne second

def _screener_limited(d):
    """True agar Screener ne block/limit wala page diya ho ya data khali ho."""
    if not d or not isinstance(d, dict): return True
    nm = str(d.get('name') or d.get('company') or '').strip().lower()
    return any(x in nm for x in ('too many requests', 'rate limit', 'access denied', 'just a moment', 'service unavailable', 'forbidden'))

def _fetch_stock_safe(url, ttl=900):
    """(data, state): state = 'cache' | 'fresh' | 'stale' (limit ke time purana data) | 'limited' (data None)."""
    import copy as _copy
    c = _scr_cache.get(url)
    if c and time.time() - c[0] < ttl:
        return _copy.deepcopy(c[1]), 'cache'
    for wait in (0, 3, 8):                              # 429 par 3s aur 8s ruk kar dobara
        if wait: time.sleep(wait)
        with _scr_lock:
            gap = _SCR_MIN_GAP - (time.time() - _scr_last['t'])
            if gap > 0: time.sleep(gap)
            _scr_last['t'] = time.time()
        try: d = fetch_stock(url)
        except Exception as ex:
            print(f'[screener] {url}: {ex}'); d = None
        if not _screener_limited(d):
            if len(_scr_cache) >= 64: _scr_cache.clear()
            _scr_cache[url] = (time.time(), d)
            return _copy.deepcopy(d), 'fresh'
        print(f'[screener] rate-limited/khali: {url}')
    if c: return _copy.deepcopy(c[1]), 'stale'
    return None, 'limited'

_SCR_LIMIT_MSG = 'Screener.in ne abhi rate-limit laga diya (Too many requests). 1-2 minute baad dobara try karo.'

@app.route('/api/analyze')
def api_analyze():
    url=request.args.get('url','').strip(); sym=request.args.get('sym','').strip().upper()
    if not url and not sym: return jsonify({'error':'url or sym required'}),400
    try:
        # Handle relative URLs from screener search results
        if url and url.startswith('/'):
            url = 'https://www.screener.in' + url
        if url: data, _st = _fetch_stock_safe(url)
        else:
            data, _st = _fetch_stock_safe(f"https://www.screener.in/company/{sym}/consolidated/")
            if data is not None and not data.get('market_cap'):
                _d2, _st2 = _fetch_stock_safe(f"https://www.screener.in/company/{sym}/")
                if _d2 is not None: data, _st = _d2, _st2
        if data is None:
            return jsonify({'error': _SCR_LIMIT_MSG, 'rate_limited': True}), 429
        if _st == 'stale':
            data['stale'] = True; data['stale_note'] = 'Screener rate-limit: purana data dikh raha hai'
        symbol=data.get('nse_symbol') or sym
        nse={}
        if symbol:
            try: nse=fetch_nse_live(symbol)
            except: pass
        data['nse']=nse
        data['checklist']={t:_evaluate_checklist(data,t) for t in ['swing','positional','longterm']}
        # Returns (1D/1W/1M/YTD/1Y/3Y/5Y/MAX)
        if symbol:
            try:
                import yfinance as yf
                hist=yf.download(f"{symbol}.NS",period="max",interval="1d",auto_adjust=True,progress=False)
                if hist is not None and not hist.empty:
                    if hasattr(hist.columns,'levels'): hist.columns=hist.columns.get_level_values(0)
                    try: hist.index=hist.index.tz_localize(None) if hist.index.tzinfo else hist.index
                    except: pass
                    hist=hist[['Close']].dropna()
                    data['returns']=_calc_returns(hist['Close'], _live_price_quick(symbol))
            except: data['returns']={}
        return jsonify(_clean_dict(data))
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error':str(e)}),500

@app.route('/api/direct/<sym>')
def api_direct(sym):
    sym=sym.upper().strip()
    try:
        res=search_stock(sym); url=None
        if res:
            for r in res:
                m=re.search(r'/company/([^/]+)/',r.get('url','').upper())
                if m and m.group(1)==sym: url=r['url']; break
            if not url:
                for r in res:
                    if sym in (r.get('name','') or '').upper(): url=r['url']; break
            if not url: url=res[0].get('url','')
        if url:
            data, _st = _fetch_stock_safe(f"https://www.screener.in{url}")
            if data is None:
                return jsonify({'error': _SCR_LIMIT_MSG, 'rate_limited': True}), 429
            nse=fetch_nse_live(sym)
            data['nse']=nse
            data['checklist']={t:_evaluate_checklist(data,t) for t in ['swing','positional','longterm']}
            return jsonify(_clean_dict(data))
        return jsonify({'error':f'{sym} screener pe nahi mila'}),404
    except Exception as e: return jsonify({'error':str(e)}),500

@app.route('/api/technical/<sym>')
def api_technical(sym):
    fd = {}
    try:
        r = request.args.get('fdata', '')
        if r: fd = json.loads(r)
    except: pass
    # Accept both frontend names (day/week/month) and backend names (swing/positional/longterm)
    mode_raw = request.args.get('mode', 'swing')
    mode_map = {'day': 'swing', 'week': 'positional', 'month': 'longterm'}
    mode = mode_map.get(mode_raw, mode_raw)
    try: return jsonify(_compute_technical(sym.upper(), fd, mode=mode))
    except Exception as e: return jsonify({'error': str(e)}), 500

@app.route('/api/returns/<sym>')
def api_returns(sym):
    try:
        import yfinance as yf
        hist=yf.download(f"{sym.upper()}.NS",period="max",interval="1d",auto_adjust=True,progress=False)
        if hist is None or hist.empty: hist=yf.Ticker(f"{sym.upper()}.NS").history(period="max",auto_adjust=True,actions=False)
        if hist is None or hist.empty: return jsonify({})
        if hasattr(hist.columns,'levels'): hist.columns=hist.columns.get_level_values(0)
        try: hist.index=hist.index.tz_localize(None) if hist.index.tzinfo else hist.index
        except: pass
        hist=hist[['Close']].dropna()
        if hist.empty: return jsonify({})
        return jsonify(_calc_returns(hist['Close'], _live_price_quick(sym.upper())))
    except Exception as e: return jsonify({'error':str(e)}),500

@app.route('/api/live/<sym>')
def api_live(sym):
    sym = sym.upper()

    # ── 1. Upstox full market quote (has ltp + prev close → change calc) ─────
    if _upstox_token:
        try:
            import requests as _rq
            ikey = _get_instrument_key(sym)
            if ikey:
                ikey_enc = ikey.replace('|','%7C').replace(' ','%20')
                r = _rq.get(
                    f'https://api.upstox.com/v2/market-quote/quotes?instrument_key={ikey_enc}',
                    headers=_upstox_headers(), timeout=8)
                if r.status_code == 200:
                    qd = r.json().get('data', {})
                    if qd:
                        v = list(qd.values())[0]
                        ltp   = float(v.get('last_price', 0) or 0)
                        ohlc  = v.get('ohlc', {}) or {}
                        prev  = float(ohlc.get('close', 0) or 0)
                        chg   = round(ltp - prev, 2) if prev else 0.0
                        if abs(chg) < 1e-9 and ltp:      # close ke baad ohlc.close = aaj ka close
                            try: nc = float(v.get('net_change', 0) or 0)
                            except: nc = 0.0
                            if nc: chg = round(nc, 2); prev = ltp - nc
                            else:
                                _pcm = _upstox_prev_close_map([(sym, ikey)])
                                if _pcm.get(sym): prev = _pcm[sym]; chg = round(ltp - prev, 2)
                        chg_p = round((ltp - prev) / prev * 100, 2) if prev > 0 else 0.0
                        if ltp:
                            return jsonify({
                                'ltp': ltp, 'change': chg, 'change_pct': chg_p,
                                'symbol': sym, 'source': 'upstox',
                                'high': float(ohlc.get('high', 0) or 0),
                                'low':  float(ohlc.get('low',  0) or 0),
                                'open': float(ohlc.get('open', 0) or 0),
                            })
        except Exception as ex:
            print(f'[Upstox live] {sym}: {ex}')

    # ── 2. NSE fallback ───────────────────────────────────────────────────────
    try:
        data = fetch_nse_live(sym)
        if data and data.get('ltp') and float(data.get('ltp', 0)) > 0:
            return jsonify(data)
    except: pass

    # ── 3. yfinance fallback (always works) ───────────────────────────────────
    try:
        import yfinance as yf
        idx_map = {'NIFTY':'^NSEI','BANKNIFTY':'^NSEBANK','FINNIFTY':'NIFTY_FIN_SERVICE.NS','SENSEX':'^BSESN'}
        yf_sym = idx_map.get(sym, f'{sym}.NS')
        t = yf.Ticker(yf_sym)
        hist = t.history(period='2d', interval='1d', auto_adjust=True)
        if hist is not None and not hist.empty:
            ltp  = round(float(hist['Close'].iloc[-1]), 2)
            chg  = 0.0; chg_p = 0.0
            if len(hist) >= 2:
                prev = float(hist['Close'].iloc[-2])
                if prev > 0:
                    chg   = round(ltp - prev, 2)
                    chg_p = round((ltp - prev) / prev * 100, 2)
            return jsonify({'ltp': ltp, 'change': chg, 'change_pct': chg_p,
                            'symbol': sym, 'source': 'yfinance'})
    except Exception as ex:
        print(f'[yfinance live] {sym}: {ex}')

    return jsonify({'error': f'{sym} ka live price nahi mila'}), 404

@app.route('/api/price/<sym>')
def api_price(sym):
    sym = sym.upper()
    # Try Upstox first
    if _upstox_token:
        try:
            import requests as _rq
            ikey = _get_instrument_key(sym)
            if ikey:
                ikey_enc = ikey.replace('|','%7C').replace(' ','%20')
                r = _rq.get(
                    f'https://api.upstox.com/v2/market-quote/ltp?instrument_key={ikey_enc}',
                    headers=_upstox_headers(), timeout=5)
                if r.status_code == 200:
                    qd = r.json().get('data', {})
                    if qd:
                        v = list(qd.values())[0]
                        ltp = v.get('last_price', 0) or v.get('ltp', 0)
                        if ltp:
                            return jsonify({'price': ltp, 'symbol': sym, 'source': 'upstox'})
        except: pass
    try:
        p=fetch_best_live_price(sym); return jsonify({'price':p,'symbol':sym})
    except Exception as e: return jsonify({'error':str(e)}),500

@app.route('/api/market/<dtype>')
def api_market(dtype):
    try:
        return jsonify(_fetch_market_data_new(dtype))
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error':str(e)}),500

def _fetch_market_data_new(dtype):
    """
    NSE market data — confirmed working endpoints (May 2026)
    gainers/losers: live-analysis-variations → allSec.data
    volume/active/52high/52low: equity-stockIndices → data (sorted client-side)
    """
    import math

    def _safe_float(v):
        try:
            f = float(str(v).replace(',',''))
            return None if (math.isnan(f) or math.isinf(f)) else f
        except: return None

    def _pct(ltp, prev):
        if ltp and prev and prev != 0:
            return round((ltp - prev) / prev * 100, 2)
        return 0.0

    # Warm up NSE session
    try:
        NSE_SESSION.get("https://www.nseindia.com", timeout=8)
    except: pass

    # ── GAINERS / LOSERS ─────────────────────────────────────────────────────
    if dtype in ('gainers', 'losers'):
        page_map = {
            'gainers': 'https://www.nseindia.com/market-data/top-gainers-losers',
            'losers':  'https://www.nseindia.com/market-data/top-gainers-losers',
        }
        idx_map = {'gainers': 'gainers', 'losers': 'loosers'}
        try:
            NSE_SESSION.get(page_map[dtype], timeout=8)
            r = NSE_SESSION.get(
                f"https://www.nseindia.com/api/live-analysis-variations?index={idx_map[dtype]}",
                timeout=15)
            if r.status_code != 200: return []
            data = r.json()
            # allSec.data has all-segment stocks
            items = []
            for key in ['allSec', 'NIFTY', 'SecGtr20', 'SecLwr20', 'FOSec']:
                v = data.get(key, {})
                if isinstance(v, dict):
                    raw = [x for x in v.get('data', []) if isinstance(x, dict)]
                    items.extend(raw)
            # Deduplicate by symbol
            seen = set(); rows = []
            for item in items:
                sym = item.get('symbol','')
                if sym and sym not in seen:
                    seen.add(sym)
                    ltp  = _safe_float(item.get('ltp'))
                    prev = _safe_float(item.get('prev_price'))
                    net  = _safe_float(item.get('net_price'))  # % change directly
                    chg  = net if net is not None else _pct(ltp, prev)
                    rows.append({
                        'symbol':     sym,
                        'company':    item.get('company_name', sym),
                        'ltp':        ltp or 0,
                        'change_pct': chg,
                        'volume':     _safe_float(item.get('trade_quantity')) or 0,
                        'high':       _safe_float(item.get('high_price')),
                        'low':        _safe_float(item.get('low_price')),
                        'prev':       prev,
                    })
            # Sort
            rows.sort(key=lambda x: x['change_pct'], reverse=(dtype == 'gainers'))
            return rows[:50]
        except Exception as ex:
            print(f"[market-{dtype}] {ex}")
            return []

    # ── VOLUME / ACTIVE / 52HIGH / 52LOW ─────────────────────────────────────
    # Use NIFTY 500 index constituents and sort by relevant metric
    raw_items = []

    # 1. Try NSE library (most reliable)
    try:
        import tempfile
        from nse import NSE as _NSE
        _n = _NSE(tempfile.gettempdir())
        data = _n.listEquityStocksByIndex('NIFTY 500')
        _n.exit()
        if data and data.get('data'):
            raw_items = data['data']
    except Exception as ex:
        print(f'[market NSE lib] {ex}')

    # 2. Fallback: NSE SESSION API
    if not raw_items:
        try:
            page_map2 = {
                'volume': 'https://www.nseindia.com/market-data/volume-gainers-spurts',
                'active': 'https://www.nseindia.com/market-data/most-active-equities',
                '52high': 'https://www.nseindia.com/market-data/52-week-high-equity-market',
                '52low':  'https://www.nseindia.com/market-data/52-week-low-equity-market',
            }
            NSE_SESSION.get(page_map2.get(dtype, 'https://www.nseindia.com'), timeout=8)
            r = NSE_SESSION.get(
                "https://www.nseindia.com/api/equity-stockIndices?index=NIFTY%20500",
                timeout=15)
            if r.status_code == 200:
                raw_items = r.json().get('data', [])
        except Exception as ex:
            print(f'[market NSE session] {ex}')

    if not raw_items:
        return []

    rows = []
    for item in raw_items:
        sym = (item.get('symbol') or '').strip()
        if not sym or sym in ('NIFTY 500', 'NIFTY500'): continue
        ltp    = _safe_float(item.get('lastPrice') or item.get('last_price') or item.get('ltp'))
        prev   = _safe_float(item.get('previousClose') or item.get('prev_close'))
        chg    = _safe_float(item.get('pChange') or item.get('perChange')) or _pct(ltp, prev)
        vol    = _safe_float(item.get('totalTradedVolume') or item.get('volume')) or 0
        high52 = _safe_float(item.get('yearHigh') or item.get('52w_high'))
        low52  = _safe_float(item.get('yearLow')  or item.get('52w_low'))
        comp   = sym
        if isinstance(item.get('meta'), dict):
            comp = item['meta'].get('companyName', sym)
        rows.append({
            'symbol':     sym,
            'company':    comp,
            'ltp':        ltp or 0,
            'change_pct': chg or 0,
            'volume':     vol,
            'high52':     high52,
            'low52':      low52,
        })

    if dtype == 'volume':
        rows.sort(key=lambda x: x['volume'], reverse=True)
    elif dtype == 'active':
        rows.sort(key=lambda x: abs(x['change_pct']), reverse=True)
    elif dtype == '52high':
        def near_high(r):
            if r['high52'] and r['ltp']:
                return (r['ltp'] / r['high52']) * 100
            return 0
        rows = [r for r in rows if r['high52'] and r['ltp'] and r['ltp'] >= r['high52'] * 0.95]
        rows.sort(key=near_high, reverse=True)
    elif dtype == '52low':
        def near_low(r):
            if r['low52'] and r['ltp']:
                return (r['ltp'] / r['low52']) * 100
            return 999
        rows = [r for r in rows if r['low52'] and r['ltp'] and r['ltp'] <= r['low52'] * 1.05]
        rows.sort(key=near_low)

    return rows[:50]

@app.route('/api/indices')
def api_indices():
    try: return jsonify(_fetch_all_indices())
    except Exception as e: return jsonify({'error':str(e)}),500

def _upstox_prev_close_map(ikeys):
    """{SYMBOL: previous trading day close} — Upstox v3 OHLC (prev_ohlc.close)."""
    import requests as _rq
    out = {}
    for i in range(0, len(ikeys), 100):
        batch = ikeys[i:i+100]
        ke = ','.join(k for _, k in batch).replace('|', '%7C').replace(' ', '%20')
        try:
            r = _rq.get(f'https://api.upstox.com/v3/market-quote/ohlc?instrument_key={ke}&interval=1d',
                        headers=_upstox_headers(), timeout=12)
            if r.status_code == 200:
                for k, v in (r.json().get('data') or {}).items():
                    sp = k.split(':')[-1].split('|')[-1].upper()
                    pc = float((v.get('prev_ohlc') or {}).get('close') or 0)
                    if pc > 0: out[sp] = pc
            else:
                print(f'[prev_close] HTTP {r.status_code}: {r.text[:200]}')
        except Exception as ex:
            print(f'[prev_close] {ex}')
    return out

def _get_prices_upstox(syms):
    """Batch fetch live prices from Upstox. Always returns all symbols (ltp=0 if unavailable)."""
    if not _upstox_token or not _upstox_instruments:
        return [{'symbol': s, 'ltp': 0, 'chg': 0.0} for s in syms]
    try:
        import requests as _rq2
        ikeys = []
        with _instruments_lock:
            for s in syms:
                k = _upstox_instruments.get(s)
                if k: ikeys.append((s, k))

        lmap = {}; cmap = {}
        # Process in batches of 100
        for i in range(0, len(ikeys), 100):
            batch = ikeys[i:i+100]
            kp = ','.join(k for _, k in batch)
            ke = kp.replace('|', '%7C').replace(' ', '%20')
            try:
                r = _rq2.get(
                    f'https://api.upstox.com/v2/market-quote/quotes?instrument_key={ke}',
                    headers=_upstox_headers(), timeout=12)
                if r.status_code == 200:
                    for k, v in r.json().get('data', {}).items():
                        sp = k.split(':')[-1].split('|')[-1].upper()
                        ltp  = float(v.get('last_price', 0) or 0)
                        prev = float((v.get('ohlc') or {}).get('close', 0) or 0)
                        lmap[sp] = ltp
                        chg_p = round((ltp - prev) / prev * 100, 2) if prev > 0 else 0.0
                        if abs(chg_p) < 1e-9 and ltp:   # close ke baad ohlc.close = aaj ka close
                            try: nc = float(v.get('net_change', 0) or 0)
                            except: nc = 0.0
                            if nc and (ltp - nc) > 0:
                                chg_p = round(nc / (ltp - nc) * 100, 2)
                        cmap[sp] = chg_p
            except: pass

        # Abhi bhi 0 ho to Upstox v3 ka prev_ohlc.close (pichle din ki close) use karo
        zero = [(s, k) for s, k in ikeys if abs(cmap.get(s, 0.0)) < 1e-9 and lmap.get(s)]
        if zero:
            pcm = _upstox_prev_close_map(zero)
            for s, _k in zero:
                pc = pcm.get(s)
                if pc: cmap[s] = round((lmap[s] - pc) / pc * 100, 2)

        # Always return ALL symbols — ltp=0 if price not available
        return [{'symbol': s, 'ltp': round(lmap.get(s, 0), 2), 'chg': cmap.get(s, 0.0)}
                for s in syms]
    except Exception as ex:
        print(f'[_get_prices_upstox] {ex}')
        return [{'symbol': s, 'ltp': 0, 'chg': 0.0} for s in syms]

@app.route('/api/debug-index')
def api_debug_index():
    """Debug: har source ko alag chalao. Use: /api/debug-index?index=NIFTY REALTY"""
    import traceback, tempfile
    from urllib.parse import quote as _q
    idx = request.args.get('index', 'NIFTY REALTY').strip()
    out = {'index': idx}
    # 1. nse library
    try:
        from nse import NSE as _NSE
        out['nse_lib_methods'] = [m for m in dir(_NSE) if not m.startswith('_')]
        _n = _NSE(tempfile.gettempdir())
        d = _n.listEquityStocksByIndex(idx); _n.exit()
        items = (d or {}).get('data', [])
        out['nse_lib'] = {'count': len(items), 'first_2_raw': items[:2]}
    except Exception as e:
        out['nse_lib'] = {'error': repr(e)}
    # 2. NSE direct
    try:
        NSE_SESSION.get('https://www.nseindia.com/market-data/live-equity-market', timeout=8)
        r = NSE_SESSION.get('https://www.nseindia.com/api/equity-stockIndices?index=' + _q(idx), timeout=15)
        try:    js = r.json()
        except: js = {}
        items = js.get('data', []) if isinstance(js, dict) else []
        out['nse_direct'] = {'http': r.status_code, 'count': len(items),
                             'first_2_raw': items[:2], 'body_head': r.text[:200] if not items else ''}
    except Exception as e:
        out['nse_direct'] = {'error': repr(e)}
    # 3. Upstox token / instruments status
    out['upstox'] = {'token_set': bool(_upstox_token), 'instruments': len(_upstox_instruments)}
    try:
        t = [(x, _upstox_instruments.get(x)) for x in ('DLF', 'LODHA') if _upstox_instruments.get(x)]
        out['upstox']['prev_close_test'] = _upstox_prev_close_map(t)
        out['upstox']['prices_test'] = _get_prices_upstox(['DLF', 'LODHA'])
    except Exception as e:
        out['upstox']['test_error'] = repr(e)
    return jsonify(out)

@app.route('/api/index-stocks')
def api_index_stocks():
    idx = request.args.get('index', '').strip()
    if not idx: return jsonify([])

    # INDIA VIX = volatility index, no constituent stocks
    if idx == 'INDIA VIX':
        return jsonify([])

    # ── 1. NSE Library (most accurate — same data as nseindia.com heatmap) ────────
    try:
        import tempfile
        from nse import NSE as _NSE
        _n = _NSE(tempfile.gettempdir())
        data = _n.listEquityStocksByIndex(idx)
        _n.exit()
        if data and data.get('data'):
            rows = []
            for item in data['data']:
                sym = (item.get('symbol') or item.get('meta', {}).get('symbol') or '').strip()
                if not sym or sym == idx: continue
                try:    ltp = float(item.get('lastPrice', 0) or 0)
                except: ltp = 0.0
                try:    chg = float(item.get('pChange', item.get('percentChange', 0)) or 0)
                except: chg = 0.0
                rows.append({'symbol': sym, 'ltp': round(ltp, 2), 'chg': round(chg, 2)})
            if rows:
                return jsonify(rows)
    except Exception as ex:
        print(f'[NSE lib] {idx}: {ex}')
    # ── 1b. NSE direct API (NSE_SESSION) — pChange market close ke baad bhi sahi ──
    try:
        from urllib.parse import quote as _q
        NSE_SESSION.get('https://www.nseindia.com/market-data/live-equity-market', timeout=8)
        _r = NSE_SESSION.get(
            'https://www.nseindia.com/api/equity-stockIndices?index=' + _q(idx), timeout=15)
        if _r.status_code == 200:
            rows = []
            for item in _r.json().get('data', []):
                sym = (item.get('symbol') or '').strip()
                if not sym or sym.upper() == idx.upper() or item.get('priority') == 1:
                    continue   # pehli row index khud hoti hai
                try:    ltp = float(str(item.get('lastPrice', 0) or 0).replace(',', ''))
                except: ltp = 0.0
                try:
                    chg = float(str(item.get('pChange', 0) or 0).replace(',', ''))
                except:
                    chg = 0.0
                if not chg:
                    try:
                        prev = float(str(item.get('previousClose', 0) or 0).replace(',', ''))
                        if ltp and prev: chg = (ltp - prev) / prev * 100
                    except: pass
                rows.append({'symbol': sym, 'ltp': round(ltp, 2), 'chg': round(chg, 2)})
            if rows:
                return jsonify(rows)
        else:
            print(f'[NSE direct] {idx}: HTTP {_r.status_code}')
    except Exception as ex:
        print(f'[NSE direct] {idx}: {ex}')

    NSE_CSV = {
        'NIFTY 50': 'ind_nifty50list.csv', 'NIFTY NEXT 50': 'ind_niftynext50list.csv',
        'NIFTY 100': 'ind_nifty100list.csv', 'NIFTY 200': 'ind_nifty200list.csv',
        'NIFTY 500': 'ind_nifty500list.csv', 'NIFTY TOTAL MKT': 'ind_niftytotalmarket_list.csv',
        'NIFTY MIDCAP 50': 'ind_niftymidcap50list.csv', 'NIFTY MIDCAP 100': 'ind_niftymidcap100list.csv',
        'NIFTY MIDCAP 150': 'ind_niftymidcap150list.csv', 'NIFTY SMLCAP 50': 'ind_niftysmallcap50list.csv',
        'NIFTY SMLCAP 100': 'ind_niftysmallcap100list.csv', 'NIFTY SMLCAP 250': 'ind_niftysmallcap250list.csv',
        'NIFTY MIDSML 400': 'ind_niftymidsmallcap400list.csv', 'NIFTY MICROCAP250': 'ind_niftymicrocap250_list.csv',
        'NIFTY LARGEMID250': 'ind_niftylargemidcap250list.csv', 'NIFTY MID SELECT': 'ind_niftymidcapselect_list.csv',
        'NIFTY500 MULTICAP': 'ind_nifty500list.csv', 'NIFTY500 LMS EQL': 'ind_nifty500list.csv',
        'NIFTY FPI 150': 'ind_nifty500list.csv',
        'NIFTY BANK': 'ind_niftybanklist.csv', 'NIFTY AUTO': 'ind_niftyautolist.csv',
        'NIFTY IT': 'ind_niftyitlist.csv', 'NIFTY PHARMA': 'ind_niftypharmalist.csv',
        'NIFTY FMCG': 'ind_niftyfmcglist.csv', 'NIFTY METAL': 'ind_niftymetallist.csv',
        'NIFTY REALTY': 'ind_niftyrealtylist.csv', 'NIFTY PSU BANK': 'ind_niftypsubanklist.csv',
        'NIFTY FIN SERVICE': 'ind_niftyfinancelist.csv', 'NIFTY FINSRV25 50': 'ind_niftyfinancialservices25_50list.csv',
        'NIFTY MEDIA': 'ind_niftymedialist.csv', 'NIFTY OIL AND GAS': 'ind_niftyoilgaslist.csv',
        'NIFTY HEALTHCARE': 'ind_niftyhealthcarelist.csv', 'NIFTY CONSR DURBL': 'ind_niftyconsumerdurableslist.csv',
        'NIFTY PVT BANK': 'ind_nifty_privatebanklist.csv', 'NIFTY MIDSML HLTH': 'ind_niftymidsmallhealthcare_list.csv',
        'NIFTY500 HEALTH': 'ind_niftyhealthcarelist.csv',
        'NIFTY COMMODITIES': 'ind_niftycommoditieslist.csv', 'NIFTY CONSUMPTION': 'ind_niftyconsumptionlist.csv',
        'NIFTY CPSE': 'ind_niftycpselist.csv', 'NIFTY ENERGY': 'ind_niftyenergylist.csv',
        'NIFTY INFRA': 'ind_niftyinfralist.csv', 'NIFTY MNC': 'ind_niftymnclist.csv',
        'NIFTY PSE': 'ind_niftypselist.csv', 'NIFTY INDIA MFG': 'ind_niftyindiamanufacturing_list.csv',
        'NIFTY IND DEFENCE': 'ind_niftyindiadefence_list.csv', 'NIFTY MOBILITY': 'ind_niftymobility_list.csv',
        'NIFTY IND TOURISM': 'ind_niftyindiatourism_list.csv', 'NIFTY COREHOUSING': 'ind_niftycorehousing_list.csv',
        'NIFTY MS IND CONS': 'ind_niftymidsmallindiaconsumption_list.csv',
        'NIFTY M150 QLTY50': 'ind_niftymidcap150quality50list.csv',
        'NIFTY DIV OPPS 50': 'ind_nifty500list.csv', 'NIFTY50 VALUE 20': 'ind_nifty50list.csv',
        'NIFTY100 QUALTY30': 'ind_nifty100list.csv', 'NIFTY50 EQL WGT': 'ind_nifty50list.csv',
        'NIFTY100 EQL WGT': 'ind_nifty100list.csv', 'NIFTY100 LOWVOL30': 'ind_nifty100list.csv',
        'NIFTY ALPHA 50': 'ind_nifty500list.csv', 'NIFTY200 QUALTY30': 'ind_nifty200list.csv',
        'NIFTY ALPHALOWVOL': 'ind_nifty500list.csv', 'NIFTY200MOMENTM30': 'ind_nifty200list.csv',
        'NIFTYM150MOMNTM50': 'ind_niftymidcap150list.csv', 'NIFTY200 ALPHA 30': 'ind_nifty200list.csv',
        'NIFTY500MOMENTM50': 'ind_nifty500list.csv', 'NIFTYMS400 MQ 100': 'ind_niftymidsmallcap400list.csv',
        'NIFTYSML250MQ 100': 'ind_niftysmallcap250list.csv', 'NIFTY TOP 10 EW': 'ind_nifty50list.csv',
        'NIFTY AQL 30': 'ind_nifty500list.csv', 'NIFTY AQLV 30': 'ind_nifty500list.csv',
        'NIFTY HIGHBETA 50': 'ind_nifty500list.csv', 'NIFTY LOW VOL 50': 'ind_nifty500list.csv',
        'NIFTY QLTY LV 30': 'ind_nifty500list.csv', 'NIFTY SML250 Q50': 'ind_niftysmallcap250list.csv',
        'NIFTY TOP 15 EW': 'ind_nifty100list.csv', 'NIFTY100 ALPHA 30': 'ind_nifty100list.csv',
        'NIFTY200 VALUE 30': 'ind_nifty200list.csv', 'NIFTY500 EW': 'ind_nifty500list.csv',
        'NIFTY MULTI MQ 50': 'ind_nifty500list.csv', 'NIFTY500 VALUE 50': 'ind_nifty500list.csv',
        'NIFTY TOP 20 EW': 'ind_nifty200list.csv', 'NIFTY500 QLTY50': 'ind_nifty500list.csv',
        'NIFTY500 LOWVOL50': 'ind_nifty500list.csv', 'NIFTY500 MQVLV50': 'ind_nifty500list.csv',
        'NIFTY500 FLEXICAP': 'ind_nifty500list.csv', 'NIFTY TMMQ 50': 'ind_nifty500list.csv',
        'NIFTY GROWSECT 15': 'ind_nifty100list.csv', 'NIFTY50 USD': 'ind_nifty50list.csv',
        # These below use parent CSV only because they have SAME constituents, different weights
        # NSE library will give exact count above; CSV is used only as fallback
        'NIFTY100 LIQ 15': None, 'NIFTY MID LIQ 15': None,  # 15 stocks - NSE lib handles
        'NIFTY100 ESG': None, 'NIFTY100ESGSECLDR': None, 'NIFTY100 ENH ESG': None,
        'NIFTY TATA 25 CAP': None,  # 25 stocks - NSE lib handles
        'NIFTY MULTI MFG': None, 'NIFTY MULTI INFRA': None,
        'NIFTY NEW CONSUMP': None, 'NIFTY CORP MAATR': None,
        'NIFTY NONCYC CONS': None, 'NIFTY RURAL': None,
        'NIFTY SHARIAH 25': None, 'NIFTY50 SHARIAH': None, 'NIFTY500 SHARIAH': None,
        'NIFTY SME EMERGE': None,
        'NIFTY WAVES': None, 'NIFTYCONGLOMERATE': None,
        'NIFTY IPO': None,  # 50 stocks - NSE lib handles, not 250
        'NIFTY FPI 150': None, 'NIFTY500 LMS EQL': None, 'NIFTY500 MULTICAP': None,
        # Indices with no CSV available - NSE lib handles these
        'NIFTY CHEMICALS': None, 'NIFTY EV': None, 'NIFTY HOUSING': None,
        'NIFTY CAPITAL MKT': None, 'NIFTY IND DIGITAL': None, 'NIFTY MS FIN SERV': None,
        'NIFTY MS IT TELCM': None, 'NIFTY SERV SECTOR': None, 'NIFTY TRANS LOGIS': None,
        'NIFTY RAILWAYSPSU': None, 'NIFTY FINSEREXBNK': None, 'NIFTY INFRALOG': None,
        'NIFTY INTERNET': None,
    }

    csv_file = NSE_CSV.get(idx)
    if csv_file:  # None means "no valid CSV — use NSE lib or fallback only"
        try:
            import csv as _csv, io as _io
            import requests as _rq2
            csv_url = f'https://archives.nseindia.com/content/indices/{csv_file}'
            r = _rq2.get(csv_url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=10)
            if r.status_code == 200:
                reader = _csv.DictReader(_io.StringIO(r.text))
                syms_from_csv = [row.get('Symbol','').strip() for row in reader if row.get('Symbol','').strip()]
                if syms_from_csv:
                    rows = _get_prices_upstox(syms_from_csv)
                    return jsonify(rows if rows else [{'symbol': s, 'ltp': 0, 'chg': 0.0} for s in syms_from_csv])
        except Exception as ex:
            print(f'[CSV] {idx}: {ex}')

    # ── 3. Upstox batch for hardcoded fallback lists ───────────────────────────
    IDX_FALLBACK = {
        'NIFTY CHEMICALS':   ['PIDILITIND','SRF','DEEPAKNTR','NAVINFLUOR','ATUL','FINEORG','TATACHEM','GNFC','AARTI','VINATI','UPL','COROMANDEL','CHAMBLFERT','GSFC','SUMICHEM','AARTIIND','CLEAN','FLUOROCHEM','ALKYLAMINE','PIIND'],
        'NIFTY EV':          ['TATAMOTORS','M&M','BAJAJ-AUTO','TVSMOTOR','HEROMOTOCO','MOTHERSON','EXIDEIND','LUMAXIND','OLECTRA','GOLDSTONE','MINDA','SUBROS','SUPRAJIT'],
        'NIFTY HOUSING':     ['DLF','GODREJPROP','OBEROIRLTY','PRESTIGE','PHOENIXLTD','SOBHA','BRIGADE','MAHLIFE','LODHA','RAYMOND','KOLTEPATIL','SUNTECK','PURAVANKARA'],
        'NIFTY CAPITAL MKT': ['BSE','CDSL','MCX','NAUKRI','HDFCAMC','MUTHOOTFIN','ANGELONE','CAMS','IIFLSEC','MFSL','NIPPONFUND','MOTILALOFS'],
        'NIFTY IND DIGITAL': ['TCS','INFY','HCLTECH','WIPRO','TECHM','BHARTIARTL','NAUKRI','IRCTC','PERSISTENT','COFORGE','MPHASIS','LTTS','INDIAMART','ZOMATO'],
        'NIFTY MS FIN SERV': ['HDFCBANK','ICICIBANK','KOTAKBANK','AXISBANK','BAJFINANCE','BAJAJFINSV','SBIN','HDFCLIFE','SBILIFE','ICICIGI','ICICIPRULI','MUTHOOTFIN','CHOLAFIN'],
        'NIFTY MS IT TELCM': ['TCS','INFY','HCLTECH','WIPRO','TECHM','MPHASIS','LTTS','COFORGE','PERSISTENT','OFSS','BHARTIARTL','INDUSTOWER'],
        'NIFTY SERV SECTOR': ['TCS','INFY','HCLTECH','WIPRO','TECHM','BHARTIARTL','ICICIBANK','HDFCBANK','KOTAKBANK','AXISBANK','SBIN','LT','IRCTC','NAUKRI','INDHOTEL'],
        'NIFTY TRANS LOGIS': ['ADANIPORTS','CONCOR','IRCTC','BLUEDART','TCI','MAHLOG','VRL','AEGISLOG','GATI','ALLCARGO','GATEWAY'],
        'NIFTY RAILWAYSPSU': ['IRCTC','RVNL','IRFC','BEML','TITAGARH','TEXRAIL','RITES','IRCON','RAILVIKAS'],
        'NIFTY FINSEREXBNK': ['BAJFINANCE','BAJAJFINSV','HDFCLIFE','SBILIFE','ICICIGI','ICICIPRULI','MUTHOOTFIN','CHOLAFIN','LICHSGFIN','MANAPPURAM','HDFCAMC','CAMS','ANGELONE','CDSL','PFC'],
        'NIFTY INFRALOG':    ['ADANIPORTS','CONCOR','LT','NTPC','POWERGRID','BHEL','HAL','BEL','KEC','THERMAX','SIEMENS','ABB'],
        'NIFTY INTERNET':    ['NAUKRI','IRCTC','INDIAMART','JUSTDIAL','ZOMATO','NYKAA','PAYTM'],
    }
    syms = IDX_FALLBACK.get(idx, [])
    if syms:
        rows = _get_prices_upstox(syms)
        if rows: return jsonify(rows)
        return jsonify([{'symbol': s, 'ltp': 0, 'chg': 0.0} for s in syms])

    return jsonify([])
# ── Custom Chartink scans (saved slug ki jagah seedha scan_clause chalta hai) ──────────────────────
CHARTINK_CUSTOM = {
    'custom-ema20-macd-fresh-cross-rsi59': {
        'label': '⚡ MACD Fresh Cross + EMA20 + RSI59',
        'color': '#00E6A8',
        # Matlab: aaj open >= kal ki close | close >= EMA20 | EMA10 >= EMA20 | MACD(26,12,9) ABHI signal ke upar cross hua
        # (kal tak neeche/barabar tha) | RSI14 >= 59 | Market cap >= 2000 cr | Quarterly sales >= pichli quarter
        'scan_clause': "( {cash} (  daily open >=  1 day ago close and  daily close >=  daily ema(  daily close , 20 ) and  daily ema(  daily close , 10 ) >=  daily ema(  daily close , 20 ) and  daily macd line( 26 , 12 , 9 ) >  daily macd signal( 26 , 12 , 9 ) and  1 day ago  macd line( 26 , 12 , 9 ) <=  1 day ago  macd signal( 26 , 12 , 9 ) and  daily rsi( 14 ) >=  59 and  market cap >=  2000 and  quarterly net sales >=  1 quarter ago net sales ) )",
    },
}
_chartink_clause_cache = {}

# Tumhari Chartink 'My Screeners' ke asli naam. Pattern wale scans me ^7106(...)^ Chartink ka custom function hai
# (pattern_json me values screen ke Y-coordinates hain: chhota number = upar). Login/cookie chahiye ho sakta hai.
_CHARTINK_NEW = {
    'ci-vcp-setup-2': {
        'label': '🔷 VCP SETUP 2',
        'color': '#60a5fa',
        'scan_clause': "( {cash} (  daily ^7106('source'=' daily close','max_bars'='80','min_bars'='22','pattern_json'='[90,245,308,315,262,174,157,251,251,151,149,215,214,188,149]','match_threshold'='0.15','resample_points'='15','output'='flag_match')^ =  1 and  daily close >  daily ema(  daily close , 200 ) and  daily ema(  daily close , 50 ) >  daily ema(  daily close , 200 ) ) )",
    },
    'ci-bull-flag-perfect': {
        'label': '🚩 BULL FLAG Perfect',
        'color': '#34d399',
        'scan_clause': "( {cash} (  daily ^7106('source'=' daily close','max_bars'='80','min_bars'='22','pattern_json'='[325,285,240,187,136,94,88,84,83,85,89,96,102,106,110]','match_threshold'='0.15','resample_points'='15','output'='flag_match')^ =  1 and  daily close >  daily sma(  daily close , 50 ) ) )",
    },
    'ci-retracement': {
        'label': '↩️ Retracement',
        'color': '#fbbf24',
        'scan_clause': "( {cash} (  daily ^7106('source'=' daily close','max_bars'='80','min_bars'='22','pattern_json'='[310,228,231,259,294,377,340,328,171,154,34,25,90,143,143]','match_threshold'='0.15','resample_points'='15','output'='flag_match')^ =  1 and  daily close >  daily sma(  daily close , 50 ) ) )",
    },
    'ci-bull-flag': {
        'label': '🚩 Bull Flag',
        'color': '#4ade80',
        'scan_clause': "( {cash} (  daily ^7106('source'=' daily close','max_bars'='80','min_bars'='22','pattern_json'='[302,215,127,112,134,147,141,136,152,169,169,161,149,130,110]','match_threshold'='0.15','resample_points'='15','output'='flag_match')^ =  1 and(  1 day ago max( 8 ,  daily high ) -  1 day ago min( 8 ,  daily low ) ) /  daily close <  0.08 and  daily close >  daily ema(  daily close , 20 ) and  daily close >  daily ema(  daily close , 50 ) ) )",
    },
    'ci-cup-and-handle': {
        'label': '☕ Cup And Handle',
        'color': '#fb923c',
        'scan_clause': "( {cash} (  daily ^7106('source'=' daily close','max_bars'='80','min_bars'='22','pattern_json'='[130,152,183,241,276,287,281,270,216,168,142,146,179,171,149]','match_threshold'='0.15','resample_points'='15','output'='flag_match')^ =  1 and  weekly close >  weekly sma(  daily close , 30 ) ) )",
    },
    'ci-range-breakout': {
        'label': '📦 Range Break Out',
        'color': '#a78bfa',
        'scan_clause': "( {cash} (  daily ^7106('source'=' daily close','max_bars'='80','min_bars'='22','pattern_json'='[155,199,243,227,180,163,207,251,213,174,185,221,234,201,168]','match_threshold'='0.15','resample_points'='15','output'='flag_match')^ =  1 and  daily close >  daily ema(  daily close , 50 ) and  weekly close >  weekly sma(  daily close , 30 ) and(  1 day ago max( 40 ,  daily high ) -  1 day ago min( 40 ,  daily low ) ) /  daily close <  0.15 ) )",
    },
    'ci-inverted-hns': {
        'label': '🔄 Inverted Head and Shoulder',
        'color': '#f472b6',
        'scan_clause': "( {cash} (  daily ^7106('source'=' daily close','max_bars'='80','min_bars'='22','pattern_json'='[162,195,227,213,174,171,237,302,239,176,177,210,222,192,162]','match_threshold'='0.15','resample_points'='15','output'='flag_match')^ =  1 and  daily max( 120 ,  daily high ) >  daily close *  1.2 and  daily close >  daily ema(  daily close , 20 ) and  daily rsi( 14 ) >  50 and  daily macd line( 26 , 12 , 9 ) >  daily macd signal( 26 , 12 , 9 ) ) )",
    },
    'ci-double-bottom': {
        'label': '〰️ Double Bottom',
        'color': '#22d3ee',
        'scan_clause': "( {cash} (  daily ^7106('source'=' daily close','max_bars'='80','min_bars'='22','pattern_json'='[130,175,221,267,265,217,168,120,165,210,254,259,225,190,155]','match_threshold'='0.15','resample_points'='15','output'='flag_match')^ =  1 and  weekly close >  weekly sma(  daily close , 30 ) and  daily rsi( 14 ) >  45 and  daily close >  daily supertrend( 10 , 3 ) ) )",
    },
    'ci-bollinger-wm': {
        'label': '🎯 Bollinger Bands (Weekly + Monthly)',
        'color': '#c084fc',
        'scan_clause': '( {cash} ( ( {cash} ( ( {cash} (  weekly low <=  weekly sma(  daily close , 20 ) and  weekly high >=  weekly sma(  daily close , 20 ) and  daily low <=  daily lower bollinger band( 20 , 2 ) and  daily high >=  daily lower bollinger band( 20 , 2 ) ) ) or( {cash} (  weekly low <=  weekly sma(  daily close , 20 ) and  weekly high >=  weekly sma(  daily close , 20 ) and  monthly low <=  monthly lower bollinger band( 20 , 2 ) and  monthly high >=  monthly lower bollinger band( 20 , 2 ) ) ) ) ) ) )',
    },
    'ci-ipo-base': {
        'label': '🆕 IPO Base - Stockexploder',
        'color': '#38bdf8',
        'scan_clause': '( {cash} ( ( {cash} ( ( {cash} not(  daily sma(  daily close , 400 ) >  0 ) ) and( {cash} (  daily close >  50 and  daily volume >  100000 ) ) ) ) ) )',
    },
}
CHARTINK_CUSTOM = {**_CHARTINK_NEW, **CHARTINK_CUSTOM}          # pattern scans list me pehle dikhen

def _chartink_run_clause(scan_clause, timeout=25):
    """Chartink ke /screener/process ko seedha scan_clause bhejo. Rows ko app ke format me do."""
    import re as _re
    import requests as _rq
    ses = _rq.Session()
    ses.headers.update({'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36',
                        'Accept-Language': 'en-US,en;q=0.9'})
    ck = os.environ.get('CHARTINK_COOKIE', '').strip()          # optional: browser se copy ki hui Cookie string (login chahiye wale scans ke liye)
    if ck:
        for part in ck.split(';'):
            if '=' in part:
                k_, v_ = part.split('=', 1)
                ses.cookies.set(k_.strip(), v_.strip(), domain='chartink.com')
    page = ses.get('https://chartink.com/screener/', timeout=timeout)
    m = _re.search(r'name="csrf-token"\s+content="([^"]+)"', page.text) or _re.search(r'content="([^"]+)"\s+name="csrf-token"', page.text)
    if not m:
        raise RuntimeError('Chartink CSRF token nahi mila (site block ya page badla)')
    hdr = {'x-csrf-token': m.group(1), 'x-requested-with': 'XMLHttpRequest', 'accept': 'application/json, text/javascript, */*; q=0.01',
           'origin': 'https://chartink.com', 'referer': 'https://chartink.com/screener/',
           'content-type': 'application/x-www-form-urlencoded; charset=UTF-8'}
    r = ses.post('https://chartink.com/screener/process', data={'scan_clause': scan_clause.strip()}, headers=hdr, timeout=timeout)
    if r.status_code != 200:
        raise RuntimeError(f'Chartink HTTP {r.status_code}: {r.text[:120]}')
    js = r.json()
    if js.get('scan_error'):
        raise RuntimeError('Chartink scan error: ' + str(js['scan_error'])[:200])
    rows = []
    for d in js.get('data', []):
        sym = (d.get('nsecode') or '').strip()
        if not sym: continue                                    # sirf BSE wale skip (analysis NSE symbol par chalta hai)
        close = d.get('close')
        rows.append({'symbol': sym, 'name': d.get('name', ''), 'company': d.get('name', ''),
                     'close': close, 'ltp': close, 'per_chg': d.get('per_chg'), 'volume': d.get('volume')})
    return rows

@app.route('/api/chartink-list')
def api_chartink_list():
    return jsonify([
        {'slug':'fresh-52-week-highs','label':'🏔️ 52W High','color':'#00E6A8'},
        {'slug':'52-week-high-breakout','label':'📈 52W High Breakout','color':'#4D8EFF'},
        {'slug':'copy-stock-near-5-of-52-week-high-36691','label':'📊 Near 52W High','color':'#9B6FE8'},
        {'slug':'claude-swing-trading-screener','label':'🔵 Swing Scanner','color':'#4D8EFF'},
        {'slug':'claude-positinal-screener','label':'🟡 Positional Scanner','color':'#FFD700'},
        {'slug':'claude-long-term','label':'🟢 Long Term Scanner','color':'#00E6A8'},
        {'slug':'44-ma-swing-stocks-3','label':'📐 44 MA Scanner','color':'#FF9500'},
        {'slug':'copy-rb-stockexploder-322','label':'🚀 Rocket Base','color':'#FF3D5C'},
        {'slug':'copy-vcp-stockexploder-223','label':'🌀 VCP Scanner','color':'#9B6FE8'},
        {'slug':'copy-breakouts-in-short-term-5280','label':'💥 Breakout Short Term','color':'#FF9500'},
        {'slug':'badiya-vala-scanner','label':'⭐ Badiya Scanner','color':'#FFD700'},
        {'slug':'swing-scanner-20102336','label':'🔍 Swing Scanner 2','color':'#4D8EFF'},
        # Sumeet's custom scanners
        {'slug':'44ma-200ma-rsi55-fundamentals-weekly','label':'📊 44MA 200MA RSI55','color':'#FF9500'},
        {'slug':'best-vcp-scanner-till-now','label':'🌀 Best VCP','color':'#9B6FE8'},
        {'slug':'copy-perfect-vcp-by-swing-niveshak-111','label':'✨ Perfect VCP','color':'#9B6FE8'},
        {'slug':'copy-stockexploder-baap-947','label':'💣 StockExploder Baap','color':'#FF3D5C'},
        {'slug':'copy-44-ma-scanner-4','label':'📐 44 MA Custom','color':'#FF9500'},
        {'slug':'copy-rsi-strong-507293','label':'💪 RSI Strong','color':'#00E6A8'},
    ] + [{'slug': k, 'label': v['label'], 'color': v['color']} for k, v in CHARTINK_CUSTOM.items()])

@app.route('/api/chartink/<slug>')
def api_chartink(slug):
    try:
        if slug in CHARTINK_CUSTOM:
            c = _chartink_clause_cache.get(slug)
            if c and time.time() - c[0] < 300:                 # 5 min cache
                return jsonify(c[1])
            rows = _chartink_run_clause(CHARTINK_CUSTOM[slug]['scan_clause'])
            if len(_chartink_clause_cache) >= 16: _chartink_clause_cache.clear()
            _chartink_clause_cache[slug] = (time.time(), rows)
            return jsonify(rows)
        return jsonify(fetch_chartink(f"https://chartink.com/screener/{slug}"))
    except Exception as e:
        print(f'[chartink] {slug}: {e}')
        return jsonify({'error': str(e)}), 500

@app.route('/api/etf/list')
def api_etf_list():
    try:
        etfs = fetch_nse_etf_list()
        etfs.sort(key=lambda x: x.get('chg', 0), reverse=True)
        for e in etfs:
            e['index_cat'] = _etf_index_category(e.get('symbol',''), e.get('name',''))
        return jsonify(etfs)
    except Exception as e: return jsonify({'error': str(e)}), 500

@app.route('/api/etf/screener')
def api_etf_screener():
    try: return jsonify(fetch_nse_etf_screener())
    except Exception as e: return jsonify({'error': str(e)}), 500

@app.route('/api/etf/rsi-screener')
def api_etf_rsi_screener():
    """ETFs where RSI just crossed above 50 — uses Chartink for speed.
    Chartink se RSI 50 crossover stocks fetch karo, phir ETF list se filter karo.
    Actual RSI values yfinance se calculate karo (sirf matched ETFs ke liye — fast)."""
    try:
        import yfinance as yf

        # Step 1: Chartink se RSI 50 crossover stocks fetch karo
        chartink_results = fetch_chartink("https://chartink.com/screener/etf-50-rsi-crossover")
        if not chartink_results:
            return jsonify({'error': 'Chartink se data nahi mila — cookies expire ho gayi hain'}), 503

        # Step 2: NSE ETF list fetch karo (symbols set)
        all_etfs = fetch_nse_etf_list()
        etf_map  = {e['symbol'].upper(): e for e in all_etfs}

        # Step 3: Chartink results mein se sirf ETF symbols rakhna
        matched = []
        for row in chartink_results:
            sym = (row.get('symbol') or row.get('nsecode') or '').upper().strip()
            if not sym: continue
            etf_data = etf_map.get(sym)
            if not etf_data: continue  # Not an ETF — skip
            matched.append({'sym': sym, 'etf': etf_data, 'row': row})

        print(f"[ETF RSI] Chartink: {len(chartink_results)} stocks → {len(matched)} ETFs matched")

        # Step 4: Actual RSI values fetch karo (sirf matched ETFs ke liye)
        results = []
        if matched:
            syms_ns = [f"{m['sym']}.NS" for m in matched]
            try:
                hist_data = yf.download(syms_ns, period='2mo', interval='1d',
                                        auto_adjust=True, progress=False, group_by='ticker')
            except: hist_data = None

            def _rsi(closes, p=14):
                if len(closes) < p+2: return None
                d = [closes[i]-closes[i-1] for i in range(1,len(closes))]
                g = [max(x,0) for x in d]; l = [abs(min(x,0)) for x in d]
                ag = sum(g[:p])/p; al = sum(l[:p])/p
                for i in range(p,len(d)):
                    ag=(ag*(p-1)+g[i])/p; al=(al*(p-1)+l[i])/p
                return round(100-(100/(1+ag/al)),1) if al>0 else 100.0

            for m in matched:
                sym = m['sym']; etf_data = m['etf']; row = m['row']
                rsi_now = rsi_prev = None
                try:
                    if hist_data is not None:
                        sym_ns = f"{sym}.NS"
                        if hasattr(hist_data.columns, 'levels'):
                            closes = hist_data[sym_ns]['Close'].dropna().values.astype(float)
                        elif len(matched) == 1:
                            closes = hist_data['Close'].dropna().values.astype(float)
                        else: closes = []
                        if len(closes) >= 16:
                            rsi_now  = _rsi(closes)
                            rsi_prev = _rsi(closes[:-1])
                except: pass

                ltp = etf_data.get('ltp') or row.get('ltp') or row.get('close') or 0
                chg = etf_data.get('chg') or row.get('per_chg') or 0
                vol = etf_data.get('vol') or row.get('volume') or 0

                # Signal with actual RSI values
                if rsi_now and rsi_prev:
                    signal = f'RSI {rsi_prev:.1f} → {rsi_now:.1f} (crossed 50 ✅)'
                else:
                    signal = 'RSI crossed above 50 ✅'

                results.append({
                    'symbol':    sym,
                    'name':      etf_data.get('name', sym),
                    'ltp':       ltp,
                    'chg':       chg,
                    'vol':       vol,
                    'index_cat': _etf_index_category(sym, etf_data.get('name', '')),
                    'rsi':       rsi_now or '>50',
                    'rsi_prev':  rsi_prev or '<50',
                    'signal':    signal,
                })

        results.sort(key=lambda x: float(x.get('chg') or 0), reverse=True)
        return jsonify(results)

    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/etf/scanner')
def api_etf_scanner():
    """ETF Scanner — Volume > 100K, Close > EMA50, RSI > 55, Breakout"""
    try:
        chartink_results = fetch_chartink("https://chartink.com/screener/etf-scanner-7993")
        if not chartink_results:
            return jsonify({'error': 'Chartink se data nahi mila — cookies expire ho gayi hain'}), 503
        all_etfs = fetch_nse_etf_list()
        etf_map  = {e['symbol'].upper(): e for e in all_etfs}
        results  = []
        for row in chartink_results:
            sym = (row.get('symbol') or row.get('nsecode') or '').upper().strip()
            if not sym: continue
            etf_data = etf_map.get(sym)
            if not etf_data: continue
            ltp = etf_data.get('ltp') or row.get('ltp') or row.get('close') or 0
            chg = etf_data.get('chg') or row.get('per_chg') or 0
            vol = etf_data.get('vol') or row.get('volume') or 0
            results.append({
                'symbol':    sym,
                'name':      etf_data.get('name', sym),
                'ltp':       ltp,
                'chg':       chg,
                'vol':       vol,
                'index_cat': _etf_index_category(sym, etf_data.get('name', '')),
                'signal':    'Vol>100K + Close>EMA50 + RSI>55 + Breakout ✅',
            })
        results.sort(key=lambda x: float(x.get('chg') or 0), reverse=True)
        print(f"[ETF Scanner] Chartink: {len(chartink_results)} → {len(results)} ETFs")
        return jsonify(results)
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500

def _etf_index_category(symbol, name):
    """Detect which index/category an ETF belongs to based on symbol/name"""
    s = (symbol + ' ' + name).upper()
    if any(x in s for x in ['NIFTY50','NIFTY 50','N50','NIFTYBEES','JUNIORBEES']): return 'NIFTY 50'
    if any(x in s for x in ['NEXT50','NIFTYNXT','JUNIOR','NXTSMALL']): return 'NIFTY NEXT 50'
    if any(x in s for x in ['BANKBEES','BANKNIFTY','BANK','BANKIETF','PSUBNKBEES']): return 'BANK'
    if any(x in s for x in ['ITBEES','NIFTYIT','TECH','IT ETF','ITETF']): return 'IT'
    if any(x in s for x in ['MIDCAP','MID150','MID100','MIDSMALL','MAFANG']): return 'MIDCAP'
    if any(x in s for x in ['SMALLCAP','SMALL250','SMLCAP']): return 'SMALLCAP'
    if any(x in s for x in ['PHARMA','HEALTH','MEDICO']): return 'PHARMA'
    if any(x in s for x in ['FMCG','CONSUMPTION','CONSUM']): return 'FMCG'
    if any(x in s for x in ['AUTO','AUTOBEES']): return 'AUTO'
    if any(x in s for x in ['INFRA','INFRASTRUCTURE']): return 'INFRA'
    if any(x in s for x in ['METAL','STEEL']): return 'METAL'
    if any(x in s for x in ['ENERGY','OIL','GAS','POWER']): return 'ENERGY'
    if any(x in s for x in ['REALTY','REAL ESTATE']): return 'REALTY'
    if any(x in s for x in ['GOLD','GOLDBEES','SGOLD','GOLDCASE']): return 'GOLD'
    if any(x in s for x in ['SILVER','SILVERBEES']): return 'SILVER'
    if any(x in s for x in ['LIQUID','OVERNIGHT','MONEY','CASH']): return 'LIQUID'
    if any(x in s for x in ['DEBT','BOND','GILT','GSEC','BHARAT']): return 'DEBT'
    if any(x in s for x in ['NASDAQ','US','WORLD','GLOBAL','HANG','CHINA']): return 'INTL'
    if any(x in s for x in ['PSU','CPSE','GOVT']): return 'PSU'
    if any(x in s for x in ['DIVIDEND','DIV']): return 'DIVIDEND'
    if any(x in s for x in ['MOMENTUM','ALPHA','QUALITY','VALUE','LOWVOL']): return 'FACTOR'
    return 'OTHER'

@app.route('/api/news/<sym>')
def api_news(sym):
    sym = sym.upper()
    news = []; docs = []

    # ── 1. NSE corporate-announcements API (returns PDF links) ────────────────
    try:
        NSE_SESSION.get("https://www.nseindia.com", timeout=8)
        NSE_SESSION.get(
            f"https://www.nseindia.com/companies-listing/corporate-filings-announcements?symbol={sym}",
            timeout=8)
        r = NSE_SESSION.get(
            f"https://www.nseindia.com/api/corporate-announcements?index=equities&symbol={sym}",
            timeout=12)
        if r.status_code == 200 and len(r.content) > 50:
            items = r.json() if isinstance(r.json(), list) else []
            for item in items[:5]:
                title = (item.get('attchmntText') or item.get('desc') or '').strip()
                date  = (item.get('an_dt') or '')[:10]
                link  = (item.get('attchmntFile') or '').strip()
                if not link:
                    link = f"https://www.nseindia.com/get-quotes/equity?symbol={sym}"
                if title:
                    news.append({'title': title[:120], 'date': date, 'link': link, 'source': 'NSE'})
    except: pass

    # ── 2. NSE annual reports ───────────────────────────────────────────────────
    try:
        r = NSE_SESSION.get(
            f"https://www.nseindia.com/api/annual-reports?index=equities&symbol={sym}",
            timeout=12)
        if r.status_code == 200:
            raw     = r.json()
            reports = raw.get('data', raw) if isinstance(raw, dict) else raw
            for rep in (reports or [])[:3]:
                fname = (rep.get('fileName') or '').strip()
                label = f"FY {rep.get('fromYr','')}-{rep.get('toYr','')}"
                if fname and fname.startswith('http'):
                    docs.append({'title': f"Annual Report {label}", 'link': fname})
    except: pass

    # ── 3. Fallback: Economic Times RSS + Google News RSS ─────────────────────
    if not news:
        try:
            import xml.etree.ElementTree as ET
            import requests as _rq

            # Economic Times stock-specific RSS (works reliably)
            et_url = f"https://economictimes.indiatimes.com/markets/stocks/news/{sym.lower()}/rssfeeds/17096.cms"
            rr = _rq.get(et_url, timeout=10, headers={'User-Agent': 'Mozilla/5.0'})
            if rr.status_code == 200 and rr.content:
                root = ET.fromstring(rr.content)
                for item in root.findall('.//item')[:5]:
                    title = (item.findtext('title') or '').strip()
                    link  = (item.findtext('link')  or '').strip()
                    pub   = (item.findtext('pubDate') or '')[:16]
                    if title and link:
                        news.append({'title': title[:120], 'date': pub, 'link': link, 'source': 'Economic Times'})
        except: pass

    if not news:
        try:
            import xml.etree.ElementTree as ET
            import requests as _rq
            # Google News RSS fallback
            query   = f"{sym} NSE India stock"
            rss_url = f"https://news.google.com/rss/search?q={_rq.utils.quote(query)}+when:7d&hl=en-IN&gl=IN&ceid=IN:en"
            rr = _rq.get(rss_url, timeout=10, headers={'User-Agent': 'Mozilla/5.0'})
            if rr.status_code == 200:
                root = ET.fromstring(rr.content)
                for item in root.findall('.//item')[:5]:
                    title = (item.findtext('title') or '').strip()
                    link  = (item.findtext('link')  or '').strip()
                    pub   = (item.findtext('pubDate') or '')[:16]
                    if title and link:
                        news.append({'title': title[:120], 'date': pub, 'link': link, 'source': 'Google News'})
        except: pass

    return jsonify({'news': news, 'docs': docs})

# ── IPO cache: scraping slow hai (ipowatch + NSE + har IPO ka detail page), isliye cache karo ──
_IPO_CACHE_FILE = os.path.join(BASE, 'ipo_cache.json')
_IPO_TTL = 15 * 60          # itne second tak data fresh maana jayega
_ipo_cache = {'data': None, 'ts': 0.0}
_ipo_lock = threading.Lock()
_ipo_refreshing = False
_ipo_diag = []
_ipo_state = {'last_error': None, 'last_try': 0.0, 'last_count': None}

def _ipo_load_disk():
    try:
        if os.path.exists(_IPO_CACHE_FILE):
            with open(_IPO_CACHE_FILE, 'r', encoding='utf-8') as f:
                d = json.load(f)
            if d.get('data'): _ipo_cache.update(data=d['data'], ts=float(d.get('ts', 0)))
    except Exception as ex:
        print(f'[IPO cache load] {ex}')

def _ipo_refresh():
    """Fresh data fetch karke cache me daalo. Fail/empty ho to purana cache rakho, aur wajah yaad rakho."""
    global _ipo_refreshing
    with _ipo_lock:
        if _ipo_refreshing: return False
        _ipo_refreshing = True
    try:
        _ipo_state['last_try'] = time.time()
        data = _fetch_ipo_data_internal()
        _ipo_state['last_count'] = len(data) if data else 0
        if data:
            _ipo_cache.update(data=data, ts=time.time())
            _ipo_state['last_error'] = None
            try:
                with open(_IPO_CACHE_FILE, 'w', encoding='utf-8') as f:
                    json.dump({'data': data, 'ts': _ipo_cache['ts']}, f, ensure_ascii=False)
            except Exception as ex:
                print(f'[IPO cache save] {ex}')
            return True
        _ipo_state['last_error'] = 'Sources se koi IPO nahi mila (site block hui ya layout badla)'
    except Exception as ex:
        _ipo_state['last_error'] = repr(ex)[:200]
        print(f'[IPO refresh] {ex}')
    finally:
        _ipo_refreshing = False
    return False

@app.route('/api/ipo')
def api_ipo():
    """Kabhi bhi lamba block nahi karta (gunicorn timeout se bachne ke liye): cache turant, warna {'loading':True} ya error+wajah."""
    try:
        force = request.args.get('refresh') == '1'
        age = time.time() - _ipo_cache['ts']
        stale = (not _ipo_cache['data']) or age > _IPO_TTL or force
        started = False
        retry_ok = (time.time() - _ipo_state['last_try'] > 60) or force
        if stale and not _ipo_refreshing and retry_ok:
            threading.Thread(target=_ipo_refresh, daemon=True).start(); started = True
        if _ipo_cache['data']:
            return jsonify(_ipo_cache['data'])              # purana ho to bhi turant; background me update
        if started or _ipo_refreshing or _ipo_state['last_try'] == 0:
            return jsonify({'loading': True}), 202
        return jsonify({'error': _ipo_state['last_error'] or 'IPO data fetch nahi ho paya', 'diag': list(_ipo_diag)[-8:]}), 500
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/debug-ipo')
def api_debug_ipo():
    """Debug: IPO scraping ko seedha chalao aur dikhao kaunsa source kya de raha hai (30-60 sec lag sakte hain)."""
    try:
        data = _fetch_ipo_data_internal()
        return jsonify({'count': len(data or []), 'upstox_token_set': bool(_upstox_token), 'sources': sorted({(x.get('source') or 'ipowatch') for x in (data or [])}),
                        'diag': list(_ipo_diag), 'state': _ipo_state,
                        'cache_has_data': bool(_ipo_cache['data']), 'sample': (data or [])[:2]})
    except Exception as e:
        import traceback; return jsonify({'error': repr(e), 'diag': list(_ipo_diag), 'trace': traceback.format_exc()[-600:]}), 500

@app.route('/api/watchlist',methods=['GET'])
def api_watchlist_get():
    return jsonify(_user_data().get('watchlist',{}))

@app.route('/api/watchlist/<sym>',methods=['POST','DELETE'])
def api_watchlist_sym(sym):
    sym=sym.upper().strip()
    ud=_user_data()
    if request.method=='DELETE':
        ud.setdefault('watchlist',{}).pop(sym,None)
        _save_user_data(ud); return jsonify({'ok':True})
    body=request.get_json(silent=True) or {}
    ud.setdefault('watchlist',{})[sym]={
        'sym':sym,'name':body.get('name',sym),
        'price':body.get('price'),'sector':body.get('sector',''),
        'added':datetime.date.today().isoformat(),
    }
    _save_user_data(ud); return jsonify({'ok':True})

@app.route('/api/notes/<sym>',methods=['GET','POST'])
def api_notes(sym):
    sym=sym.upper().strip(); ud=_user_data()
    if request.method=='GET':
        return jsonify(ud.get('notes',{}).get(sym,{'note':'','trades':[]}))
    body=request.get_json(silent=True) or {}
    ud.setdefault('notes',{})[sym]=body
    _save_user_data(ud); return jsonify({'ok':True})

# ── Trade Log routes ──────────────────────────────────────────────────────────
@app.route('/api/trades')
def api_trades_all():
    all_trades=_user_data().get('trades',{})
    flat=[]
    for sym,trades in all_trades.items():
        for t in trades: flat.append({**t,'sym':sym})
    flat.sort(key=lambda x:x.get('logged',''),reverse=True)
    return jsonify(flat)

@app.route('/api/trades/<sym>',methods=['GET'])
def api_trades_get(sym):
    return jsonify(_user_data().get('trades',{}).get(sym.upper(),[]))

@app.route('/api/trades/<sym>',methods=['POST'])
def api_trades_add(sym):
    sym=sym.upper(); ud=_user_data()
    data=request.get_json(silent=True) or {}
    trades=ud.setdefault('trades',{}).setdefault(sym,[])
    data['logged']=datetime.datetime.now().isoformat()
    trades.insert(0,data); _save_user_data(ud)
    return jsonify({'ok':True,'count':len(trades)})

@app.route('/api/trades/<sym>/<int:idx>',methods=['DELETE'])
def api_trades_del(sym,idx):
    sym=sym.upper(); ud=_user_data()
    trades=ud.get('trades',{}).get(sym,[])
    if 0<=idx<len(trades):
        trades.pop(idx)
        if not trades: ud.get('trades',{}).pop(sym,None)
        _save_user_data(ud); return jsonify({'ok':True})
    return jsonify({'error':'not found'}),404

# ── Telegram alerts (server-side: browser band ho tab bhi alert aata hai) ─────────────────────────────
# Setup: Telegram me @BotFather se bot banao -> token ko Render env me TELEGRAM_BOT_TOKEN naam se daalo.
# Phir app me "📨 Telegram" panel se Connect karo. (Optional: single-user ke liye env TELEGRAM_CHAT_ID)
_TG_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()
ALERT_WORKER_ON = os.environ.get('ALERT_WORKER', '1') != '0'
_tg_bot_username = {'v': None}

def _tg_api(method, payload=None, timeout=12):
    import requests as _rq
    r = _rq.post(f'https://api.telegram.org/bot{_TG_TOKEN}/{method}', json=payload or {}, timeout=timeout)
    return r.json()

def _tg_send(chat_id, text):
    if not _TG_TOKEN or not chat_id: return False
    try:
        js = _tg_api('sendMessage', {'chat_id': chat_id, 'text': text, 'parse_mode': 'HTML', 'disable_web_page_preview': True})
        if not js.get('ok'): print(f"[telegram] sendMessage fail: {str(js)[:160]}")
        return bool(js.get('ok'))
    except Exception as ex:
        print(f'[telegram] {ex}'); return False

def _alert_text(a, ltp):
    import html as _h
    ico = {'target': '🎯', 'stoploss': '🛑'}.get(a.get('type'), '🔔')
    sign = '≥' if a.get('cond', 'above') == 'above' else '≤'
    ist = datetime.datetime.utcnow() + datetime.timedelta(hours=5, minutes=30)
    note = f"\n📝 {_h.escape(str(a.get('note')))}" if a.get('note') else ''
    return (f"{ico} <b>{_h.escape(a['sym'])}</b> alert hit!\n"
            f"LTP: <b>₹{ltp:,.2f}</b>  ({sign} ₹{float(a['price']):,.2f})\n"
            f"Type: {a.get('type', 'price')}{note}\n⏰ {ist.strftime('%d %b, %H:%M')} IST")

def _tg_notify_user(ud, a, ltp):
    """Is user ko Telegram bhejo (agar connected ho aur pehle nahi bheja). True = bheja gaya."""
    if a.get('tg_sent'): return False
    chat = ud.get('telegram_chat_id') or os.environ.get('TELEGRAM_CHAT_ID', '').strip()
    if _tg_send(chat, _alert_text(a, float(ltp))):
        a['tg_sent'] = True; return True
    return False

def _market_open_ist():
    ist = datetime.datetime.utcnow() + datetime.timedelta(hours=5, minutes=30)
    return ist.weekday() < 5 and (9, 10) <= (ist.hour, ist.minute) <= (15, 35)

def _alert_prices(syms):
    """{SYMBOL: ltp}. Pehle Upstox, na mile to yfinance (delay ke saath)."""
    out = {}
    try:
        for it in _get_prices_upstox(list(syms)):
            if it.get('ltp'): out[it['symbol']] = float(it['ltp'])
    except Exception as ex:
        print(f'[alerts] upstox price: {ex}')
    missing = [x for x in syms if x not in out][:15]
    if missing:
        try:
            import yfinance as yf
            idxm = {'NIFTY': '^NSEI', 'BANKNIFTY': '^NSEBANK', 'FINNIFTY': 'NIFTY_FIN_SERVICE.NS', 'SENSEX': '^BSESN'}
            for sym in missing:
                try:
                    p = yf.Ticker(idxm.get(sym, f'{sym}.NS')).fast_info['last_price']
                    if p and float(p) > 0: out[sym] = float(p)
                except Exception: pass
        except Exception as ex:
            print(f'[alerts] yf price: {ex}')
    return out

def _check_alerts_once():
    """Sab users ke active alerts check karo. Hit hone par mark + Telegram. Kitne fire hue wo return karta hai."""
    files = _accounts.alert_owners() if _accounts else DATA_DIR.glob('userdata_*.json')
    load = _accounts.load if _accounts else _load_local_portfolio
    save = _accounts.save if _accounts else _save_local_portfolio
    pending, syms = {}, set()
    for p in files:
        try:
            ud = load(p)
        except (OSError, ValueError):
            continue
        act = [a for a in ud.get('trade_alerts', []) if not a.get('triggered') and a.get('sym')]
        if act:
            pending[p] = [a['id'] for a in act]; syms.update(a['sym'] for a in act)
    if not syms: return 0
    prices = _alert_prices(sorted(syms))
    fired = 0
    for p in pending:
        try:
            ud = load(p)
        except (OSError, ValueError):
            continue
        hits = []
        for a in ud.get('trade_alerts', []):
            if a.get('triggered') or a.get('id') not in pending[p]: continue
            ltp = prices.get(a['sym'])
            if not ltp: continue
            hit = (ltp >= float(a['price'])) if a.get('cond', 'above') == 'above' else (ltp <= float(a['price']))
            if hit:
                a['triggered'] = True; a['triggered_at'] = ltp; a['triggered_time'] = datetime.datetime.now().isoformat()
                hits.append((a, ltp))
        if hits:
            try:
                save(p, ud)
            except (OSError, Conflict):
                continue
            for alert, price in hits:
                _tg_notify_user(ud, alert, price)
            fired += len(hits)
    return fired

def _alert_worker():
    time.sleep(40)
    while True:
        try:
            if _market_open_ist(): _check_alerts_once()
        except Exception as ex:
            print(f'[alerts] worker: {ex}')
        time.sleep(30)

@app.route('/api/telegram/status')
def api_tg_status():
    ud = _user_data()
    return jsonify({'bot_configured': bool(_TG_TOKEN), 'connected': bool(ud.get('telegram_chat_id') or os.environ.get('TELEGRAM_CHAT_ID')),
                    'worker': ALERT_WORKER_ON, 'market_open': _market_open_ist()})

@app.route('/api/telegram/link', methods=['POST'])
def api_tg_link():
    """Ek baar ka code + bot ka t.me link. User link kholkar Start dabata hai."""
    if not _TG_TOKEN: return jsonify({'error': 'TELEGRAM_BOT_TOKEN set nahi hai (server env)'}), 400
    try:
        if not _tg_bot_username['v']:
            me = _tg_api('getMe')
            if not me.get('ok'): return jsonify({'error': 'Bot token galat hai'}), 400
            _tg_bot_username['v'] = me['result']['username']
        code = secrets.token_hex(4)
        ud = _user_data(); ud['tg_code'] = code; _save_user_data(ud)
        return jsonify({'ok': True, 'code': code, 'url': f"https://t.me/{_tg_bot_username['v']}?start={code}"})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/telegram/connect', methods=['POST'])
def api_tg_connect():
    """Bot ko bheje gaye '/start <code>' se chat id dhundo aur save karo."""
    if not _TG_TOKEN: return jsonify({'error': 'TELEGRAM_BOT_TOKEN set nahi hai (server env)'}), 400
    ud = _user_data(); code = ud.get('tg_code')
    body = request.get_json(silent=True) or {}
    chat_id = str(body.get('chat_id') or '').strip()                # manual chat id bhi chalega
    try:
        if not chat_id:
            if not code: return jsonify({'error': 'Pehle "Link banao" dabao'}), 400
            js = _tg_api('getUpdates', {'limit': 100})
            for u in reversed(js.get('result', [])):
                m = u.get('message') or {}
                if (m.get('text') or '').strip() == f'/start {code}':
                    chat_id = str(m['chat']['id']); break
        if not chat_id:
            return jsonify({'error': 'Abhi tak bot ko Start nahi mila. Link kholkar Telegram me Start dabao, phir dobara Connect dabao.'}), 404
        ud['telegram_chat_id'] = chat_id; ud.pop('tg_code', None); _save_user_data(ud)
        ok = _tg_send(chat_id, '✅ <b>StockPro alerts connected!</b>\nAb tumhare price alerts yahan aayenge.')
        return jsonify({'ok': ok, 'connected': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/telegram/test', methods=['POST'])
def api_tg_test():
    ud = _user_data()
    chat = ud.get('telegram_chat_id') or os.environ.get('TELEGRAM_CHAT_ID', '').strip()
    if not chat: return jsonify({'error': 'Telegram connect nahi hai'}), 400
    ok = _tg_send(chat, '🔔 <b>Test alert</b>\nStockPro se Telegram notification sahi chal raha hai ✅')
    return jsonify({'ok': ok})

@app.route('/api/telegram/disconnect', methods=['POST'])
def api_tg_disconnect():
    ud = _user_data(); ud.pop('telegram_chat_id', None); _save_user_data(ud)
    return jsonify({'ok': True})

# ── Trade Alerts (server-side persistent) ────────────────────────────────────
@app.route('/api/trade_alerts', methods=['GET'])
def api_trade_alerts_get():
    """Get all trade alerts for current user"""
    return jsonify(_user_data().get('trade_alerts', []))

@app.route('/api/trade_alerts', methods=['POST'])
def api_trade_alerts_add():
    """Add a new trade alert"""
    ud = _user_data()
    data = request.get_json(silent=True) or {}
    sym = (data.get('sym') or '').upper().strip()
    price = data.get('price')
    cond = data.get('cond', 'above')  # above / below
    note = data.get('note', '')
    alert_type = data.get('type', 'price')  # price / target / stoploss
    if not sym or price is None:
        return jsonify({'error': 'sym aur price required'}), 400
    try: price = float(price)
    except: return jsonify({'error': 'Invalid price'}), 400
    alert = {
        'id': secrets.token_hex(6),
        'sym': sym,
        'price': price,
        'cond': cond,
        'type': alert_type,
        'note': note,
        'is_fno': sym in FNO_STOCKS,
        'triggered': False,
        'triggered_at': None,
        'created': datetime.datetime.now().isoformat(),
    }
    alerts = ud.setdefault('trade_alerts', [])
    alerts.insert(0, alert)
    _save_user_data(ud)
    return jsonify({'ok': True, 'alert': alert})

@app.route('/api/trade_alerts/<alert_id>', methods=['DELETE'])
def api_trade_alerts_del(alert_id):
    """Delete a trade alert by id"""
    ud = _user_data()
    alerts = ud.get('trade_alerts', [])
    new_alerts = [a for a in alerts if a.get('id') != alert_id]
    if len(new_alerts) == len(alerts):
        return jsonify({'error': 'Alert not found'}), 404
    ud['trade_alerts'] = new_alerts
    _save_user_data(ud)
    return jsonify({'ok': True})

@app.route('/api/trade_alerts/<alert_id>/reset', methods=['POST'])
def api_trade_alerts_reset(alert_id):
    """Reset a triggered alert back to active"""
    ud = _user_data()
    for a in ud.get('trade_alerts', []):
        if a.get('id') == alert_id:
            a['triggered'] = False
            a['triggered_at'] = None
            _save_user_data(ud)
            return jsonify({'ok': True})
    return jsonify({'error': 'Alert not found'}), 404

@app.route('/api/trade_alerts/<alert_id>/trigger', methods=['POST'])
def api_trade_alerts_trigger(alert_id):
    """Mark alert as triggered (called from frontend when price hit)"""
    ud = _user_data()
    body = request.get_json(silent=True) or {}
    ltp = body.get('ltp')
    for a in ud.get('trade_alerts', []):
        if a.get('id') == alert_id and not a.get('triggered'):
            a['triggered'] = True
            a['triggered_at'] = ltp
            a['triggered_time'] = datetime.datetime.now().isoformat()
            try:
                if ltp is not None: _tg_notify_user(ud, a, ltp)
            except Exception as ex: print(f'[alerts] tg notify: {ex}')
            _save_user_data(ud)
            return jsonify({'ok': True})
    return jsonify({'ok': False, 'reason': 'not found or already triggered'})# ── User data sync API ────────────────────────────────────────────────────────
@app.route('/api/userdata', methods=['GET'])
@_login_required
def api_userdata_get():
    """Get all user data for sync"""
    if request.headers.get('X-User-ID', _account_id()) != _account_id():
        return jsonify(error='Account changed. Reload this tab.'), 409
    response = jsonify(_user_data())
    response.headers['Cache-Control'] = 'no-store'
    return response

_PORTFOLIO_COLLECTIONS = ('trades', 'watchlist', 'notes')

def _browser_portfolio(record):
    return {key: record.get(key, {}) for key in _PORTFOLIO_COLLECTIONS}

@app.route('/api/userdata', methods=['POST'])
@_login_required
def api_userdata_set():
    """Apply only intended symbol edits; reject changes based on stale values."""
    if request.headers.get('X-User-ID', _account_id()) != _account_id():
        return jsonify(error='Account changed. Reload this tab.', code='account_changed'), 409
    body = request.get_json(silent=True)
    # Old browser versions sent complete collections. Fail closed after upgrade.
    if not isinstance(body, dict) or set(body) != {'changes'}:
        return jsonify(error='Update required. Download your local backup, then reload this tab.',
                       code='upgrade_required'), 409
    changes = body['changes']
    if not isinstance(changes, list) or not changes:
        return jsonify(error='Invalid portfolio changes'), 400
    seen = set()
    for change in changes:
        if not isinstance(change, dict) or set(change) != {'collection', 'symbol', 'before', 'after'}:
            return jsonify(error='Invalid portfolio change'), 400
        key, sym = change['collection'], change['symbol']
        if not isinstance(key, str) or key not in _PORTFOLIO_COLLECTIONS or not isinstance(sym, str):
            return jsonify(error='Invalid portfolio change'), 400
        if not re.fullmatch(r'[a-zA-Z0-9&.+_-]{1,64}', sym) or sym in ('__proto__', 'prototype', 'constructor'):
            return jsonify(error='Invalid symbol'), 400
        if (key, sym) in seen:
            return jsonify(error='Duplicate portfolio change'), 400
        seen.add((key, sym))
        if change['after'] is not None:
            sample = {k: {} for k in _PORTFOLIO_COLLECTIONS}
            sample[key][sym] = change['after']
            if not valid_portfolio(sample):
                return jsonify(error='Invalid portfolio value'), 400

    # Postgres (and the local fallback) atomically compare the storage revision.
    # Retrying an overlapping write is safe only with the ORIGINAL preconditions.
    for attempt in range(2):
        record = _user_data()
        conflicts = []
        for change in changes:
            key, sym = change['collection'], change['symbol']
            current = record.get(key, {}).get(sym)
            if current != change['before'] and current != change['after']:
                conflicts.append({'collection': key, 'symbol': sym})
        if conflicts:
            return jsonify(error='This edit conflicts with changes on another device.',
                           code='stale_edit', conflicts=conflicts), 409
        changed = False
        for change in changes:
            key, sym, after = change['collection'], change['symbol'], change['after']
            collection = record.setdefault(key, {})
            if collection.get(sym) != after:
                changed = True
                if after is None:
                    collection.pop(sym, None)
                else:
                    collection[sym] = after
        try:
            if changed:
                _save_user_data(record)
            return jsonify(ok=True, portfolio=_browser_portfolio(record))
        except Conflict:
            if attempt == 1:
                return jsonify(error='Portfolio changed during sync. Retry your local edit.',
                               code='retry_conflict'), 409

@app.route('/api/portfolio/restore', methods=['POST'])
@_login_required
def restore_portfolio():
    if request.headers.get('X-User-ID', _account_id()) != _account_id():
        return jsonify(error='Account changed. Reload this tab.'), 409
    data = request.get_json(silent=True)
    if not valid_portfolio(data):
        return jsonify(error='Backup format check karo.'), 400
    record = _user_data()
    if any(record.get(k) for k in data):
        return jsonify(error='Account mein data hai. Restore sirf empty portfolio mein hoga.'), 409
    record.update(data)
    _save_user_data(record)
    saved = _user_data()
    if not all(saved.get(k) == v for k, v in data.items()):
        return jsonify(error='Restore verify nahi hua.'), 500
    return jsonify(ok=True, trades=sum(len(t) for t in saved['trades'].values()),
                   watchlist=len(saved['watchlist']), notes=len(saved['notes']))

# ── Sparkline for watchlist ───────────────────────────────────────────────────
@app.route('/api/sparkline/<sym>')
def api_sparkline(sym):
    try:
        import yfinance as yf
        hist=yf.download(f"{sym.upper()}.NS",period="30d",interval="1d",auto_adjust=True,progress=False)
        if hist is None or hist.empty: return jsonify([])
        if hasattr(hist.columns,'levels'): hist.columns=hist.columns.get_level_values(0)
        closes=hist['Close'].dropna().values.astype(float).tolist()
        return jsonify([round(c,2) for c in closes])
    except: return jsonify([])

# ══════════════════════════════════════════════════════════════════════════════
# SCREENER.IN SAVED SCREENS — Swing / Positional / Long Term + Explore
# ══════════════════════════════════════════════════════════════════════════════

@app.route('/api/screener/status')
def api_screener_status():
    """Screener progress + cookie status"""
    prog = _get_screener_progress()
    prog['cookies_ok'] = _screener_cookies_valid()
    return jsonify(prog)

@app.route('/api/screener/set_cookies', methods=['POST'])
def api_screener_set_cookies():
    """Update screener.in cookies from frontend"""
    import screener_scraper as _ss
    data = request.get_json(silent=True) or {}
    csrftoken = (data.get('csrftoken') or '').strip()
    sessionid = (data.get('sessionid') or '').strip()
    if not csrftoken or not sessionid:
        return jsonify({'error': 'csrftoken aur sessionid dono chahiye'}), 400
    # Update in-memory
    _ss.COOKIES['csrftoken'] = csrftoken
    _ss.COOKIES['sessionid'] = sessionid
    _ss.SESSION.cookies.update({'csrftoken': csrftoken, 'sessionid': sessionid})
    # Save to file
    try:
        cookie_file = os.path.join(BASE, 'screener_cookies.json')
        with open(cookie_file, 'w') as f:
            json.dump({'csrftoken': csrftoken, 'sessionid': sessionid}, f)
    except: pass
    # Test
    ok = _screener_cookies_valid()
    return jsonify({'ok': ok, 'message': 'Cookies saved!' if ok else 'Cookies saved but test failed — check values'})


@app.route('/api/screener/results')
def api_screener_results():
    """Return cached screener results (swing/positional/longterm)"""
    results = _load_screener_results()
    if not results:
        return jsonify({'swing': [], 'positional': [], 'longterm': [],
                        'timestamp': None, 'total_scanned': 0})
    return jsonify(results)

@app.route('/api/screener/start', methods=['POST'])
def api_screener_start():
    """Start a fresh screener.in scan in background"""
    prog = _get_screener_progress()
    if prog.get('running'):
        return jsonify({'ok': False, 'message': 'Scan already running'})

    def _run():
        _run_screener_in()

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return jsonify({'ok': True, 'message': 'Scan started'})

@app.route('/api/screener/explore')
def api_screener_explore_list():
    """List all available explore screens"""
    screens = []
    for key, (label, url) in EXPLORE_SCREENS.items():
        screens.append({'key': key, 'label': label, 'url': url})
    return jsonify(screens)

@app.route('/api/screener/explore/<key>')
def api_screener_explore_fetch(key):
    """Fetch a specific explore screen (cached 6h)"""
    import datetime as _dt
    if key not in EXPLORE_SCREENS:
        return jsonify({'error': f'Unknown screen: {key}'}), 404

    # Check cache
    cached = _explore_cache.get(key)
    if cached:
        age = (_dt.datetime.now() - cached['ts']).total_seconds()
        if age < 6 * 3600:
            return jsonify({'key': key, 'label': EXPLORE_SCREENS[key][0],
                            'stocks': cached['data'], 'cached': True})

    stocks = fetch_explore_screen(key)
    if stocks is None:
        return jsonify({'error': 'Screener.in cookies expired — screener_scraper.py mein update karo'}), 503

    if len(_explore_cache) >= 16: _explore_cache.clear()
    _explore_cache[key] = {'data': stocks, 'ts': _dt.datetime.now()}
    return jsonify({'key': key, 'label': EXPLORE_SCREENS[key][0],
                    'stocks': stocks, 'cached': False})

# ══════════════════════════════════════════════════════════════════════════════
# INTRADAY & OPTIONS — NSE Option Chain + Signals
# ══════════════════════════════════════════════════════════════════════════════

@app.route('/api/intraday/candles')
def api_intraday_candles():
    """yfinance se intraday candles — 1m/5m/15m/1h"""
    sym = request.args.get('sym', 'NIFTY').upper().strip()
    tf  = request.args.get('tf', '5m')   # 3m/5m/15m/1h

    tf_map = {'3m':'2m','5m':'5m','15m':'15m','1h':'60m'}
    period_map = {'3m':'1d','5m':'1d','15m':'5d','1h':'5d'}
    yf_tf  = tf_map.get(tf, '5m')
    period = period_map.get(tf, '1d')

    # Index symbols
    idx_map = {
        'NIFTY':'^NSEI','BANKNIFTY':'^NSEBANK',
        'FINNIFTY':'NIFTY_FIN_SERVICE.NS','SENSEX':'^BSESN',
    }
    yf_sym = idx_map.get(sym, f'{sym}.NS')

    try:
        import yfinance as yf
        hist = yf.download(yf_sym, period=period, interval=yf_tf,
                           auto_adjust=True, progress=False)
        if hist is None or hist.empty:
            return jsonify({'error': f'{sym} ka data nahi mila'}), 404

        if hasattr(hist.columns, 'levels'):
            hist.columns = hist.columns.get_level_values(0)
        try:
            hist.index = hist.index.tz_localize(None) if hist.index.tzinfo else hist.index
        except: pass

        hist = hist.dropna(subset=['Close'])
        candles = []
        for ts, row in hist.iterrows():
            candles.append({
                't': ts.strftime('%H:%M'),
                'o': round(float(row['Open']),  2),
                'h': round(float(row['High']),  2),
                'l': round(float(row['Low']),   2),
                'c': round(float(row['Close']), 2),
                'v': int(row.get('Volume', 0) or 0),
            })
        return jsonify({'sym': sym, 'tf': tf, 'candles': candles[-100:]})
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500


_pdl_cache = {}
def _prev_day_levels(sym):
    """Pichle trading din ka High/Low/Close (PDH/PDL/PDC) — intraday ke sabse kaam ke levels."""
    now = time.time(); c = _pdl_cache.get(sym)
    if c and now - c[0] < 600: return c[1]
    out = (None, None, None)
    try:
        import yfinance as yf
        idxm = {'NIFTY': '^NSEI', 'BANKNIFTY': '^NSEBANK', 'FINNIFTY': 'NIFTY_FIN_SERVICE.NS', 'SENSEX': '^BSESN'}
        h = yf.download(idxm.get(sym, f'{sym}.NS'), period='10d', interval='1d', auto_adjust=True, progress=False)
        if h is not None and not h.empty:
            if hasattr(h.columns, 'levels'): h.columns = h.columns.get_level_values(0)
            h = h.dropna(subset=['Close'])
            today_ist = (datetime.datetime.utcnow() + datetime.timedelta(hours=5, minutes=30)).date()
            h2 = h[h.index.date < today_ist]
            if len(h2):
                r = h2.iloc[-1]
                out = (round(float(r['High']), 2), round(float(r['Low']), 2), round(float(r['Close']), 2))
    except Exception as ex:
        print(f'[prev_day_levels] {sym}: {ex}')
    _pdl_cache[sym] = (now, out)
    return out


# ── Sector Momentum ───────────────────────────────────────────────────────────
SECTOR_YF = {   # naam: ([yfinance ticker candidates], app ka NSE index naam jo /api/index-stocks me chalta hai)
    'Bank': (['^NSEBANK'], 'NIFTY BANK'),
    'Pvt Bank': (['NIFTY_PVT_BANK.NS', 'NIFTYPVTBANK.NS'], 'NIFTY PVT BANK'),
    'PSU Bank': (['^CNXPSUBANK'], 'NIFTY PSU BANK'),
    'Fin Services': (['NIFTY_FIN_SERVICE.NS', '^CNXFIN'], 'NIFTY FIN SERVICE'),
    'Capital Markets': (['NIFTY_CAPITAL_MKT.NS', 'NIFTY_CAPITAL_MARKETS.NS'], 'NIFTY CAPITAL MARKETS'),
    'IT': (['^CNXIT'], 'NIFTY IT'),
    'Auto': (['^CNXAUTO'], 'NIFTY AUTO'),
    'FMCG': (['^CNXFMCG'], 'NIFTY FMCG'),
    'Pharma': (['^CNXPHARMA'], 'NIFTY PHARMA'),
    'Healthcare': (['NIFTY_HEALTHCARE.NS', 'NIFTY_HEALTHCARE_INDEX.NS'], 'NIFTY HEALTHCARE'),
    'Metal': (['^CNXMETAL'], 'NIFTY METAL'),
    'Realty': (['^CNXREALTY'], 'NIFTY REALTY'),
    'Energy': (['^CNXENERGY'], 'NIFTY ENERGY'),
    'Oil & Gas': (['NIFTY_OIL_AND_GAS.NS', 'NIFTY_OIL_GAS.NS'], 'NIFTY OIL AND GAS'),
    'Infra': (['^CNXINFRA'], 'NIFTY INFRASTRUCTURE'),
    'Media': (['^CNXMEDIA'], 'NIFTY MEDIA'),
    'Consumer Durables': (['NIFTY_CONSR_DURBL.NS', 'NIFTY_CONSUMER_DURABLES.NS'], 'NIFTY CONSR DURBL'),
    'Consumption': (['^CNXCONSUM'], 'NIFTY INDIA CONSUMPTION'),
    'Chemicals': (['NIFTY_CHEMICALS.NS'], 'NIFTY CHEMICALS'),
    'PSE (PSU)': (['^CNXPSE'], 'NIFTY PSE'),
    'Commodities': (['^CNXCMDT'], 'NIFTY COMMODITIES'),
    'Defence': (['NIFTY_INDIA_DEFENCE.NS'], 'NIFTY INDIA DEFENCE'),
    'Midcap 100': (['^CNXMIDCAP', 'NIFTY_MIDCAP_100.NS'], 'NIFTY MIDCAP 100'),
    'Smallcap 100': (['^CNXSC', 'NIFTYSMLCAP100.NS', 'NIFTY_SMLCAP_100.NS'], 'NIFTY SMLCAP 100'),
}
_sector_cache = {'ts': 0.0, 'data': None}


def _sector_series(ticker):
    import yfinance as yf
    h = yf.download(ticker, period='1y', interval='1d', auto_adjust=True, progress=False)
    if h is None or h.empty: return None
    if hasattr(h.columns, 'levels'): h.columns = h.columns.get_level_values(0)
    return h['Close'].dropna()


def _nse_index_changes():
    """NSE allIndices se {INDEX_SYMBOL: {r1d, r1m(30d), r1y}} — yfinance fail ho to limited fallback."""
    out = {}
    try:
        NSE_SESSION.get("https://www.nseindia.com", timeout=8)
        r = NSE_SESSION.get("https://www.nseindia.com/api/allIndices", timeout=12)
        if r.status_code == 200:
            def f(it, k):
                try: return float(it.get(k))
                except Exception: return None
            for it in r.json().get('data', []):
                nm = (it.get('indexSymbol') or it.get('index') or '').strip().upper()
                if nm:
                    out[nm] = {'r1d': f(it, 'percentChange'), 'r1m': f(it, 'perChange30d'), 'r1y': f(it, 'perChange365d')}
    except Exception as ex:
        print(f'[nse_index_changes] {ex}')
    return out


def _score_sector(name, close, bench):
    """close/bench: daily close Series. Data-based momentum score; prediction nahi."""
    import pandas as pd
    df = pd.concat([close.rename('s'), bench.rename('b')], axis=1).dropna()
    if len(df) < 70: return None
    s_, b_ = df['s'], df['b']

    def ret(x, n):
        return round((float(x.iloc[-1]) / float(x.iloc[-1 - n]) - 1) * 100, 2) if len(x) > n else None

    r1d, r1w, r1m, r3m, r6m = ret(s_, 1), ret(s_, 5), ret(s_, 21), ret(s_, 63), ret(s_, 126)
    b1m, b3m, b6m = ret(b_, 21), ret(b_, 63), ret(b_, 126)
    rs1m = round(r1m - b1m, 2); rs3m = round(r3m - b3m, 2)
    rs6m = round(r6m - b6m, 2) if (r6m is not None and b6m is not None) else 0.0
    dma50 = float(s_.tail(50).mean()); dma200 = float(s_.tail(200).mean()) if len(s_) >= 200 else None
    cur = float(s_.iloc[-1])
    rs_line = s_ / b_
    rs_now = float(rs_line.iloc[-1]); rs_10 = float(rs_line.iloc[-11]); rs_21 = float(rs_line.iloc[-22])
    rs_hi3m = float(rs_line.tail(63).max())
    above50 = cur > dma50; above200 = (cur > dma200) if dma200 else None
    rs_rising = rs_now > rs_10 and rs_now > rs_21
    rs_near_high = rs_now >= rs_hi3m * 0.98
    score = 0
    score += 25 if rs1m > 0 else (10 if rs1m > -1 else 0)
    score += 20 if rs3m > 0 else (8 if rs3m > -2 else 0)
    score += 15 if above50 else 0
    score += 10 if above200 else 0
    score += 10 if (dma200 and dma50 > dma200) else 0
    score += 10 if rs_rising else 0
    score += 10 if rs_near_high else 0
    if score >= 70 and rs1m > 0 and rs3m > 3 and rs6m > 5:
        cat, why = 'boom', 'Lambe samay se Nifty se aage (1M, 3M, 6M), trend mazboot'
    elif rs1m > 1 and rs_rising and above50 and rs6m <= 5:
        cat, why = 'early', 'Abhi-abhi Nifty se aage nikalna shuru (pehle peeche/barabar tha) — rotation ka early sign'
    elif rs3m > 0 and (rs1m < 0 or not rs_rising):
        cat, why = 'fading', 'Pehle leader tha, ab Nifty se relative strength kam ho rahi hai'
    else:
        cat, why = 'weak', 'Nifty se peeche ya trend kamzor'
    return {'name': name, 'cat': cat, 'why': why, 'score': int(score), 'r1d': r1d, 'r1w': r1w, 'r1m': r1m, 'r3m': r3m,
            'rs1m': rs1m, 'rs3m': rs3m, 'rs6m': rs6m, 'r6m': r6m, 'above50': bool(above50),
            'above200': None if above200 is None else bool(above200),
            'rs_rising': bool(rs_rising), 'last': round(cur, 2)}


@app.route('/api/sector-momentum')
def api_sector_momentum():
    try:
        force = request.args.get('refresh') == '1'
        if _sector_cache['data'] and not force and time.time() - _sector_cache['ts'] < 600:
            return jsonify(_sector_cache['data'])
        from concurrent.futures import ThreadPoolExecutor
        bench = _sector_series('^NSEI')
        if bench is None or len(bench) < 70:
            return jsonify({'error': 'Nifty 50 ka data nahi mila'}), 502

        def work(it):
            nm, (tks, idx) = it
            for tk in tks:
                try:
                    ser = _sector_series(tk)
                    if ser is None or len(ser) < 70: continue
                    r = _score_sector(nm, ser, bench)
                    if r:
                        r['idx'] = idx; r['src'] = tk
                        return (nm, r)
                except Exception as ex:
                    print(f'[sector] {nm} {tk}: {ex}')
            return (nm, None)

        with ThreadPoolExecutor(max_workers=2 if os.environ.get('RENDER') else 6) as ex:
            res = list(ex.map(work, list(SECTOR_YF.items())))
        rows = [r for _, r in res if r]
        missing = [nm for nm, r in res if not r]
        # yfinance se na mile to NSE allIndices se limited data (1D / 1M / 1Y)
        if missing:
            chg = _nse_index_changes(); nf = chg.get('NIFTY 50') or {}
            still = []
            for nm in missing:
                idx = SECTOR_YF[nm][1]; d = chg.get(idx.upper())
                if d and d.get('r1m') is not None and nf.get('r1m') is not None:
                    rows.append({'name': nm, 'idx': idx, 'cat': 'limited', 'score': 0, 'limited': True,
                                 'why': 'Sirf NSE ka 1M/1Y data mila — trend/DMA analysis nahi hua',
                                 'r1d': d.get('r1d'), 'r1m': d.get('r1m'), 'r1y': d.get('r1y'),
                                 'rs1m': round(d['r1m'] - nf['r1m'], 2),
                                 'rs1y': round(d['r1y'] - nf['r1y'], 2) if d.get('r1y') is not None and nf.get('r1y') is not None else None})
                else:
                    still.append(nm)
            missing = still
        rows.sort(key=lambda r: r['score'], reverse=True)
        out = {'rows': rows, 'missing': missing,
               'updated': (datetime.datetime.utcnow() + datetime.timedelta(hours=5, minutes=30)).strftime('%d %b %H:%M IST'),
               'nifty_1m': round((float(bench.iloc[-1]) / float(bench.iloc[-22]) - 1) * 100, 2),
               'nifty_3m': round((float(bench.iloc[-1]) / float(bench.iloc[-64]) - 1) * 100, 2)}
        if rows:
            _sector_cache.update(ts=time.time(), data=out)
        return jsonify(out)
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/intraday/signals')
def api_intraday_signals():
    """Full intraday signal analysis — Upstox for all symbols (indices + stocks), yfinance fallback"""
    sym = request.args.get('sym', 'NIFTY').upper().strip()
    tf  = request.args.get('tf', '15m')

    import numpy as np, math

    # Timeframe config
    # Upstox intraday API only supports today's 1min candles — for 30m/1h/2h/3h we resample
    # For 1D/1W we use historical daily candles (different Upstox endpoint or yfinance)
    INTRADAY_TF  = {'3m', '5m', '15m', '30m', '1h', '2h', '3h'}   # today's candles
    DAILY_TF     = {'1D', '1W'}                                      # historical daily/weekly

    candles_rs = None
    data_source = 'unknown'

    # ── Try Upstox first ──────────────────────────────────────────────────────
    if _upstox_token:
        ikey = _get_instrument_key(sym)
        if ikey:
            import requests as _rq
            ikey_enc = ikey.replace('|', '%7C').replace(' ', '%20')
            try:
                if tf in DAILY_TF:
                    # Historical daily candles — last 1 year
                    import datetime as _dt
                    to_d   = _dt.date.today().strftime('%Y-%m-%d')
                    from_d = (_dt.date.today() - _dt.timedelta(days=365)).strftime('%Y-%m-%d')
                    interval = '1day' if tf == '1D' else '1week'
                    r = _rq.get(
                        f'https://api.upstox.com/v2/historical-candle/{ikey_enc}/{interval}/{to_d}/{from_d}',
                        headers=_upstox_headers(), timeout=15)
                    if r.status_code == 200:
                        raw = r.json().get('data', {}).get('candles', [])
                        if raw:
                            raw.reverse()
                            candles_rs = raw
                            data_source = 'Upstox'
                else:
                    # Intraday 1min candles — resample to requested tf
                    r = _rq.get(
                        f'https://api.upstox.com/v2/historical-candle/intraday/{ikey_enc}/1minute',
                        headers=_upstox_headers(), timeout=15)
                    if r.status_code == 200:
                        raw = r.json().get('data', {}).get('candles', [])
                        if raw:
                            tf_mins = {'3m': 3, '5m': 5, '15m': 15, '30m': 30,
                                       '1h': 60, '2h': 120, '3h': 180}.get(tf, 15)
                            raw.reverse()

                            def resample(candles, mins):
                                if mins == 1: return candles
                                out = []; buf = []
                                for c in candles:
                                    buf.append(c)
                                    if len(buf) >= mins:
                                        out.append([buf[0][0], buf[0][1],
                                            max(x[2] for x in buf), min(x[3] for x in buf),
                                            buf[-1][4], sum(x[5] for x in buf), buf[-1][6]])
                                        buf = []
                                if buf:
                                    out.append([buf[0][0], buf[0][1],
                                        max(x[2] for x in buf), min(x[3] for x in buf),
                                        buf[-1][4], sum(x[5] for x in buf), buf[-1][6]])
                                return out

                            candles_rs = resample(raw, tf_mins)
                            data_source = 'Upstox'
                    elif r.status_code == 400:
                        print(f'[Upstox signals] 400 for {sym} ({ikey}): {r.text[:120]}')
            except Exception as ex:
                print(f'[Upstox signals] {sym}: {ex}')
        else:
            print(f'[Upstox] No instrument key for {sym} — falling back to yfinance')

    # ── yfinance fallback ─────────────────────────────────────────────────────
    if not candles_rs:
        try:
            import yfinance as yf
            # yfinance interval + period mapping
            tf_map = {
                '3m':  '2m',  '5m':  '5m',  '15m': '15m',
                '30m': '30m', '1h':  '60m', '2h':  '60m',
                '3h':  '60m', '1D':  '1d',  '1W':  '1wk',
            }
            period_map = {
                '3m':  '1d',  '5m':  '1d',  '15m': '5d',
                '30m': '5d',  '1h':  '5d',  '2h':  '10d',
                '3h':  '10d', '1D':  '1y',  '1W':  '2y',
            }
            yf_tf  = tf_map.get(tf, '15m')
            period = period_map.get(tf, '5d')
            idx_map = {
                'NIFTY': '^NSEI', 'BANKNIFTY': '^NSEBANK',
                'FINNIFTY': 'NIFTY_FIN_SERVICE.NS', 'SENSEX': '^BSESN',
                'MIDCPNIFTY': 'NIFTY_MID_SELECT.NS',
            }
            yf_sym = idx_map.get(sym, f'{sym}.NS')
            hist = yf.download(yf_sym, period=period, interval=yf_tf,
                               auto_adjust=True, progress=False)
            if hist is None or hist.empty:
                return jsonify({'error': f'{sym} ka data nahi mila — symbol check karo'}), 404
            if hasattr(hist.columns, 'levels'):
                hist.columns = hist.columns.get_level_values(0)
            try:
                hist.index = hist.index.tz_localize(None) if hist.index.tzinfo else hist.index
            except: pass
            hist = hist.dropna(subset=['Close', 'High', 'Low'])
            if len(hist) < 5:
                return jsonify({'error': f'{sym} ka data bahut kam — market band hoga'}), 404
            # Convert to candles_rs format: [ts, open, high, low, close, volume, 0]
            candles_rs = []
            for i, row in hist.iterrows():
                candles_rs.append([
                    str(i), float(row.get('Open', row['Close'])),
                    float(row['High']), float(row['Low']),
                    float(row['Close']),
                    float(row.get('Volume', 0)), 0
                ])
        except Exception as ex:
            import traceback; traceback.print_exc()
            return jsonify({'error': f'Data fetch failed: {str(ex)}'}), 500

    if not candles_rs or len(candles_rs) < 5:
        return jsonify({'error': f'{sym} ka data nahi mila — market band hoga ya symbol galat hai'}), 404

    try:
        c = np.array([x[4] for x in candles_rs], dtype=float)
        h = np.array([x[2] for x in candles_rs], dtype=float)
        l = np.array([x[3] for x in candles_rs], dtype=float)
        o = np.array([x[1] for x in candles_rs], dtype=float)
        v = np.array([x[5] for x in candles_rs], dtype=float)
        n = len(c)

        # Aaj ki candles ka start (VWAP/ORB/day-high-low sirf aaj ke liye)
        if tf in DAILY_TF:
            ds = max(0, n - 20)
        else:
            last_day_s = str(candles_rs[-1][0])[:10]
            ds = next((i for i, x in enumerate(candles_rs) if str(x[0])[:10] == last_day_s), 0)

        def ema(arr, p):
            k = 2/(p+1); e = [arr[0]]
            for x in arr[1:]: e.append(x*k + e[-1]*(1-k))
            return np.array(e)

        def rsi(arr, p=14):
            d = np.diff(arr)
            g = np.where(d>0,d,0); ls = np.where(d<0,-d,0)
            ag = np.mean(g[:p]); al = np.mean(ls[:p])
            for i in range(p, len(d)):
                ag=(ag*(p-1)+g[i])/p; al=(al*(p-1)+ls[i])/p
            return round(100-100/(1+ag/al),1) if al>0 else 100.0

        ema9=ema(c,9); ema21=ema(c,21)
        rsi_val = rsi(c) if n > 14 else 50.0

        # VWAP
        tp = (h+l+c)/3
        vwap = None
        if tf not in DAILY_TF and float(np.sum(v[ds:]))>0:
            vwap = round(float(np.sum(tp[ds:]*v[ds:])/np.sum(v[ds:])),2)

        # Supertrend
        atr_p=10; mult=3.0
        tr = np.array([max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,n)])
        atr_arr=np.zeros(n); atr_arr[1]=tr[0] if len(tr)>0 else 0
        for i in range(2,n): atr_arr[i]=(atr_arr[i-1]*(atr_p-1)+tr[i-1])/atr_p
        ub=(h+l)/2+mult*atr_arr; lb=(h+l)/2-mult*atr_arr
        trend=np.ones(n)
        for i in range(1,n):
            if c[i]>ub[i-1]: trend[i]=1
            elif c[i]<lb[i-1]: trend[i]=-1
            else: trend[i]=trend[i-1]
        st=np.where(trend==1,lb,ub)
        st_signal='BUY' if trend[-1]==1 else 'SELL'
        st_val=round(float(st[-1]),2)

        # MACD
        ema12=ema(c,12); ema26=ema(c,26)
        macd_line=ema12-ema26
        sig_line=ema(macd_line[25:],9) if n>25 else np.array([0])
        macd_val=round(float(macd_line[-1]),2); sig_val=round(float(sig_line[-1]),2)
        macd_cross='Bullish' if macd_val>sig_val else 'Bearish'

        # ORB (pehle 15 min, sirf aaj ke candles; <=30m timeframe par)
        orb=None
        _tfm={'3m':3,'5m':5,'15m':15,'30m':30}.get(tf)
        if _tfm and (n-ds)>max(1,round(15/_tfm)):
            k=max(1,round(15/_tfm))
            orb_h=float(np.max(h[ds:ds+k])); orb_l=float(np.min(l[ds:ds+k])); cur=float(c[-1])
            rng_o=max(orb_h-orb_l,1e-9)
            if cur>orb_h:
                ext_o=(cur-orb_h)/rng_o
                orb_status='ABOVE ORB 🚀'+(' (extended — chase mat karo)' if ext_o>1.5 else '')
            elif cur<orb_l:
                ext_o=(orb_l-cur)/rng_o
                orb_status='BELOW ORB 📉'+(' (extended — chase mat karo)' if ext_o>1.5 else '')
            else:
                ext_o=0.0; orb_status='INSIDE ORB ⏳'
            orb={'high':round(orb_h,2),'low':round(orb_l,2),'status':orb_status,'ext':round(ext_o,1)}

        # BB
        bb_mid=bb_upper=bb_lower=bb_pct=None
        if n>=20:
            w=c[-20:]; bb_mid=round(float(np.mean(w)),2); bb_std=float(np.std(w))
            bb_upper=round(bb_mid+2*bb_std,2); bb_lower=round(bb_mid-2*bb_std,2)
            rng=bb_upper-bb_lower
            bb_pct=round((float(c[-1])-bb_lower)/rng*100,1) if rng>0 else 50

        if float(np.sum(v))<=0: vol_ratio=None            # index: volume data nahi
        elif n>=22:
            avg_vol=float(np.mean(v[-22:-2])); vol_ratio=round(float(v[-2])/avg_vol,2) if avg_vol>0 else None
        else:
            avg_vol=float(np.mean(v)); vol_ratio=round(float(v[-1])/avg_vol,2) if avg_vol>0 else None
        atr_val=round(float(atr_arr[-1]),2)
        cur=float(c[-1])

        # Score
        score=0; bull=[]; bear=[]
        if 40<=rsi_val<=65: score+=20; bull.append(f'RSI {rsi_val} — momentum zone')
        elif rsi_val>65: score+=8; bear.append(f'RSI {rsi_val} — overbought')
        elif rsi_val<35: score+=5; bear.append(f'RSI {rsi_val} — oversold')
        else: score+=10
        if float(ema9[-1])>float(ema21[-1]): score+=20; bull.append('EMA9 > EMA21 — bullish')
        else: bear.append('EMA9 < EMA21 — bearish')
        if vwap:
            if cur>vwap: score+=20; bull.append(f'Price above VWAP ({vwap})')
            else: score+=5; bear.append(f'Price below VWAP ({vwap})')
        if st_signal=='BUY': score+=25; bull.append(f'Supertrend BUY @ {st_val}')
        else: bear.append(f'Supertrend SELL @ {st_val}')
        if macd_cross=='Bullish': score+=15; bull.append('MACD bullish')
        else: bear.append('MACD bearish')
        score=min(score,100)

        if score>=75: verdict='STRONG BUY'; vtype='strong_buy'; hint='CALL option consider karo'
        elif score>=60: verdict='BUY'; vtype='buy'; hint='CALL option — confirm karo pehle'
        elif score<=25: verdict='STRONG SELL'; vtype='strong_sell'; hint='PUT option consider karo'
        elif score<=40: verdict='SELL / AVOID'; vtype='sell'; hint='PUT option — confirm karo pehle'
        else: verdict='NEUTRAL / WAIT'; vtype='neutral'; hint='Sideline raho — clear signal nahi'

        # ── Structure-based SL/Target (R:R ab fixed nahi) ──
        look=min(6,n); sw_low=float(np.min(l[-look:])); sw_high=float(np.max(h[-look:]))
        day_hi=float(np.max(h[ds:])); day_lo=float(np.min(l[ds:]))
        e21=float(ema21[-1])
        sl_b=min(sw_low,e21)-0.25*atr_val
        sl_b=min(sl_b,cur-1.0*atr_val); sl_b=max(sl_b,cur-3.0*atr_val)
        risk_b=max(cur-sl_b,1e-9)
        tgt_b=min(day_hi,cur+3*risk_b) if day_hi>=cur+1.5*risk_b else cur+2*risk_b     # max 3R
        sl_s=max(sw_high,e21)+0.25*atr_val
        sl_s=max(sl_s,cur+1.0*atr_val); sl_s=min(sl_s,cur+3.0*atr_val)
        risk_s=max(sl_s-cur,1e-9)
        tgt_s=max(day_lo,cur-3*risk_s) if day_lo<=cur-1.5*risk_s else cur-2*risk_s     # max 3R
        sl_buy=round(sl_b,2); tgt_buy=round(tgt_b,2); sl_sell=round(sl_s,2); tgt_sell=round(tgt_s,2)
        rr_buy=round((tgt_b-cur)/risk_b,2); rr_sell=round((cur-tgt_s)/risk_s,2)

        # ── Extended / time warnings ──
        ext_atr=(cur-e21)/atr_val if atr_val>0 else 0.0
        ext_up=bool(rsi_val>=75 or (bb_pct is not None and bb_pct>100) or ext_atr>3)
        ext_dn=bool(rsi_val<=25 or (bb_pct is not None and bb_pct<0) or ext_atr<-3)
        extended=False; warnings=[]
        if vtype in ('strong_buy','buy') and ext_up:
            extended=True; verdict='BUY — EXTENDED'
            hint='Fresh CALL mat lo: price EMA21/VWAP se bahut door hai. Pullback ka wait karo'
            warnings.append(f'Price EMA21 se {round(ext_atr,1)} ATR upar, RSI {rsi_val} — chase risky, pullback par entry dekho')
        elif vtype in ('strong_sell','sell') and ext_dn:
            extended=True; verdict='SELL — EXTENDED'
            hint='Fresh PUT mat lo: price bahut gir chuka hai, bounce ka risk. Pullback ka wait karo'
            warnings.append(f'Price EMA21 se {round(abs(ext_atr),1)} ATR neeche, RSI {rsi_val} — bounce risk')
        if tf in INTRADAY_TF:
            ist_now=datetime.datetime.utcnow()+datetime.timedelta(hours=5,minutes=30)
            hm=(ist_now.hour,ist_now.minute)
            if ist_now.weekday()<5 and (14,30)<=hm<=(15,30):
                warnings.append('2:30 PM ke baad naya option buying risky — theta tezi se kat-ta hai')
            if ist_now.weekday()<5 and (9,15)<=hm<(9,30):
                warnings.append('Pehle 15 min noise zyada hota hai — ORB banne ka wait karo')
        if tf in ('3m','5m'): warnings.append('5m signal ko 15m/1H trend se confirm karo (bade timeframe ke against trade mat lo)')
        if vol_ratio is None: warnings.append('Index ka volume data nahi hota — volume confirmation yahan nahi milega')
        pdh,pdl,pdc=_prev_day_levels(sym) if tf in INTRADAY_TF else (None,None,None)

        chart_candles=[]
        for i in range(max(0,n-60),n):
            ts = candles_rs[i][0]
            if hasattr(ts, 'strftime'): ts = ts.strftime('%H:%M')
            elif isinstance(ts, str): ts = ts[:16].replace('T',' ').replace('+05:30','')
            chart_candles.append({
                't': ts, 'o':round(float(o[i]),2),'h':round(float(h[i]),2),
                'l':round(float(l[i]),2),'c':round(float(c[i]),2),
                'v':int(v[i]),
                'ema9':round(float(ema9[i]),2),'ema21':round(float(ema21[i]),2),
                'st':round(float(st[i]),2),'st_up':bool(trend[i]==1),'vwap':vwap,
            })

        data_source = 'Upstox' if data_source == 'Upstox' else 'yfinance'
        return jsonify({
            'sym':sym,'tf':tf,'cur':round(cur,2),
            'rsi':rsi_val,'ema9':round(float(ema9[-1]),2),'ema21':round(float(ema21[-1]),2),
            'vwap':vwap,'macd':macd_val,'macd_signal':sig_val,'macd_cross':macd_cross,
            'supertrend':st_val,'supertrend_signal':st_signal,
            'bb_upper':bb_upper,'bb_lower':bb_lower,'bb_mid':bb_mid,'bb_pct':bb_pct,
            'atr':atr_val,'vol_ratio':vol_ratio,'orb':orb,'score':score,
            'verdict':verdict,'verdict_type':vtype,'option_hint':hint,
            'bull_reasons':bull,'bear_reasons':bear,
            'sl_buy':sl_buy,'tgt_buy':tgt_buy,'sl_sell':sl_sell,'tgt_sell':tgt_sell,'rr_buy':rr_buy,'rr_sell':rr_sell,'extended':extended,'warnings':warnings,'pdh':pdh,'pdl':pdl,'pdc':pdc,'day_high':round(day_hi,2),'day_low':round(day_lo,2),'ext_atr':round(ext_atr,1),
            'candles':chart_candles,'data_source':data_source,
        })
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500

        # raw format: [timestamp, open, high, low, close, volume, oi]
        # Resample to requested timeframe
        tf_mins = {'3m': 3, '5m': 5, '15m': 15, '1h': 60}.get(tf, 15)
        raw.reverse()  # oldest first

        def resample(candles, mins):
            if mins == 1: return candles
            out = []
            buf = []
            for c in candles:
                buf.append(c)
                if len(buf) >= mins:
                    out.append([
                        buf[0][0],
                        buf[0][1],           # open
                        max(x[2] for x in buf),  # high
                        min(x[3] for x in buf),  # low
                        buf[-1][4],          # close
                        sum(x[5] for x in buf),  # volume
                        buf[-1][6],          # oi
                    ])
                    buf = []
            if buf:  # partial last candle
                out.append([buf[0][0], buf[0][1], max(x[2] for x in buf),
                            min(x[3] for x in buf), buf[-1][4],
                            sum(x[5] for x in buf), buf[-1][6]])
            return out

        candles_rs = resample(raw, tf_mins)
        if len(candles_rs) < 20:
            return jsonify({'error': f'Data bahut kam ({len(candles_rs)} candles) — 15m ya 1h try karo'}), 400

        c = np.array([x[4] for x in candles_rs], dtype=float)
        h = np.array([x[2] for x in candles_rs], dtype=float)
        l = np.array([x[3] for x in candles_rs], dtype=float)
        o = np.array([x[1] for x in candles_rs], dtype=float)
        v = np.array([x[5] for x in candles_rs], dtype=float)
        n = len(c)

        def ema(arr, p):
            k = 2/(p+1); e = [arr[0]]
            for x in arr[1:]: e.append(x*k + e[-1]*(1-k))
            return np.array(e)

        def rsi(arr, p=14):
            d = np.diff(arr)
            g = np.where(d>0,d,0); ls = np.where(d<0,-d,0)
            ag = np.mean(g[:p]); al = np.mean(ls[:p])
            for i in range(p, len(d)):
                ag=(ag*(p-1)+g[i])/p; al=(al*(p-1)+ls[i])/p
            return round(100-100/(1+ag/al),1) if al>0 else 100.0

        ema9=ema(c,9); ema21=ema(c,21)
        rsi_val = rsi(c)

        # VWAP (today)
        tp = (h+l+c)/3
        cum_vol = np.cumsum(v)
        vwap = round(float(np.sum(tp*v)/cum_vol[-1]),2) if cum_vol[-1]>0 else None

        # Supertrend
        atr_p=10; mult=3.0
        tr = np.array([max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,n)])
        atr_arr=np.zeros(n); atr_arr[1]=tr[0]
        for i in range(2,n): atr_arr[i]=(atr_arr[i-1]*(atr_p-1)+tr[i-1])/atr_p
        ub=(h+l)/2+mult*atr_arr; lb=(h+l)/2-mult*atr_arr
        trend=np.ones(n)
        for i in range(1,n):
            if c[i]>ub[i-1]: trend[i]=1
            elif c[i]<lb[i-1]: trend[i]=-1
            else: trend[i]=trend[i-1]
        st=np.where(trend==1,lb,ub)
        st_signal='BUY' if trend[-1]==1 else 'SELL'
        st_val=round(float(st[-1]),2)

        # MACD
        ema12=ema(c,12); ema26=ema(c,26)
        macd_line=ema12-ema26
        sig_line=ema(macd_line[25:],9) if n>25 else np.array([0])
        macd_val=round(float(macd_line[-1]),2); sig_val=round(float(sig_line[-1]),2)
        macd_cross='Bullish' if macd_val>sig_val else 'Bearish'

        # ORB (first 3 candles of day)
        orb=None
        if n>=3:
            orb_h=float(np.max(h[:3])); orb_l=float(np.min(l[:3]))
            cur=float(c[-1])
            orb_status='ABOVE ORB' if cur>orb_h else ('BELOW ORB' if cur<orb_l else 'INSIDE ORB')
            orb={'high':round(orb_h,2),'low':round(orb_l,2),'status':orb_status}

        # BB
        bb_mid=bb_upper=bb_lower=bb_pct=None
        if n>=20:
            w=c[-20:]; bb_mid=round(float(np.mean(w)),2); bb_std=float(np.std(w))
            bb_upper=round(bb_mid+2*bb_std,2); bb_lower=round(bb_mid-2*bb_std,2)
            rng=bb_upper-bb_lower
            bb_pct=round((float(c[-1])-bb_lower)/rng*100,1) if rng>0 else 50

        avg_vol=float(np.mean(v[-20:])) if n>=20 else float(np.mean(v))
        vol_ratio=round(float(v[-1])/avg_vol,2) if avg_vol>0 else 1.0
        atr_val=round(float(atr_arr[-1]),2)
        cur=float(c[-1])

        # Score
        score=0; bull=[]; bear=[]
        if 40<=rsi_val<=65: score+=20; bull.append(f'RSI {rsi_val} — momentum zone')
        elif rsi_val>65: score+=8; bear.append(f'RSI {rsi_val} — overbought')
        elif rsi_val<35: score+=5; bear.append(f'RSI {rsi_val} — oversold')
        else: score+=10
        if float(ema9[-1])>float(ema21[-1]): score+=20; bull.append('EMA9 > EMA21 — bullish')
        else: bear.append('EMA9 < EMA21 — bearish')
        if vwap:
            if cur>vwap: score+=20; bull.append(f'Price above VWAP ({vwap})')
            else: score+=5; bear.append(f'Price below VWAP ({vwap})')
        if st_signal=='BUY': score+=25; bull.append(f'Supertrend BUY @ {st_val}')
        else: bear.append(f'Supertrend SELL @ {st_val}')
        if macd_cross=='Bullish': score+=15; bull.append('MACD bullish')
        else: bear.append('MACD bearish')
        score=min(score,100)

        if score>=75: verdict='STRONG BUY'; vtype='strong_buy'; hint='CALL option consider karo'
        elif score>=60: verdict='BUY'; vtype='buy'; hint='CALL option — confirm karo pehle'
        elif score<=25: verdict='STRONG SELL'; vtype='strong_sell'; hint='PUT option consider karo'
        elif score<=40: verdict='SELL / AVOID'; vtype='sell'; hint='PUT option — confirm karo pehle'
        else: verdict='NEUTRAL / WAIT'; vtype='neutral'; hint='Sideline raho — clear signal nahi'

        sl_buy=round(cur-1.5*atr_val,2); tgt_buy=round(cur+2*atr_val,2)
        sl_sell=round(cur+1.5*atr_val,2); tgt_sell=round(cur-2*atr_val,2)

        chart_candles=[]
        for i in range(max(0,n-60),n):
            chart_candles.append({
                't': candles_rs[i][0][:16].replace('T',' ').replace('+05:30',''),
                'o':round(float(o[i]),2),'h':round(float(h[i]),2),
                'l':round(float(l[i]),2),'c':round(float(c[i]),2),
                'v':int(v[i]),
                'ema9':round(float(ema9[i]),2),'ema21':round(float(ema21[i]),2),
                'st':round(float(st[i]),2),'st_up':bool(trend[i]==1),'vwap':vwap,
            })

        return jsonify({
            'sym':sym,'tf':tf,'cur':round(cur,2),
            'rsi':rsi_val,'ema9':round(float(ema9[-1]),2),'ema21':round(float(ema21[-1]),2),
            'vwap':vwap,'macd':macd_val,'macd_signal':sig_val,'macd_cross':macd_cross,
            'supertrend':st_val,'supertrend_signal':st_signal,
            'bb_upper':bb_upper,'bb_lower':bb_lower,'bb_mid':bb_mid,'bb_pct':bb_pct,
            'atr':atr_val,'vol_ratio':vol_ratio,'orb':orb,'score':score,
            'verdict':verdict,'verdict_type':vtype,'option_hint':hint,
            'bull_reasons':bull,'bear_reasons':bear,
            'sl_buy':sl_buy,'tgt_buy':tgt_buy,'sl_sell':sl_sell,'tgt_sell':tgt_sell,
            'candles':chart_candles,
        })
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500


# ══════════════════════════════════════════════════════════════════════════════
# UPSTOX API — Token Management
# ══════════════════════════════════════════════════════════════════════════════
_UPSTOX_TOKEN_FILE = os.path.join(DATA_DIR, 'upstox_token.json')
_upstox_token = ''

def _load_upstox_token():
    global _upstox_token
    try:
        if os.path.exists(_UPSTOX_TOKEN_FILE):
            with open(_UPSTOX_TOKEN_FILE) as f:
                d = json.load(f)
                _upstox_token = d.get('token', '')
    except: pass

def _save_upstox_token(token):
    global _upstox_token
    _upstox_token = token
    try:
        write_json(_UPSTOX_TOKEN_FILE, {'token': token})
    except: pass

_load_upstox_token()

def _upstox_headers():
    return {'Authorization': f'Bearer {_upstox_token}', 'Accept': 'application/json'}

# ── Upstox Instrument Key Cache ───────────────────────────────────────────────
# Format: { 'RELIANCE': 'NSE_EQ|INE002A01018', 'TCS': 'NSE_EQ|INE467B01029', ... }
_UPSTOX_INSTRUMENTS_FILE = os.path.join(BASE, 'upstox_instruments.json')
_upstox_instruments: dict = {}      # symbol → EQ instrument_key (for signals/live price)
_upstox_fo_instruments: dict = {}   # symbol → FO instrument_key (for option chain) — currently same as EQ
_instruments_lock = threading.Lock()

def _load_instruments_cache():
    global _upstox_instruments, _upstox_fo_instruments
    try:
        if os.path.exists(_UPSTOX_INSTRUMENTS_FILE):
            with open(_UPSTOX_INSTRUMENTS_FILE) as f:
                data = json.load(f)
            # Support both old format (flat dict) and new format ({'eq':..., 'fo':...})
            if isinstance(data, dict) and 'eq' in data:
                _upstox_instruments    = data.get('eq', {})
                _upstox_fo_instruments = data.get('fo', {})
            else:
                _upstox_instruments    = data  # old flat format
                _upstox_fo_instruments = {}
            print(f'[Upstox] Instruments cache loaded: {len(_upstox_instruments)} EQ symbols')
    except Exception as ex:
        print(f'[Upstox] Cache load error: {ex}')

def _save_instruments_cache():
    try:
        with open(_UPSTOX_INSTRUMENTS_FILE, 'w') as f:
            json.dump({'eq': _upstox_instruments, 'fo': _upstox_fo_instruments}, f)
    except Exception as ex:
        print(f'[Upstox] Cache save error: {ex}')

def _fetch_upstox_instruments():
    """
    Download Upstox NSE instruments CSV and build two maps:
    - _upstox_instruments:    symbol → EQ instrument_key  (for live price / signals / option chain)
    - _upstox_fo_instruments: symbol → lot_size           (for FNO info)
    Upstox public CSV (no auth needed):
      https://assets.upstox.com/market-quote/instruments/exchange/NSE.csv.gz
    instrument_type values: EQUITY, OPTSTK, OPTIDX, FUTSTK, FUTIDX, etc.
    """
    global _upstox_instruments, _upstox_fo_instruments
    import requests as _rq, gzip, io, csv

    url = 'https://assets.upstox.com/market-quote/instruments/exchange/NSE.csv.gz'
    print('[Upstox] Downloading instruments CSV...')
    try:
        r = _rq.get(url, timeout=30)
        if r.status_code != 200:
            print(f'[Upstox] Instruments download failed: {r.status_code}')
            return False

        with gzip.open(io.BytesIO(r.content), 'rt', encoding='utf-8') as gz:
            reader = csv.DictReader(gz)
            eq_map  = {}   # symbol → NSE_EQ instrument_key
            lot_map = {}   # symbol → lot_size (from FUTSTK rows)
            for row in reader:
                itype = row.get('instrument_type', '').strip().upper()
                sym   = row.get('tradingsymbol', '').strip().upper()
                ikey  = row.get('instrument_key', '').strip()
                if not sym or not ikey:
                    continue
                # EQUITY rows → EQ instrument key (used for signals + option chain)
                if itype == 'EQUITY':
                    eq_map[sym] = ikey
                # FUTSTK rows → get lot size for FNO stocks
                elif itype == 'FUTSTK':
                    try:
                        lot_map[sym] = int(float(row.get('lot_size', 0)))
                    except: pass

        with _instruments_lock:
            _upstox_instruments    = eq_map
            _upstox_fo_instruments = lot_map

        # Save both maps
        try:
            with open(_UPSTOX_INSTRUMENTS_FILE, 'w') as f:
                json.dump({'eq': eq_map, 'fo': lot_map}, f)
        except Exception as ex:
            print(f'[Upstox] Cache save error: {ex}')

        print(f'[Upstox] Instruments refreshed: {len(eq_map)} EQ symbols, {len(lot_map)} FNO stocks')
        return True
    except Exception as ex:
        import traceback; traceback.print_exc()
        print(f'[Upstox] Instruments fetch error: {ex}')
        return False

def _get_instrument_key(sym: str) -> str:
    """
    Return Upstox instrument_key for a symbol.
    Indices use hardcoded keys; stocks use the downloaded CSV cache.
    """
    # Indices — hardcoded
    idx_keys = {
        'NIFTY':      'NSE_INDEX|Nifty 50',
        'BANKNIFTY':  'NSE_INDEX|Nifty Bank',
        'FINNIFTY':   'NSE_INDEX|Nifty Fin Service',
        'MIDCPNIFTY': 'NSE_INDEX|NIFTY MID SELECT',
        'SENSEX':     'BSE_INDEX|SENSEX',
    }
    if sym in idx_keys:
        return idx_keys[sym]

    # Stocks — from CSV cache
    with _instruments_lock:
        key = _upstox_instruments.get(sym)
    if key:
        return key

    # Cache miss — try to refresh once
    if _upstox_instruments:
        return ''   # cache loaded but sym not found
    # Cache empty — download now (blocking, first time only)
    _fetch_upstox_instruments()
    with _instruments_lock:
        return _upstox_instruments.get(sym, '')

# Load cache on startup; refresh in background if stale (>1 day old)
_load_instruments_cache()

def _maybe_refresh_instruments():
    """Refresh instruments CSV in background if cache is empty or >24h old."""
    if not _upstox_instruments:
        threading.Thread(target=_fetch_upstox_instruments, daemon=True).start()
        return
    try:
        mtime = os.path.getmtime(_UPSTOX_INSTRUMENTS_FILE)
        age_h = (datetime.datetime.now().timestamp() - mtime) / 3600
        if age_h > 24:
            threading.Thread(target=_fetch_upstox_instruments, daemon=True).start()
    except: pass

_maybe_refresh_instruments()

# Upstox instrument keys (legacy — kept for compat, use _get_instrument_key() instead)
_UPSTOX_IDX = {
    'NIFTY':      'NSE_INDEX|Nifty 50',
    'BANKNIFTY':  'NSE_INDEX|Nifty Bank',
    'FINNIFTY':   'NSE_INDEX|Nifty Fin Service',
    'MIDCPNIFTY': 'NSE_INDEX|NIFTY MID SELECT',
    'SENSEX':     'BSE_INDEX|SENSEX',
}

# Upstox option chain instrument keys (different from quote keys)
_UPSTOX_OC_IDX = {
    'NIFTY':      'NSE_INDEX|Nifty 50',
    'BANKNIFTY':  'NSE_INDEX|Nifty Bank',
    'FINNIFTY':   'NSE_INDEX|Nifty Fin Service',
    'MIDCPNIFTY': 'NSE_INDEX|NIFTY MID SELECT',
    'SENSEX':     'BSE_INDEX|SENSEX',
}

@app.route('/api/upstox/refresh_instruments', methods=['POST'])
def api_refresh_instruments():
    """Manually refresh Upstox instruments CSV cache"""
    ok = _fetch_upstox_instruments()
    return jsonify({'ok': ok, 'count': len(_upstox_instruments)})

@app.route('/api/upstox/instruments_status')
def api_instruments_status():
    """Check instruments cache status"""
    age_h = None
    try:
        if os.path.exists(_UPSTOX_INSTRUMENTS_FILE):
            mtime = os.path.getmtime(_UPSTOX_INSTRUMENTS_FILE)
            age_h = round((datetime.datetime.now().timestamp() - mtime) / 3600, 1)
    except: pass
    with _instruments_lock:
        eq_count = len(_upstox_instruments)
        fo_count = len(_upstox_fo_instruments)
        sample   = dict(list(_upstox_instruments.items())[:5])
    return jsonify({
        'loaded':    bool(_upstox_instruments),
        'count':     eq_count,
        'fo_count':  fo_count,
        'age_hours': age_h,
        'sample':    sample,
    })

@app.route('/api/upstox/token', methods=['POST'])
def api_upstox_set_token():
    data = request.get_json(silent=True) or {}
    token = data.get('token', '').strip()
    if not token:
        return jsonify({'error': 'Token required'}), 400
    # Quick validate
    import requests as _rq
    r = _rq.get('https://api.upstox.com/v2/market-quote/quotes?instrument_key=NSE_INDEX|Nifty%2050',
                headers={'Authorization': f'Bearer {token}', 'Accept': 'application/json'}, timeout=8)
    if r.status_code != 200:
        return jsonify({'error': f'Token invalid — Upstox returned {r.status_code}'}), 400
    _save_upstox_token(token)
    return jsonify({'ok': True, 'message': 'Token saved!'})

@app.route('/api/upstox/status')
def api_upstox_status():
    if not _upstox_token:
        return jsonify({'ok': False, 'message': 'Token not set'})
    try:
        import requests as _rq
        r = _rq.get('https://api.upstox.com/v2/market-quote/quotes?instrument_key=NSE_INDEX|Nifty%2050',
                    headers=_upstox_headers(), timeout=8)
        if r.status_code == 200:
            d = r.json().get('data', {})
            spot = list(d.values())[0].get('ohlc', {}).get('close', 0) if d else 0
            return jsonify({'ok': True, 'message': 'Connected', 'nifty_spot': spot})
        return jsonify({'ok': False, 'message': f'Token expired or invalid ({r.status_code})'})
    except Exception as e:
        return jsonify({'ok': False, 'message': str(e)})
_OC_COOKIES_FILE = os.path.join(DATA_DIR, 'nse_oc_cookies.json')  # kept for compat

def _upstox_get_nearest_expiry(sym):
    """
    Get nearest expiry option chain from Upstox.
    For indices: use NSE_INDEX keys.
    For stocks: use NSE_EQ|ISIN key — Upstox option chain API accepts EQ keys for FNO stocks.
    Tries next 45 days to find a valid expiry.
    """
    import requests as _rq, datetime as _dt

    # Get the right instrument key
    ikey = _get_instrument_key(sym)
    if not ikey:
        print(f'[OC] No instrument key for {sym} — instruments cache empty? Refresh karo.')
        return None, []

    ikey_enc = ikey.replace('|', '%7C').replace(' ', '%20')
    today = _dt.date.today()

    print(f'[OC] Fetching option chain for {sym} using key: {ikey}')

    for delta in range(0, 45):
        exp = (today + _dt.timedelta(days=delta)).strftime('%Y-%m-%d')
        try:
            r = _rq.get(
                f'https://api.upstox.com/v2/option/chain?instrument_key={ikey_enc}&expiry_date={exp}',
                headers=_upstox_headers(), timeout=10)
            if r.status_code == 200:
                data = r.json().get('data', [])
                if data:
                    print(f'[OC] Found expiry {exp} for {sym} — {len(data)} strikes')
                    return exp, data
            elif r.status_code == 400:
                # Bad request — key might be wrong, log and stop
                print(f'[OC] 400 for {sym} ({ikey}): {r.text[:150]}')
                break
        except Exception as ex:
            print(f'[OC] {sym} expiry {exp}: {ex}')
            continue

    return None, []


@app.route('/api/intraday/set_cookies', methods=['POST'])
def api_set_oc_cookies():
    """Legacy — redirect to Upstox token setup"""
    return jsonify({'error': 'NSE cookies deprecated. Use /api/upstox/token instead'}), 410


@app.route('/api/intraday/cookie_status')
def api_oc_cookie_status():
    """Check Upstox token status"""
    if not _upstox_token:
        return jsonify({'has_cookies': False, 'has_nsit': False, 'working': False,
                        'message': 'Upstox token not set'})
    try:
        import requests as _rq
        r = _rq.get('https://api.upstox.com/v2/market-quote/quotes?instrument_key=NSE_INDEX|Nifty%2050',
                    headers=_upstox_headers(), timeout=8)
        working = r.status_code == 200
        return jsonify({'has_cookies': True, 'has_nsit': True, 'working': working,
                        'message': 'Upstox connected' if working else 'Token expired'})
    except Exception as e:
        return jsonify({'has_cookies': False, 'has_nsit': False, 'working': False, 'message': str(e)})


@app.route('/api/intraday/optionchain')
def api_option_chain():
    """Option Chain via Upstox API"""
    sym = request.args.get('sym', 'NIFTY').upper().strip()
    if not _upstox_token:
        return jsonify({'error': 'Upstox token not set — ⚙️ Upstox tab mein token add karo'}), 503

    # Check if we have instrument key
    ikey_check = _get_instrument_key(sym)
    if not ikey_check:
        return jsonify({'error': f'{sym} ka instrument key nahi mila — ⚙️ Upstox tab → "Refresh Instruments" click karo'}), 404

    try:
        import requests as _rq
        expiry, data = _upstox_get_nearest_expiry(sym)
        if not data:
            return jsonify({'error': f'{sym} ka option chain nahi mila. Possible reasons:\n1. {sym} FNO mein nahi hai\n2. Upstox token expire ho gaya — refresh karo\n3. Market band hai — expiry data unavailable'}), 404

        # Get spot price
        ikey = _get_instrument_key(sym) or _UPSTOX_IDX.get(sym, 'NSE_INDEX|Nifty 50')
        ikey_enc = ikey.replace('|','%7C').replace(' ','%20')
        spot = 0
        try:
            rq = _rq.get(f'https://api.upstox.com/v2/market-quote/quotes?instrument_key={ikey_enc}',
                         headers=_upstox_headers(), timeout=8)
            if rq.status_code == 200:
                qd = rq.json().get('data', {})
                if qd:
                    spot = list(qd.values())[0].get('ohlc', {}).get('close', 0)
        except: pass

        chain = []
        for item in data:
            ce = item.get('call_options', {}).get('market_data', {})
            pe = item.get('put_options',  {}).get('market_data', {})
            strike = item.get('strike_price', 0)
            ce_oi = ce.get('oi', 0) or 0
            pe_oi = pe.get('oi', 0) or 0
            ce_prev = ce.get('prev_oi', 0) or 0
            pe_prev = pe.get('prev_oi', 0) or 0
            chain.append({
                'strike':    strike,
                'ce_ltp':    ce.get('ltp', 0) or 0,
                'ce_oi':     ce_oi,
                'ce_chg_oi': round(ce_oi - ce_prev, 0),
                'ce_iv':     ce.get('iv', 0) or 0,
                'ce_vol':    ce.get('volume', 0) or 0,
                'pe_ltp':    pe.get('ltp', 0) or 0,
                'pe_oi':     pe_oi,
                'pe_chg_oi': round(pe_oi - pe_prev, 0),
                'pe_iv':     pe.get('iv', 0) or 0,
                'pe_vol':    pe.get('volume', 0) or 0,
            })

        chain.sort(key=lambda x: x['strike'])
        total_ce_oi = sum(x['ce_oi'] for x in chain)
        total_pe_oi = sum(x['pe_oi'] for x in chain)
        pcr = round(total_pe_oi / total_ce_oi, 3) if total_ce_oi > 0 else 0
        max_pain = _calc_max_pain(chain)
        atm = min(chain, key=lambda x: abs(x['strike'] - spot))['strike'] if chain and spot else 0

        return jsonify({
            'sym': sym, 'spot': spot, 'expiry': expiry,
            'expiry_dates': [expiry], 'atm': atm,
            'pcr': pcr, 'max_pain': max_pain,
            'total_ce_oi': total_ce_oi, 'total_pe_oi': total_pe_oi,
            'chain': chain,
        })
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500


def _calc_max_pain(chain):
    if not chain: return 0
    strikes = [x['strike'] for x in chain]
    min_loss = float('inf'); max_pain = strikes[0]
    for s in strikes:
        loss = sum(max(0, k-s)*x['ce_oi'] + max(0, s-k)*x['pe_oi']
                   for x, k in [(x, x['strike']) for x in chain])
        if loss < min_loss:
            min_loss = loss; max_pain = s
    return max_pain


@app.route('/api/intraday/pcr')
def api_pcr_oi():
    """PCR + OI analysis via Upstox"""
    sym = request.args.get('sym', 'NIFTY').upper().strip()
    if not _upstox_token:
        return jsonify({'error': 'Upstox token not set'}), 503
    try:
        expiry, data = _upstox_get_nearest_expiry(sym)
        if not data:
            return jsonify({'error': f'{sym} ka data nahi mila — Upstox token expire ho gaya hoga. Token refresh karo.'}), 404

        ikey = _get_instrument_key(sym) or _UPSTOX_IDX.get(sym, 'NSE_INDEX|Nifty 50')
        ikey_enc = ikey.replace('|','%7C').replace(' ','%20')
        spot = 0
        try:
            import requests as _rq
            rq = _rq.get(f'https://api.upstox.com/v2/market-quote/quotes?instrument_key={ikey_enc}',
                         headers=_upstox_headers(), timeout=8)
            if rq.status_code == 200:
                qd = rq.json().get('data', {})
                if qd: spot = list(qd.values())[0].get('ohlc', {}).get('close', 0)
        except: pass

        ce_oi = pe_oi = ce_vol = pe_vol = ce_chg = pe_chg = 0
        top_ce = []; top_pe = []

        for item in data:
            ce = item.get('call_options', {}).get('market_data', {})
            pe = item.get('put_options',  {}).get('market_data', {})
            strike = item.get('strike_price', 0)
            c_oi = ce.get('oi', 0) or 0; p_oi = pe.get('oi', 0) or 0
            c_chg = c_oi - (ce.get('prev_oi', 0) or 0)
            p_chg = p_oi - (pe.get('prev_oi', 0) or 0)
            ce_oi += c_oi; pe_oi += p_oi
            ce_vol += ce.get('volume', 0) or 0
            pe_vol += pe.get('volume', 0) or 0
            ce_chg += c_chg; pe_chg += p_chg
            if c_oi > 0: top_ce.append({'strike': strike, 'oi': c_oi, 'chg': round(c_chg)})
            if p_oi > 0: top_pe.append({'strike': strike, 'oi': p_oi, 'chg': round(p_chg)})

        top_ce.sort(key=lambda x: x['oi'], reverse=True)
        top_pe.sort(key=lambda x: x['oi'], reverse=True)
        pcr = round(pe_oi / ce_oi, 3) if ce_oi > 0 else 0

        if pcr > 1.3:   pcr_signal = 'Bullish — Heavy PUT writing (market support)'
        elif pcr > 1.0: pcr_signal = 'Mildly Bullish'
        elif pcr > 0.7: pcr_signal = 'Neutral'
        elif pcr > 0.5: pcr_signal = 'Mildly Bearish'
        else:           pcr_signal = 'Bearish — Heavy CALL writing (market resistance)'

        return jsonify({
            'sym': sym, 'spot': spot, 'expiry': expiry,
            'pcr': pcr, 'pcr_signal': pcr_signal,
            'ce_oi': ce_oi, 'pe_oi': pe_oi,
            'ce_vol': ce_vol, 'pe_vol': pe_vol,
            'ce_chg_oi': ce_chg, 'pe_chg_oi': pe_chg,
            'resistance': top_ce[0]['strike'] if top_ce else None,
            'support':    top_pe[0]['strike'] if top_pe else None,
            'top_ce_strikes': top_ce[:5],
            'top_pe_strikes': top_pe[:5],
        })
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500


# ── Keep-Alive ping endpoint ──────────────────────────────────────────────────
@app.route('/ping')
def ping():
    return 'pong', 200

from events_module import register_events
register_events(app, NSE_SESSION, _login_required, _user_data)

# Server-side price alert checker (market hours me har 30 sec). Band karna ho: env ALERT_WORKER=0
if ALERT_WORKER_ON:
    threading.Thread(target=_alert_worker, daemon=True).start()

# Refresh on first IPO request to keep startup memory low.
_ipo_load_disk()

if __name__=='__main__':
    print("🚀 Stock Analyzer Pro Web — http://localhost:5000")
    app.run(debug=False, host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))
