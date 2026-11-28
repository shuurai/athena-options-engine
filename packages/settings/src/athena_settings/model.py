"""Settings payload. Secrets stay in the environment, not in this document."""

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Privilege = Literal["all_orders", "opens_only", "auto_within_risk", "paper_only"]
GlobalCurrency = Literal["HKD", "USD", "AUD", "CNY", "JPY", "CAD", "EUR"]
RiskProfile = Literal["defensive", "standard", "income", "harvest", "aggressive", "test", "paper", "custom"]
# S0d: the market override is the only per-symbol setting that survives the
# retired tactic flags (booklet 16 §16.7 R2).
Market = Literal["us", "hk", "ca", "de"]


class RiskLimits(BaseModel):
    profile: RiskProfile
    max_symbol_pct_nav: int
    cash_reserve_pct: int
    daily_loss_halt_pct: int
    max_contracts_per_symbol: int
    max_position_per_symbol: int = 0
    min_rv_pctl_new_short: int
    min_dte_new: int
    max_short_opt_margin_pct: int
    earnings_blackout_days: int
    max_orders_per_day: int = 10
    margin_rate: int = 20
    strict_conflict: bool = False
    max_bucket_pct_nav: int = 35
    max_assign_pct_nav: int = 40
    min_cash_after_assign_pct: int = 10
    assign_delta: float = 0.30
    otm_floor_pct: int = 3
    otm_ceiling_pct: int = 40
    rv_band_high_pct: int = 45
    rv_band_mid_pct: int = 25
    wing_z: float = 0.5
    max_spread_pct: int = 20


class IBSlots(BaseModel):
    """Hong Kong clock. Athena holds the HK cash sessions and the US cash session.

    US regular hours are 21:30–04:00 while the US is on daylight time.
    From Monday 2 Nov 2026 that same stored leg is read as 22:30–05:00.
    The morning half belongs to the previous evening, including Saturday.
    """

    athena_slots: str = "HKT 09:30-12:00, 13:00-16:00, 21:30-04:00"
    mobile_slots: str = "HKT 19:00-21:30"
    gateway_host: str = "127.0.0.1"
    gateway_port: int = 4001
    client_id: int = 1
    concurrent_subscriptions: int = 2


class NewsSettings(BaseModel):
    """Information-lens intake switches. S0d: the strategy wash knobs are gone."""

    yahoo: bool = True
    finviz: bool = True
    fed_calendar: bool = True
    msn: bool = False
    manual_forward: bool = True
    poll_seconds: int = 60


ProviderName = Literal["DSH", "DEEPSEEK", "OPENROUTER", "CLAUDE", "KIMI"]

# OpenRouter ids for the ten most-used text models in the week ending 9 Oct 2026.
OPENROUTER_MODELS = (
    "deepseek/deepseek-v4.1-flash",
    "stealth/space-bunny-alpha",
    "z-ai/glm-5.3-flash",
    "xiaomi/mimo-v2.6-flash",
    "tencent/hy4-preview",
    "openai/gpt-6-luna",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "deepseek/deepseek-v4-flash-0731",
    "anthropic/claude-opus-5.5",
    "z-ai/glm-5.3",
)
DEEPSEEK_MODELS = ("deepseek-flash", "deepseek-v4-pro")
CLAUDE_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5")
KIMI_MODELS = ("kimi-k2.6", "kimi-k3", "kimi-k2.7-code")
MODELS: dict[str, tuple[str, ...]] = {
    "DSH": DEEPSEEK_MODELS,
    "DEEPSEEK": DEEPSEEK_MODELS,
    "OPENROUTER": OPENROUTER_MODELS,
    "CLAUDE": CLAUDE_MODELS,
    "KIMI": KIMI_MODELS,
}
CREDENTIAL_ENV = {
    "DEEPSEEK": "DEEPSEEK_TOKEN",
    "OPENROUTER": "OPENROUTER_API_KEY",
    "CLAUDE": "ANTHROPIC_API_KEY",
    "KIMI": "MOONSHOT_API_KEY",
}
CREDENTIAL_FIELD = {
    "DEEPSEEK": "deepseek_token",
    "OPENROUTER": "openrouter_token",
    "CLAUDE": "claude_token",
    "KIMI": "kimi_token",
}


def normalize_provider(value: object) -> str:
    """DIRECT is the old DeepSeek name. KIMI API is the label shown in Settings."""
    text = str(value or "DSH").strip().upper()
    if text == "DIRECT":
        return "DEEPSEEK"
    if text in {"KIMI API", "KIMI"}:
        return "KIMI"
    return text


