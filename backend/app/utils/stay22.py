"""
Stay22 Allez deep links and map embeds.

Docs: https://dev.stay22.com/docs/allez/parameters
      https://dev.stay22.com/docs/maps/parameters

Builds affiliate URLs that send the user to the best OTA (``/allez/roam``) or
show a live map, with the hotel and the user's search pre-filled, attributed
to our AID.
"""
import math
from datetime import date
from typing import Any, Dict, Optional
from urllib.parse import urlencode

from app.config import settings
from app.schemas.recommendation import SearchParameters

ALLEZ_BASE_URL = "https://www.stay22.com/allez"
MAP_EMBED_URL = "https://www.stay22.com/embed/gm"


def _valid_date_range(check_in: Optional[str], check_out: Optional[str]) -> bool:
    """Stay22 needs both dates, ISO formatted, not in the past, checkout > checkin."""
    if not check_in or not check_out:
        return False
    try:
        ci = date.fromisoformat(check_in)
        co = date.fromisoformat(check_out)
    except ValueError:
        return False
    return date.today() <= ci < co


def _join_unique(parts) -> str:
    """Join non-empty parts with ", ", skipping case-insensitive repeats."""
    seen, out = set(), []
    for part in parts:
        if part and part.lower() not in seen:
            seen.add(part.lower())
            out.append(part)
    return ", ".join(out)


def build_stay22_link(
    hotel: Dict[str, Any],
    params: SearchParameters,
    campaign: Optional[str] = None,
) -> Optional[str]:
    """
    Return a Stay22 Allez link for ``hotel``, or None if no AID is configured.

    ``aid`` is placed first in the query string, as Stay22 recommends.
    """
    aid = settings.stay22_aid.strip()
    if not aid:
        return None

    query: Dict[str, Any] = {"aid": aid}

    if hotel.get("name"):
        query["hotelname"] = hotel["name"]

    # Stay22 fuzzy-matches hotelname within this address, so be as specific as
    # we can: "area, city, country"; fall back to the searched location.
    parts = [hotel.get("area"), hotel.get("city"), hotel.get("country")]
    if not (hotel.get("city") or hotel.get("country")):
        parts.append(params.location)
    address = _join_unique(parts)
    if address:
        query["address"] = address

    if _valid_date_range(params.check_in, params.check_out):
        query["checkin"] = params.check_in
        query["checkout"] = params.check_out

    if params.adults:
        query["adults"] = params.adults
    if params.children:
        query["children"] = params.children

    currency = hotel.get("currency") or params.currency
    if currency:
        query["currency"] = currency

    campaign = campaign or settings.stay22_campaign
    if campaign:
        query["campaign"] = campaign

    provider = settings.stay22_provider or "roam"
    return f"{ALLEZ_BASE_URL}/{provider}?{urlencode(query)}"


def build_stay22_map_url(
    params: SearchParameters,
    campaign: Optional[str] = None,
) -> Optional[str]:
    """
    Return a Stay22 map embed URL for the searched destination, or None if
    there is no AID or no location to centre the map on.

    Docs: https://dev.stay22.com/docs/maps/parameters
    """
    aid = settings.stay22_aid.strip()
    if not aid or not params.location:
        return None

    query: Dict[str, Any] = {
        "aid": aid,
        "address": params.location,
        "zoom": 13,  # city-level; Stay22 default (16) is street-level
        "maincolor": "ff6b6b",  # site accent (--accent-orange)
        "campaign": campaign or settings.stay22_map_campaign,
    }

    if _valid_date_range(params.check_in, params.check_out):
        query["checkin"] = params.check_in
        query["checkout"] = params.check_out

    if params.adults:
        query["adults"] = params.adults
    if params.children:
        query["children"] = params.children
    if params.rooms and params.rooms > 1:
        query["rooms"] = params.rooms

    # The map's price filter is a nightly amount in USD whatever the display
    # currency (checked in Stay22's map script), hence budget_max_usd.
    budget = params.budget_max_usd
    if budget and math.isfinite(budget) and budget >= 1:
        query["max"] = round(budget)
    if params.currency:
        query["currency"] = params.currency
    if params.property_type == "hotel":
        query["showhotels"] = "true"  # hide rentals

    return f"{MAP_EMBED_URL}?{urlencode(query)}"
