from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    razorpay_key_id: str = "test_key_id"
    razorpay_key_secret: str = "test_key_secret"
    razorpay_webhook_secret: str = "test_webhook_secret"
    database_url: str = "sqlite+aiosqlite:///./test.db"

    class Config:
        env_file = ".env"

settings = Settings()
