"""
ChatGPT service: extracts search parameters from the user's request and
recommends real hotels for it (booking happens via Stay22 links, so the model
never quotes prices).
"""
import json
import logging
from datetime import date
from typing import Dict, List, Any, Optional
from openai import OpenAI
from app.config import settings
from app.schemas.recommendation import (
    ChatGPTParameterExtractionResponse,
    SearchParameters,
)

logger = logging.getLogger(__name__)

# Older model families take `temperature` + `max_tokens`. Everything newer
# (o-series, gpt-5+, gpt-6.1-terra) is a reasoning model: it rejects those and
# takes `max_completion_tokens` + `reasoning_effort` instead.
_CLASSIC_MODEL_PREFIXES = ("gpt-4", "gpt-3.5")
# Reasoning tokens count against max_completion_tokens; leave room for them so
# the answer isn't cut off (we only pay for tokens actually used).
_REASONING_TOKEN_BUDGET = 4000


def _is_reasoning_model(model: str) -> bool:
    return not model.lower().startswith(_CLASSIC_MODEL_PREFIXES)


class ChatGPTService:
    """Service for interacting with ChatGPT API"""
    
    def __init__(self):
        self.api_key = settings.openai_api_key
        self.model = settings.openai_model
        if self.api_key:
            # Fail a slow call fast (then fall back) instead of hanging the
            # search; two calls stay under the gateway's 120s timeout.
            self.client = OpenAI(api_key=self.api_key, timeout=30.0, max_retries=1)
        else:
            self.client = None
            logger.warning("OpenAI API key is not configured. ChatGPT features will not work.")

    def _json_completion(
        self, system: str, prompt: str, max_output_tokens: int, temperature: float
    ) -> Any:
        """Run one JSON-mode chat completion and return the parsed JSON."""
        kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "response_format": {"type": "json_object"},
        }
        if _is_reasoning_model(self.model):
            kwargs["max_completion_tokens"] = max_output_tokens + _REASONING_TOKEN_BUDGET
            if settings.openai_reasoning_effort:
                kwargs["reasoning_effort"] = settings.openai_reasoning_effort
        else:
            kwargs["max_tokens"] = max_output_tokens
            kwargs["temperature"] = temperature

        choice = self.client.chat.completions.create(**kwargs).choices[0]
        content = (choice.message.content or "").strip()
        if not content:
            raise ValueError(f"empty response from {self.model} (finish_reason={choice.finish_reason})")
        if content.startswith("```"):  # tolerate a fenced ```json block
            content = content.strip("`").removeprefix("json").strip()
        return json.loads(content)
    
    def extract_search_parameters(self, user_demand: str) -> ChatGPTParameterExtractionResponse:
        """
        Extract search parameters from user's natural language demand
        
        Args:
            user_demand: User's natural language request
            
        Returns:
            ChatGPTParameterExtractionResponse with extracted parameters
        """
        prompt = f"""Extract hotel search parameters from: "{user_demand}"
Today is {date.today().isoformat()}.

Return JSON only:
{{
  "location": "destination, e.g. 'Paris, France' or 'Shibuya, Tokyo, Japan', or null",
  "check_in": "YYYY-MM-DD or null",
  "check_out": "YYYY-MM-DD or null",
  "budget_min": number per night or null,
  "budget_max": number per night or null,
  "currency": "ISO 4217 code of the budget if a currency is stated (e.g. EUR for €), else null",
  "budget_max_usd": budget_max converted to US dollars (approximate) or null,
  "adults": number (default 1),
  "children": number (default 0),
  "rooms": number (default 1),
  "property_type": "hotel" if they specifically want a hotel/resort/hostel, "rental" if an apartment/house/villa, else null,
  "preferences": ["keyword1", "keyword2"] or null
}}

Notes: Resolve relative dates from today. Budgets are per night (divide a total trip budget by the nights if known). No currency stated means USD. Return null if unknown."""

        if not self.client:
            logger.warning("OpenAI API key is not configured. Using fallback parameter extraction.")
            return self._fallback_extract_parameters(user_demand)

        try:
            data = self._json_completion(
                system="Extract hotel search parameters. Return JSON only.",
                prompt=prompt,
                max_output_tokens=300,
                temperature=0.3,
            )
            logger.info(f"Parameter extraction response: {data}")
            return ChatGPTParameterExtractionResponse(**data)
        except Exception as e:
            # Quota, auth, unsupported parameter, bad JSON: keep the site
            # working with rule-based extraction rather than failing the search.
            logger.error(f"Parameter extraction with {self.model} failed, using rule-based fallback: {e}")
            return self._fallback_extract_parameters(user_demand)

    def recommend_hotels(
        self,
        user_demand: str,
        params: SearchParameters,
        limit: int = 6,
    ) -> List[Dict[str, Any]]:
        """
        Ask the model for real hotels in ``params.location`` that fit the request.

        Returns cleaned dicts (see ``clean_recommendations``), best match first.
        Returns [] without an API key or on any API error; the caller still shows
        the Stay22 map, so the user can always browse live options.
        """
        if not self.client or not params.location:
            return []

        if params.check_in and params.check_out:
            dates = f"{params.check_in} to {params.check_out}"
        else:
            dates = "not given"
        if params.budget_max:
            budget = f"up to {params.budget_max:g} {params.currency or 'USD'}"
        else:
            budget = "not given"
        example = {
            "hotels": [{
                "name": "exact name as listed on booking sites",
                "area": "neighbourhood or district",
                "city": "city",
                "country": "country",
                "price_level": 2,
                "why": "why it fits this request",
                "highlights": ["short tag"],
            }]
        }

        prompt = f"""Traveller request: "{user_demand}"

Search details:
- Destination: {params.location}
- Dates: {dates}
- Guests: {params.adults or 1} adults, {params.children or 0} children
- Budget per night: {budget}
- Preferences: {", ".join(params.preferences or []) or "none stated"}

Recommend up to {limit} places to stay in the destination that best fit the request, best match first.
Rules:
- Only real properties you are confident currently operate, named exactly as on booking sites. Never invent one; return fewer, or none, if unsure.
- They must be in, or right next to, the destination.
- Respect the budget and preferences. If no budget is given, offer a range of price levels.
- Never state prices or ratings. Set price_level instead: 1 budget, 2 mid-range, 3 upscale, 4 luxury.
- "why": one or two sentences specific to this request (location, vibe, standout features).
- "highlights": up to 3 short tags, e.g. "Rooftop pool", "5 min to the Louvre".

Return JSON only, shaped like:
{json.dumps(example)}"""

        try:
            data = self._json_completion(
                system="You are an expert hotel advisor. Recommend real hotels only. Return JSON only.",
                prompt=prompt,
                max_output_tokens=1200,
                temperature=0.4,
            )
            hotels = clean_recommendations(data, limit=limit)
            logger.info(f"Model recommended {len(hotels)} hotels for {params.location!r}")
            return hotels
        except Exception as e:
            # Rate limits, auth errors, bad JSON: degrade to map-only results.
            logger.error(f"Hotel recommendation failed: {e}", exc_info=True)
            return []

    def _fallback_extract_parameters(self, user_demand: str) -> ChatGPTParameterExtractionResponse:
        """
        Fallback method: Simple rule-based parameter extraction when ChatGPT quota is exceeded
        Uses basic keyword matching and regex patterns
        """
        import re
        from datetime import datetime, timedelta
        
        user_lower = user_demand.lower()
        
        # Extract location (look for common location keywords)
        location = None
        locations = ["italy", "france", "spain", "paris", "rome", "london", "berlin", "amsterdam", 
                    "vienna", "prague", "barcelona", "madrid", "milan", "venice", "florence",
                    "lake como", "tuscany", "santorini", "mykonos", "bali", "thailand"]
        for loc in locations:
            if loc in user_lower:
                location = loc.title()
                break
        
        # Extract budget
        budget_max = None
        budget_min = None
        # Look for patterns like "under 200€", "below 200", "less than 200"
        budget_patterns = [
            r"under\s+(\d+)",
            r"below\s+(\d+)",
            r"less\s+than\s+(\d+)",
            r"up\s+to\s+(\d+)",
            r"max\s+(\d+)",
            r"maximum\s+(\d+)",
            r"(\d+)\s*€",
            r"(\d+)\s*eur",
            r"(\d+)\s*euro"
        ]
        for pattern in budget_patterns:
            match = re.search(pattern, user_lower)
            if match:
                budget_max = float(match.group(1))
                break
        
        # Extract preferences
        preferences = []
        pref_keywords = {
            "romantic": ["romantic", "romance", "couple", "honeymoon"],
            "family": ["family", "family-friendly", "kids", "children"],
            "luxury": ["luxury", "luxurious", "5-star", "five star"],
            "beach": ["beach", "seaside", "coastal", "ocean"],
            "mountain": ["mountain", "alpine", "ski"],
            "city": ["city", "urban", "downtown"]
        }
        for pref, keywords in pref_keywords.items():
            if any(kw in user_lower for kw in keywords):
                preferences.append(pref)
        
        # Extract number of adults/children (basic)
        adults = 1
        children = 0
        adults_match = re.search(r"(\d+)\s+adult", user_lower)
        if adults_match:
            adults = int(adults_match.group(1))
        
        return ChatGPTParameterExtractionResponse(
            location=location,
            check_in=None,
            check_out=None,
            budget_min=budget_min,
            budget_max=budget_max,
            adults=adults,
            children=children,
            rooms=1,
            preferences=preferences if preferences else None
        )


