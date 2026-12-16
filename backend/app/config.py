from pydantic_settings import BaseSettings
from pydantic import model_validator
from typing import List


class Settings(BaseSettings):
    # App settings
    app_name: str = "Hotel Recommendation API"
    app_version: str = "1.0.0"
    debug: bool = False
    
    # Database settings
    database_url: str = "sqlite:///./data/hotel_recommendation.db"
    
    # CORS settings - read as string from env, convert to list
    cors_origins: str = "http://localhost:3000,http://localhost:3001"
    
    # API settings
    api_v1_prefix: str = "/api/v1"
    
    # OpenAI settings
    openai_api_key: str = ""
    openai_model: str = "gpt-6.1-terra"
    # Reasoning models only (none/low/medium/high/...): higher is slower and
    # costs more. "" sends nothing, i.e. the model's own default.
    openai_reasoning_effort: str = "low"
    
    # Stay22 affiliate settings (https://dev.stay22.com/docs/allez)
    # When stay22_aid is set, every recommended hotel's booking URL becomes a
    # Stay22 Allez link so bookings are attributed to this affiliate account.
    stay22_aid: str = "travelplannerbro"  # public affiliate ID; set "" to disable
    stay22_provider: str = "roam"  # roam = Stay22 picks the best OTA per user
    stay22_campaign: str = "travelplanner_chat"  # use "_" not "-" (Stay22 rule)
    stay22_map_campaign: str = "travelplanner_map"
    # Reserved for the Direct Travel API (live prices); not used yet.
    stay22_api_key: str = ""

    @model_validator(mode='after')
    def parse_cors_origins(self) -> 'Settings':
        """Convert comma-separated string to list after validation"""
        if isinstance(self.cors_origins, str):
            # Split comma-separated string and strip whitespace
            self._cors_origins_list = [
                origin.strip() 
                for origin in self.cors_origins.split(',') 
                if origin.strip()
            ]
        elif isinstance(self.cors_origins, list):
            self._cors_origins_list = self.cors_origins
        else:
            self._cors_origins_list = ["http://localhost:3000", "http://localhost:3001"]
        return self
    
    @property
    def cors_origins_list(self) -> List[str]:
        """Get CORS origins as a list"""
        if hasattr(self, '_cors_origins_list'):
            return self._cors_origins_list
        # Fallback if validator hasn't run
        return [
            origin.strip() 
            for origin in self.cors_origins.split(',') 
            if origin.strip()
        ]
    
    class Config:
        env_file = ".env"
        case_sensitive = False
        # Don't crash on stale keys in an old .env (e.g. BOOKING_API_KEY).
        extra = "ignore"


settings = Settings()

