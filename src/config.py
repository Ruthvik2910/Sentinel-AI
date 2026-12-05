
import os

from dotenv import load_dotenv

# Load environment variables from the .env file in the project root.
load_dotenv()


class Settings:
    """Central configuration for the Sentinel AI application."""

    # Application details.
    APP_NAME: str = os.getenv("APP_NAME", "Sentinel AI")
    APP_ENV: str = os.getenv("APP_ENV", "development")
    DEBUG: bool = os.getenv("DEBUG", "false").lower() == "true"

    # Gemini configuration.
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")


# Create one shared settings object for the application.
settings = Settings()