class AISettings(BaseModel):
    provider: ProviderName = "DSH"
    model: str = "deepseek-flash"
    base_url: str = "http://127.0.0.1:8787"
    deepseek_token: str | None = None
    openrouter_token: str | None = None
    claude_token: str | None = None
    kimi_token: str | None = None

    @field_validator("provider", mode="before")
    @classmethod
    def _provider(cls, value: object) -> str:
        return normalize_provider(value)


class ITickSettings(BaseModel):
    base_url: str = "https://api.itick.org"
    api_key: str | None = None


# S0d: the retired prediction config (/prediction route) and the retired
# take-profit / trim advisor config are gone. The D110 guidance basket survives
# as the top-level `guidance_symbols` field (GUIDANCE_BASKET below).


class AccountEntry(BaseModel):
    """A configured id. It is not the Gateway session until the environment lists it."""

    account_id: str
    label: str = ""


class AccountSwitches(BaseModel):
    """None inherits the default: on for the session account, off for any other id."""

    sync: bool | None = None
    trading: bool | None = None


class AgentPrompt(BaseModel):
    """Standing instruction plus the per-run template.

    reasoning None means the standing default: on for the consolidator, off for the rest.
    """

    system: str
    execution: str
    reasoning: bool | None = None


class DeveloperSettings(BaseModel):
    """None means no key. The console can reveal the stored value."""

    api_key: str | None = None


class NotifySettings(BaseModel):
    """How long an unapproved draft stays open. The control link uses the same window.

    A None secret inherits the environment. An empty string overrides it.
    """

    draft_ttl_minutes: int = 60
    bot_token: str | None = None
    bot_username: str | None = None
    telegram_user_ids: str | None = None


# S0d: the wheel / options tactic-knob settings are gone. RiskLimits stays
# as the retained account risk-control surface (booklet 16 §16.7 R3).

SIM_SYMBOLS = ["NVDA", "MSFT", "NOK", "AAPL", "IGV", "NIO", "AMZN", "AVGO"]

# D110 (2026-11-24): six independent risk-on axes. dir_conf is P(r>0) per
# symbol, so hedge / inverse ETFs must not be averaged in here. S0d relocates
# this basket out of the retired advisor config (booklet 16 §16.7 R2/R5).
GUIDANCE_BASKET = ("SPY", "QQQ", "IWM", "EEM", "SMH", "NVDA")

# D111: read-only market-data instruments. Never merge these into the tradable
# watchlist: that list also drives option chains, agents, and drafts (D92).
DATA_SYMBOLS_SEED = ("VIX", "VIX9D", "VIX3M", "VIX1Y")

# The paper universe, used by Seed defaults. Names already in the pool stay.
UNIVERSE_SEED = (
    "NVDA", "QCOM", "T", "700", "1810", "MRVL", "NOK", "DRAM", "AAPL", "ORCL",
    "INTC", "SMH", "GLD", "GOOGL", "AMZN", "SKHY", "GLW", "NIO", "992", "MSFT",
    "SPCX", "AVGO", "ROKU", "AMD", "CNXC", "RDW", "RARE", "IGV", "BABA", "META",
    "TSLA", "SPY", "QQQ", "9988", "9888", "KULR", "MRAM",
    # D110: guidance-basket names that the seed can now price.
    "IWM", "EEM",
)


class TriggerLine(BaseModel):
    """Operator price line (R5 / D85). Stored inside settings_versions.payload.

    ``level`` stays a plain finite number so the jsonb row is serialisable;
    comparisons go through ``Decimal(str(level))`` in guardian_trigger.
    """

    symbol: str
    op: Literal["<", ">"]
    level: float

    @field_validator("symbol", mode="before")
    @classmethod
    def _symbol(cls, value: object) -> str:
        text = str(value or "").strip().upper()
        if not text or len(text) > 12 or text.startswith(".") or text.endswith(".") or ".." in text:
            raise ValueError("Use a ticker such as NVDA or 700.")
        if any(char != "." and not char.isalnum() for char in text):
            raise ValueError("Use a ticker such as NVDA or 700.")
        return text

    @field_validator("level")
    @classmethod
    def _level(cls, value: float) -> float:
        if not math.isfinite(value) or value <= 0:
            raise ValueError("Level must be a positive number.")
        return value


