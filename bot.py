import time, requests, pandas as pd

# ============ CONFIGURATION ============
BOT_TOKEN = "8624878502:AAE3P6Mwl5Y1U_x_2762GBiOOPO0nxwVKPY"
CHAT_ID   = "675699367"
CHECK_INTERVAL_MINUTES = 60          # scan every 5 minutes
MIN_VOLUME_24H = 50_000_000         # 50 million USDT minimum
# ======================================

signal_state = {}   # remembers last matched direction for each symbol

def telegram(msg, retries=3):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    for attempt in range(retries):
        try:
            requests.post(url, data={"chat_id": CHAT_ID, "text": msg, "parse_mode": "HTML", "disable_web_page_preview": False}, timeout=15)
            return
        except Exception as e:
            print(f"Telegram attempt {attempt+1} failed: {e}")
            time.sleep(2)

def get_high_volume_coins():
    """
    Fetch all tickers and keep only USDT pairs with 24h volume >= MIN_VOLUME_24H.
    Returns list of symbols (e.g., ['BTCUSDT','ETHUSDT',...]).
    """
    try:
        r = requests.get("https://api.bitget.com/api/v2/spot/market/tickers", timeout=15)
        r.raise_for_status()
        data = r.json()
        if data.get("code") != "00000":
            return []
    except:
        return []

    filtered = []
    for t in data.get("data", []):
        sym = t.get("symbol", "")
        if not sym.endswith("USDT"):
            continue
        try:
            vol = float(t.get("usdtVolume", 0))
        except:
            vol = 0.0
        if vol >= MIN_VOLUME_24H:
            filtered.append(sym)
    return filtered

def get_candles(symbol, granularity, limit=200):
    url = f"https://api.bitget.com/api/v2/spot/market/candles?symbol={symbol}&granularity={granularity}&limit={limit}"
    try:
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        data = r.json()
        if data.get("code") != "00000" or not data["data"]:
            return None
    except:
        return None
    cols = ["timestamp", "open", "high", "low", "close", "base_vol", "usdt_vol", "quote_vol"]
    df = pd.DataFrame(data["data"], columns=cols)
    df["close"] = pd.to_numeric(df["close"])
    df["timestamp"] = pd.to_datetime(df["timestamp"].astype(int), unit="ms")
    return df.sort_values("timestamp")

def calculate_macd(df, fast, slow, signal):
    ema_fast = df["close"].ewm(span=fast, adjust=False).mean()
    ema_slow = df["close"].ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    return macd_line, signal_line

def get_crossover(macd_line, signal_line):
    """Return 'BULLISH', 'BEARISH', or None for latest completed candle."""
    if len(macd_line) < 2:
        return None
    prev_m = macd_line.iloc[-2]
    last_m = macd_line.iloc[-1]
    prev_s = signal_line.iloc[-2]
    last_s = signal_line.iloc[-1]
    if pd.isna(prev_m) or pd.isna(last_m) or pd.isna(prev_s) or pd.isna(last_s):
        return None
    if prev_m < prev_s and last_m > last_s:
        return "BULLISH"
    elif prev_m > prev_s and last_m < last_s:
        return "BEARISH"
    return None

def build_tradingview_url(symbol):
    base = symbol.replace("USDT", "")
    return f"https://www.tradingview.com/chart/?symbol=BITGET:{base}USDT"

def scan():
    global signal_state
    print("--- New scan ---")
    coins = get_high_volume_coins()
    if not coins:
        print("No high-volume coins fetched.")
        return
    print(f"Tracking {len(coins)} high‑volume pairs (≥{MIN_VOLUME_24H//1_000_000}M USDT)")

    for sym in coins:
        time.sleep(0.25)

        # Daily (6/13/3)
        df_daily = get_candles(sym, "1day")
        if df_daily is None or len(df_daily) < 30:
            continue
        macd_d, sig_d = calculate_macd(df_daily, fast=6, slow=13, signal=3)
        daily_cross = get_crossover(macd_d, sig_d)
        if daily_cross is None:
            continue

        # 4H (12/26/9)
        df_4h = get_candles(sym, "4h")
        if df_4h is None or len(df_4h) < 30:
            continue
        macd_4, sig_4 = calculate_macd(df_4h, fast=12, slow=26, signal=9)
        h4_cross = get_crossover(macd_4, sig_4)
        if h4_cross is None:
            continue

        # Both must match
        if daily_cross == h4_cross:
            if signal_state.get(sym) != daily_cross:
                emoji = "🟢" if daily_cross == "BULLISH" else "🔴"
                tv_link = build_tradingview_url(sym)
                msg = (
                    f"{emoji} <b>MACD MATCH — {daily_cross}</b>\n"
                    f"📈 Pair: <code>{sym}</code>\n"
                    f"🕒 Daily (6/13/3) + 4H (12/26/9) agree\n"
                    f"💰 24h Vol ≥ {MIN_VOLUME_24H//1_000_000}M USDT\n"
                    f"🔗 <a href='{tv_link}'>Open TradingView Chart</a>"
                )
                telegram(msg)
                signal_state[sym] = daily_cross
                time.sleep(0.05)

    print(f"Scan done. Next in {CHECK_INTERVAL_MINUTES} min.")

# ---------- main loop ----------
print(f"Bot starting... (≥{MIN_VOLUME_24H//1_000_000}M vol, D=6/13/3, 4H=12/26/9, every {CHECK_INTERVAL_MINUTES} min)")
telegram(f"✅ Bot online. Scanning high‑volume coins (≥{MIN_VOLUME_24H//1_000_000}M USDT) for dual MACD matches.")
while True:
    try:
        scan()
    except Exception as e:
        print(f"Error in scan: {e}")
    time.sleep(CHECK_INTERVAL_MINUTES * 60)