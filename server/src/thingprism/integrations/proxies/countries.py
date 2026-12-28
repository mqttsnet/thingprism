"""Language and time zone of a country, for windows that should match the place a proxy exits.

The language is the one most people there use on their computers, as a BCP 47 tag; it is a default
that the user can change. The time zone normally comes with the exit check; the table of the time
zone database only helps out for countries with a single zone.
"""

import importlib.resources
import zoneinfo
from functools import cache

# fmt: off
LANGUAGES: dict[str, str] = {
    # Asia and the Pacific
    "AF": "fa-AF", "AM": "hy-AM", "AU": "en-AU", "AZ": "az-AZ", "BD": "bn-BD", "BN": "ms-BN",
    "BT": "dz-BT", "CN": "zh-CN", "FJ": "en-FJ", "GE": "ka-GE", "GU": "en-GU", "HK": "zh-HK",
    "ID": "id-ID", "IN": "en-IN", "JP": "ja-JP", "KG": "ky-KG", "KH": "km-KH", "KR": "ko-KR",
    "KZ": "ru-KZ", "LA": "lo-LA", "LK": "si-LK", "MM": "my-MM", "MN": "mn-MN", "MO": "zh-MO",
    "MV": "dv-MV", "MY": "ms-MY", "NC": "fr-NC", "NP": "ne-NP", "NZ": "en-NZ", "PG": "en-PG",
    "PH": "en-PH", "PK": "ur-PK", "SG": "en-SG", "TH": "th-TH", "TJ": "tg-TJ", "TL": "pt-TL",
    "TM": "tk-TM", "TW": "zh-TW", "UZ": "uz-UZ", "VN": "vi-VN", "WS": "en-WS",
    # Middle East
    "AE": "ar-AE", "BH": "ar-BH", "CY": "el-CY", "IL": "he-IL", "IQ": "ar-IQ", "IR": "fa-IR",
    "JO": "ar-JO", "KW": "ar-KW", "LB": "ar-LB", "OM": "ar-OM", "PS": "ar-PS", "QA": "ar-QA",
    "SA": "ar-SA", "SY": "ar-SY", "TR": "tr-TR", "YE": "ar-YE",
    # Europe
    "AD": "ca-AD", "AL": "sq-AL", "AT": "de-AT", "BA": "bs-BA", "BE": "nl-BE", "BG": "bg-BG",
    "BY": "ru-BY", "CH": "de-CH", "CZ": "cs-CZ", "DE": "de-DE", "DK": "da-DK", "EE": "et-EE",
    "ES": "es-ES", "FI": "fi-FI", "FO": "fo-FO", "FR": "fr-FR", "GB": "en-GB", "GG": "en-GG",
    "GI": "en-GI", "GR": "el-GR", "HR": "hr-HR", "HU": "hu-HU", "IE": "en-IE", "IM": "en-IM",
    "IS": "is-IS", "IT": "it-IT", "JE": "en-JE", "LI": "de-LI", "LT": "lt-LT", "LU": "fr-LU",
    "LV": "lv-LV", "MC": "fr-MC", "MD": "ro-MD", "ME": "sr-ME", "MK": "mk-MK", "MT": "en-MT",
    "NL": "nl-NL", "NO": "nb-NO", "PL": "pl-PL", "PT": "pt-PT", "RO": "ro-RO", "RS": "sr-RS",
    "RU": "ru-RU", "SE": "sv-SE", "SI": "sl-SI", "SK": "sk-SK", "SM": "it-SM", "UA": "uk-UA",
    "VA": "it-VA", "XK": "sq-XK",
    # Americas
    "AG": "en-AG", "AR": "es-AR", "AW": "nl-AW", "BB": "en-BB", "BM": "en-BM", "BO": "es-BO",
    "BR": "pt-BR", "BS": "en-BS", "BZ": "en-BZ", "CA": "en-CA", "CL": "es-CL", "CO": "es-CO",
    "CR": "es-CR", "CU": "es-CU", "CW": "nl-CW", "DM": "en-DM", "DO": "es-DO", "EC": "es-EC",
    "GD": "en-GD", "GF": "fr-GF", "GL": "da-GL", "GP": "fr-GP", "GT": "es-GT", "GY": "en-GY",
    "HN": "es-HN", "HT": "fr-HT", "JM": "en-JM", "KN": "en-KN", "KY": "en-KY", "LC": "en-LC",
    "MQ": "fr-MQ", "MX": "es-MX", "NI": "es-NI", "PA": "es-PA", "PE": "es-PE", "PR": "es-PR",
    "PY": "es-PY", "SR": "nl-SR", "SV": "es-SV", "TC": "en-TC", "TT": "en-TT", "US": "en-US",
    "UY": "es-UY", "VC": "en-VC", "VE": "es-VE", "VG": "en-VG", "VI": "en-VI",
    # Africa
    "AO": "pt-AO", "BF": "fr-BF", "BI": "fr-BI", "BJ": "fr-BJ", "BW": "en-BW", "CD": "fr-CD",
    "CF": "fr-CF", "CG": "fr-CG", "CI": "fr-CI", "CM": "fr-CM", "CV": "pt-CV", "DJ": "fr-DJ",
    "DZ": "ar-DZ", "EG": "ar-EG", "ER": "ti-ER", "ET": "am-ET", "GA": "fr-GA", "GH": "en-GH",
    "GM": "en-GM", "GN": "fr-GN", "GQ": "es-GQ", "GW": "pt-GW", "KE": "en-KE", "KM": "fr-KM",
    "LR": "en-LR", "LS": "en-LS", "LY": "ar-LY", "MA": "fr-MA", "MG": "fr-MG", "ML": "fr-ML",
    "MR": "ar-MR", "MU": "en-MU", "MW": "en-MW", "MZ": "pt-MZ", "NA": "en-NA", "NE": "fr-NE",
    "NG": "en-NG", "RE": "fr-RE", "RW": "en-RW", "SC": "en-SC", "SD": "ar-SD", "SL": "en-SL",
    "SN": "fr-SN", "SO": "so-SO", "SS": "en-SS", "ST": "pt-ST", "SZ": "en-SZ", "TD": "fr-TD",
    "TG": "fr-TG", "TN": "fr-TN", "TZ": "sw-TZ", "UG": "en-UG", "ZA": "en-ZA", "ZM": "en-ZM",
    "ZW": "en-ZW",
}
# fmt: on


def language_of(country: str | None) -> str | None:
    """The usual language of a country (ISO 3166 code), or ``None`` when it is not known."""
    return LANGUAGES.get((country or "").upper())


def zone_of(country: str | None, reported: str | None = None) -> str | None:
    """An IANA time zone: the reported one when it exists, else the country's only one."""
    if reported and is_zone(reported):
        return reported
    zones = _zones().get((country or "").upper(), ())
    return zones[0] if len(zones) == 1 else None


def is_zone(name: str) -> bool:
    return name in zoneinfo.available_timezones()


@cache
def _zones() -> dict[str, tuple[str, ...]]:
    """Time zones by country, from ``zone.tab`` of the time zone database."""
    table = importlib.resources.files("tzdata") / "zoneinfo" / "zone.tab"
    zones: dict[str, tuple[str, ...]] = {}
    for line in table.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            country, _, zone = line.split("\t")[:3]
            zones[country] = (*zones.get(country, ()), zone)
    return zones
