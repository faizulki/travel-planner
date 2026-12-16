# Hotel Recommendation API

## How it works

`POST /api/v1/recommendations/recommend` takes the user's request in plain
language and returns real hotels with Stay22 booking links, plus a Stay22 map.

1. **Extract the search** (`ChatGPTService.extract_search_parameters`):
   destination, dates, guests, budget per night (and its currency), whether
   they want a hotel or a rental, and preferences.
2. **Recommend hotels** (`ChatGPTService.recommend_hotels`): the model names
   up to 6 real hotels in the destination that fit the request. Each has an
   area, a one-line reason, up to 3 highlight tags and a `price_level` from 1
   (budget) to 4 (luxury). The output is validated by `clean_recommendations`.
3. **Add Stay22 links** (`app/utils/stay22.py`):
   - Each hotel gets an Allez link (`/allez/roam`) with `hotelname` and
     `address` (area, city, country), plus the user's dates and guests. Stay22
     fuzzy-matches the name and sends the user to the best booking site.
   - The response gets a map embed URL for the destination. It carries the
     dates and guests, the budget as `max`, and `showhotels=true` when the user
     asked for a hotel. `max` is a nightly price in USD, so we use
     `budget_max_usd`.

We don't quote prices or ratings because we have no live rate feed yet (that
needs the Stay22 Accommodations API key). Live prices and availability show on
the booking site and in the map.

## Configuration

```env
OPENAI_API_KEY=...              # required for hotel suggestions
OPENAI_MODEL=gpt-6.1-terra      # gpt-4o-mini etc. also work
OPENAI_REASONING_EFFORT=low     # reasoning models only
STAY22_AID=travelplannerbro     # affiliate ID used in every link
```

## Without OpenAI, or when it fails

- **No API key, or any OpenAI error during extraction** (quota, bad key,
  unsupported model): a rule-based extractor (`_fallback_extract_parameters`)
  still finds common destinations and budgets. The error is logged.
- **No API key, or any error while recommending:** no hotel cards come back.
  The response still has the Stay22 map and a message pointing to it.
- **No destination in the request:** no hotels and no map. The message asks the
  user where they want to stay.

## Example

```bash
curl -X POST "http://localhost:8000/api/v1/recommendations/recommend" \
  -H "Content-Type: application/json" \
  -d '{"user_demand": "quiet hotel in Tokyo for 2 adults, under €150 a night"}'
```

```json
{
  "user_demand": "quiet hotel in Tokyo for 2 adults, under €150 a night",
  "extracted_parameters": {
    "location": "Tokyo, Japan",
    "budget_max": 150.0,
    "currency": "EUR",
    "budget_max_usd": 162.0,
    "adults": 2,
    "property_type": "hotel",
    "preferences": ["quiet"]
  },
  "matched_hotels": [
    {
      "hotel_id": "hotel-gracery-shinjuku",
      "name": "Hotel Gracery Shinjuku",
      "area": "Kabukicho",
      "city": "Tokyo",
      "country": "Japan",
      "price_level": 2,
      "description": "Why it fits this request...",
      "amenities": ["Near Shinjuku Station"],
      "url": "https://www.stay22.com/allez/roam?aid=travelplannerbro&hotelname=Hotel+Gracery+Shinjuku&address=Kabukicho%2C+Tokyo%2C+Japan&adults=2&currency=EUR&campaign=travelplanner_chat"
    }
  ],
  "total_results": 1,
  "message": "I found 1 place that fits your trip. ...",
  "stay22_map_url": "https://www.stay22.com/embed/gm?aid=travelplannerbro&address=Tokyo%2C+Japan&...&max=162&currency=EUR&showhotels=true"
}
```

(The example is shortened: fields that are null or default are omitted.)

## Tests

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest -q
```

The tests replace OpenAI with fakes, so they need no API key.
