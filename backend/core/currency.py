"""How many minor units one major unit of a currency has (ISO 4217)."""

from __future__ import annotations

MICRO = 1_000_000

_ZERO_DECIMAL: frozenset[str] = frozenset(
    "BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX VND VUV XAF XOF XPF".split()
)
_THREE_DECIMAL: frozenset[str] = frozenset("BHD IQD JOD KWD LYD OMR TND".split())
_TWO_DECIMAL: frozenset[str] = frozenset(
    """AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BMD BND BOB BRL BSD BTN BWP BYN
    BZD CAD CDF CHF CNY COP CRC CUP CVE CZK DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP
    GMD GTQ GYD HKD HNL HTG HUF IDR ILS INR IRR JMD KES KGS KHR KPW KYD KZT LAK LBP LKR LRD LSL
    MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD PAB PEN PGK
    PHP PKR PLN QAR RON RSD RUB SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB
    TJS TMT TOP TRY TTD TWD TZS UAH USD UYU UZS VED VES WST XCD XCG YER ZAR ZMW ZWG""".split()
)
KNOWN_CURRENCIES: frozenset[str] = _TWO_DECIMAL | _ZERO_DECIMAL | _THREE_DECIMAL


def minor_units_per_major(currency: str) -> int:
    """Return minor units per major currency unit per ISO 4217 (1, 100, or 1000)."""
    norm = currency.strip().upper()
    if norm in _ZERO_DECIMAL:
        return 1
    if norm in _THREE_DECIMAL:
        return 1000
    return 100


def micro_per_minor(currency: str) -> int:
    """Millionths of a major unit in one minor unit: 10,000 for INR, 1,000,000 for JPY."""
    return MICRO // minor_units_per_major(currency)


def require_currency(currency: str) -> str:
    """The normalized code, or a ``ValueError`` when it is not a currency in use."""
    norm = currency.strip().upper()
    if norm not in KNOWN_CURRENCIES:
        raise ValueError(f"unknown currency code: {currency[:12]!r}")
    return norm
