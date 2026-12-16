"""
API endpoints for hotel recommendations
"""
import logging
import re
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException, Depends

from app.schemas.recommendation import (
    HotelInfo,
    RecommendationRequest,
    RecommendationResponse,
    SearchParameters,
)
from app.services.chatgpt_service import ChatGPTService
from app.utils.stay22 import build_stay22_link, build_stay22_map_url

logger = logging.getLogger(__name__)

router = APIRouter()


def get_chatgpt_service() -> ChatGPTService:
    """Dependency to get ChatGPT service instance"""
    return ChatGPTService()


def _hotel_id(name: str, used: set) -> str:
    """Stable, URL-safe id from the hotel name (unique within one response)."""
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "hotel"
    hotel_id, n = base, 2
    while hotel_id in used:
        hotel_id, n = f"{base}-{n}", n + 1
    used.add(hotel_id)
    return hotel_id


def _to_hotel_infos(recommendations: List[Dict[str, Any]], params: SearchParameters) -> List[HotelInfo]:
    used_ids: set = set()
    return [
        HotelInfo(
            hotel_id=_hotel_id(rec["name"], used_ids),
            name=rec["name"],
            area=rec.get("area"),
            city=rec.get("city"),
            country=rec.get("country"),
            price_level=rec.get("price_level"),
            description=rec.get("why"),
            amenities=rec.get("highlights") or [],
            # Stay22 Allez link: hotel name + area + the user's dates/guests.
            url=build_stay22_link(rec, params),
        )
        for rec in recommendations
    ]


# Plain `def`: the OpenAI client is blocking, so FastAPI runs this in a thread
# pool instead of stalling the event loop for every other request.
@router.post("/recommend", response_model=RecommendationResponse)
def recommend_hotels(
    request: RecommendationRequest,
    chatgpt_service: ChatGPTService = Depends(get_chatgpt_service),
):
    """
    Recommend real hotels for the user's natural language request.

    1. ChatGPT extracts the search (destination, dates, guests, budget).
    2. ChatGPT recommends real hotels that fit, with a price level instead of
       a price (we have no live rates until the Stay22 Accommodations API).
    3. Each hotel gets a Stay22 Allez link and the response carries a Stay22
       map of the destination, where users see live prices and availability.
    """
    try:
        logger.info(f"=== NEW REQUEST === {request.user_demand!r}")
        extracted = chatgpt_service.extract_search_parameters(request.user_demand)
        search_params = SearchParameters(
            location=extracted.location,
            check_in=extracted.check_in,
            check_out=extracted.check_out,
            budget_min=extracted.budget_min,
            budget_max=extracted.budget_max,
            adults=extracted.adults or 1,
            children=extracted.children or 0,
            rooms=extracted.rooms or 1,
            preferences=extracted.preferences or [],
            currency=extracted.currency,
            budget_max_usd=extracted.budget_max_usd,
            property_type=extracted.property_type,
        )
        logger.info(f"Extracted parameters: {search_params.model_dump()}")

        if not search_params.location:
            return RecommendationResponse(
                user_demand=request.user_demand,
                extracted_parameters=search_params,
                message="Tell me where you'd like to stay (a city, area or region) and I'll suggest some hotels.",
            )

        hotels = _to_hotel_infos(
            chatgpt_service.recommend_hotels(request.user_demand, search_params),
            search_params,
        )
        if hotels:
            found = "1 place that fits" if len(hotels) == 1 else f"{len(hotels)} places that fit"
            message = f"I found {found} your trip. Check live rates and availability on each one."
        else:
            message = "I couldn't pick specific hotels for this search. Browse live options on the map below."

        return RecommendationResponse(
            user_demand=request.user_demand,
            extracted_parameters=search_params,
            matched_hotels=hotels,
            total_results=len(hotels),
            message=message,
            stay22_map_url=build_stay22_map_url(search_params),
        )

    except ValueError as e:
        logger.error(f"Configuration error: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Service configuration error: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Error processing recommendation request: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Error processing recommendation: {str(e)}"
        )


@router.get("/health")
async def health_check():
    """Health check endpoint for recommendations service"""
    return {"status": "healthy", "service": "recommendations"}
