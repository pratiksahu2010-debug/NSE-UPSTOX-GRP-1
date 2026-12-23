from __future__ import annotations

from datetime import time
from urllib.parse import parse_qs, urlsplit

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


# Curated liquid NSE F&O stock universe. The daily NSE/Upstox instrument master
# remains authoritative: symbols without a current cash instrument and active
# futures underlying are rejected by the resolver at startup.
DEFAULT_WATCHLIST_SYMBOLS = (
    "RELIANCE", "HDFCBANK", "ICICIBANK", "SBIN", "INFY", "TCS", "AXISBANK", "KOTAKBANK", "INDUSINDBK", "BAJFINANCE", "BAJAJFINSV", "SHRIRAMFIN", "CHOLAFIN", "MUTHOOTFIN", "PFC", "RECLTD", "BHARTIARTL", "LT", "ADANIENT", "ADANIPORTS", "ADANIPOWER", "NTPC", "POWERGRID", "ONGC", "COALINDIA", "ITC", "HINDUNILVR", "NESTLEIND", "BRITANNIA", "TATACONSUM", "TITAN", "TRENT", "ASIANPAINT", "ULTRACEMCO", "GRASIM", "MARUTI", "M&M", "TMPV", "BAJAJ-AUTO", "EICHERMOT", "HEROMOTOCO", "TVSMOTOR", "ASHOKLEY", "SUNPHARMA", "DRREDDY", "CIPLA", "DIVISLAB", "APOLLOHOSP", "TATASTEEL", "JSWSTEEL", "HINDALCO", "VEDL", "JINDALSTEL", "BEL", "HAL", "BHEL", "SIEMENS", "ABB", "POLYCAB", "WIPRO", "TECHM", "HCLTECH", "LTM", "PERSISTENT", "CUMMINSIND", "AMBUJACEM", "COCHINSHIP", "BHARATFORG", "DLF", "GODREJCP"
)


# Broader eligible F&O candidate pool; the daily instrument master validates it.
DYNAMIC_MOMENTUM_CANDIDATES = (
    "AARTIIND", "ABCAPITAL", "APLAPOLLO", "AUBANK", "AUROPHARMA", "BALKRISIND", "BANDHANBNK", "BANKBARODA", "BIOCON", "CANBK", "CANFINHOME", "CROMPTON", "DABUR", "DEEPAKNTR", "FEDERALBNK", "GAIL", "GLENMARK", "GRANULES", "IDFCFIRSTB", "IEX", "INDHOTEL", "INDUSTOWER", "IOC", "IRCTC", "JUBLFOOD", "LUPIN", "MANKIND", "MARICO", "MAXHEALTH", "MCX", "MFSL", "NATIONALUM", "NMDC", "OBEROIRLTY", "OFSS", "PETRONET", "PIIND", "PNB", "RBLBANK", "SAIL", "SBICARD", "SRF", "TATACOMM", "TORNTPHARM", "TORNTPOWER", "TV18BRDCST", "UNIONBANK", "UPL", "VOLTAS", "ZEEL", "ZYDUSLIFE", "PVRINOX", "ESCORTS", "MANAPPURAM", "LICHSGFIN", "RAMCOCEM", "SYNGENE", "PAGEIND", "CONCOR", "METROPOLIS"
)

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    database_url: str = ""
    upstox_access_token: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    watchlist_symbols: str = ",".join(DEFAULT_WATCHLIST_SYMBOLS)
    signal_only: bool = True
    orders_enabled: bool = False
    timezone: str = "Asia/Kolkata"
    min_score: int = Field(default=65, ge=65, le=95)
    enable_momentum: bool = True
    enable_vwap_pullback: bool = True
    entry_cutoff: time = time(15, 0)
    min_room_r: float = Field(default=1.5, ge=1.0, le=3.0)
    max_signals_per_symbol_per_day: int = Field(default=3, ge=1, le=20)
    benchmark_key: str = "NSE_INDEX|Nifty 50"
    feed_stale_seconds: int = Field(default=90, ge=30, le=600)
    signal_max_age_seconds: int = Field(default=120, ge=30, le=280)
    cooldown_minutes: int = Field(default=30, ge=5, le=240)
    max_symbols: int = Field(default=100, ge=1, le=200)
    dynamic_universe_enabled: bool = True
    dynamic_symbol_count: int = Field(default=30, ge=0, le=60)

    @property
    def symbols(self) -> list[str]:
        return sorted({
            symbol.strip().upper()
            for symbol in self.watchlist_symbols.split(",")
            if symbol.strip()
        })[: self.max_symbols]

    @property
    def dynamic_candidate_symbols(self) -> list[str]:
        if not self.dynamic_universe_enabled or self.dynamic_symbol_count == 0:
            return []
        core = set(self.symbols)
        return [s for s in DYNAMIC_MOMENTUM_CANDIDATES if s not in core]

    def validate_runtime(self) -> None:
        if self.orders_enabled or not self.signal_only:
            raise RuntimeError(
                "Safety lock: this application is signal-only; orders must remain disabled."
            )
        if not (self.enable_momentum or self.enable_vwap_pullback):
            raise RuntimeError("At least one Group 1 engine must be enabled.")

        if self.app_env.strip().lower() != "production":
            return

        required = {
            "DATABASE_URL": self.database_url,
            "UPSTOX_ACCESS_TOKEN": self.upstox_access_token,
            "TELEGRAM_BOT_TOKEN": self.telegram_bot_token,
            "TELEGRAM_CHAT_ID": self.telegram_chat_id,
            "WATCHLIST_SYMBOLS": ",".join(self.symbols),
        }
        missing = [name for name, value in required.items() if not value.strip()]
        if missing:
            raise RuntimeError(
                "Production startup blocked; missing required settings: "
                + ", ".join(missing)
            )

        query = parse_qs(urlsplit(self.database_url).query)
        sslmode = (query.get("sslmode") or [""])[0].lower()
        if sslmode not in {"require", "verify-ca", "verify-full"}:
            raise RuntimeError(
                "Production DATABASE_URL must specify sslmode=require or stronger."
            )


settings = Settings()
settings.validate_runtime()