class SettingsPayload(BaseModel):
    """Stored jsonb in ``settings_versions.payload``.

    S0d payload migration contract (booklet 16 §16.7 R1): old rows carry
    retired sections (``strategy`` / ``prediction`` / ``advisor`` /
    ``tactic_flags`` / news wash knobs). ``extra="ignore"`` lets them load;
    the next save drops them because ``model_dump()`` emits declared fields
    only. The before-validator folds the three retained values out of those
    legacy sections on read. No SQL migration, no backfill, no table change.
    """

    model_config = ConfigDict(extra="ignore")

    privilege: Privilege = "all_orders"
    global_currency: GlobalCurrency = "HKD"
    risk: RiskLimits
    ib: IBSlots = Field(default_factory=IBSlots)
    news: NewsSettings = Field(default_factory=NewsSettings)
    ai: AISettings = Field(default_factory=AISettings)
    itick: ITickSettings = Field(default_factory=ITickSettings)
    notify: NotifySettings = Field(default_factory=NotifySettings)
    developer: DeveloperSettings = Field(default_factory=DeveloperSettings)
    watchlist: list[str] = Field(default_factory=lambda: ["NVDA", "QCOM", "T"])
    data_symbols: list[str] = Field(default_factory=lambda: list(DATA_SYMBOLS_SEED))
    blocked_symbols: list[str] = Field(default_factory=list)
    symbol_markets: dict[str, Market] = Field(default_factory=dict)
    guidance_symbols: list[str] = Field(default_factory=lambda: list(GUIDANCE_BASKET))
    agents: dict[str, AgentPrompt] = Field(default_factory=dict)
    extra_accounts: list[AccountEntry] = Field(default_factory=list)
    account_controls: dict[str, AccountSwitches] = Field(default_factory=dict)
    retain_local_days: int = 14
    cycle_minutes: int = 5
    sim_symbols: list[str] = Field(default_factory=lambda: list(SIM_SYMBOLS))
    trigger_lines: list[TriggerLine] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_payload(cls, data):
        """Read-time, one-way migration of retired strategy sections.

        Old rows stored the risk wing on ``strategy``, the per-symbol market on
        ``tactic_flags[*].market`` and the D110 basket on
        ``advisor.guidance_symbols``. Nothing here writes to the database;
        a row is rewritten only when an operator saves it.
        """
        if not isinstance(data, dict):
            return data
        data = dict(data)
        risk = data.get("risk")
        strategy = data.get("strategy") if isinstance(data.get("strategy"), dict) else {}
        if isinstance(risk, dict):
            risk = dict(risk)
            for key in ("otm_floor_pct", "otm_ceiling_pct"):
                if key not in risk and key in strategy:
                    risk[key] = strategy[key]
            data["risk"] = risk
        markets = data.get("symbol_markets")
        markets = dict(markets) if isinstance(markets, dict) else {}
        flags = data.get("tactic_flags")
        if isinstance(flags, dict):
            for symbol, row in flags.items():
                key = str(symbol).upper()
                if key in markets:
                    continue
                market = row.get("market") if isinstance(row, dict) else getattr(row, "market", None)
                if market in ("us", "hk", "ca", "de"):
                    markets[key] = market
        if markets:
            data["symbol_markets"] = markets
        if not isinstance(data.get("guidance_symbols"), list):
            advisor = data.get("advisor")
            if isinstance(advisor, dict) and isinstance(advisor.get("guidance_symbols"), list):
                data["guidance_symbols"] = list(advisor["guidance_symbols"])
        return data


def enabled_watchlist(settings: SettingsPayload) -> list[str]:
    """Names this account still screens. A blocked name stays in the stored pool."""
    blocked = {item.upper() for item in settings.blocked_symbols}
    return [symbol for symbol in settings.watchlist if symbol.upper() not in blocked]


def cycle_book(settings: SettingsPayload) -> SettingsPayload:
    """A cycle copy whose watchlist is only the enabled names. The original stays stored."""
    names = enabled_watchlist(settings)
    if list(settings.watchlist) == names:
        return settings
    return settings.model_copy(update={"watchlist": names})


def open_symbols(settings: SettingsPayload, names: list[str]) -> list[str]:
    """Drop names this account has disabled. Other names in the list stay."""
    blocked = {item.upper() for item in settings.blocked_symbols}
    return [name for name in names if name.upper() not in blocked]


def standard_payload() -> SettingsPayload:
    """Standard profile from Risk control. Privilege stays all_orders."""
    return SettingsPayload(
        privilege="all_orders",
        risk=RiskLimits(
            profile="standard",
            max_symbol_pct_nav=20,
            cash_reserve_pct=30,
            daily_loss_halt_pct=5,
            max_contracts_per_symbol=3,
            min_rv_pctl_new_short=50,
            min_dte_new=7,
            max_short_opt_margin_pct=50,
            earnings_blackout_days=7,
        ),
    )


def paper_payload() -> SettingsPayload:
    """Acceptance profile. It does not replace the live book until someone selects it."""
    base = standard_payload()
    return base.model_copy(
        update={
            "risk": RiskLimits(
                profile="paper",
                max_symbol_pct_nav=25,
                cash_reserve_pct=20,
                daily_loss_halt_pct=8,
                max_contracts_per_symbol=5,
                max_position_per_symbol=20000,
                min_rv_pctl_new_short=40,
                min_dte_new=21,
                max_short_opt_margin_pct=35,
                earnings_blackout_days=7,
                max_orders_per_day=6,
            )
        }
    )