def _clean_text(value: Any, max_len: int) -> Optional[str]:
    """Collapse whitespace and cap length; None for empty / non-strings."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())[:max_len].strip()
    return text or None


def clean_recommendations(raw: Any, limit: int = 6) -> List[Dict[str, Any]]:
    """
    Validate the model's ``{"hotels": [...]}`` output: drop entries without a
    name, de-duplicate by name, clamp ``price_level`` to 1-4, cap text lengths.
    """
    items = raw.get("hotels") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        return []

    cleaned: List[Dict[str, Any]] = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        name = _clean_text(item.get("name"), 120)
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())

        try:
            price_level: Optional[int] = min(4, max(1, int(item.get("price_level"))))
        except (TypeError, ValueError, OverflowError):
            price_level = None

        city = _clean_text(item.get("city"), 80)
        area = _clean_text(item.get("area"), 80)
        if area and city and area.lower() == city.lower():
            area = None

        raw_tags = item.get("highlights")
        tags = [_clean_text(t, 40) for t in raw_tags] if isinstance(raw_tags, list) else []

        cleaned.append({
            "name": name,
            "area": area,
            "city": city,
            "country": _clean_text(item.get("country"), 80),
            "price_level": price_level,
            "why": _clean_text(item.get("why"), 400),
            "highlights": [t for t in tags if t][:3],
        })
        if len(cleaned) >= limit:
            break
    return cleaned
