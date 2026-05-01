from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Google Maps
    google_maps_api_key: str = Field(default="")

    # Google Sheets
    google_sheets_id: str = Field(default="")
    google_service_account_json: str = Field(default="credentials/service_account.json")

    # Gmail
    gmail_credentials_json: str = Field(default="credentials/gmail_oauth.json")
    gmail_token_json: str = Field(default="credentials/gmail_token.json")
    gmail_sender_email: str = Field(default="")

    # Anthropic
    anthropic_api_key: str = Field(default="")

    # Campaign limits
    max_leads_per_run: int = Field(default=50)
    min_rating: float = Field(default=3.5)
    daily_send_limit: int = Field(default=100)
    enrichment_timeout: int = Field(default=15)


settings = Settings()
