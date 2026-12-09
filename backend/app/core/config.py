from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    PROJECT_NAME: str = "Adaptive Multi-Tenant CRM"
    API_V1_STR: str = "/api/v1"
    DATABASE_URL: str = "sqlite+aiosqlite:///./crm_local.db"
    SYNC_DATABASE_URL: str = "sqlite+aiosqlite:///./crm_local.db"
    JWT_SECRET: str = "super-secret-jwt-key-zhytomyr-polytechnic-2026"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24

    HOT_FIELD_READ_THRESHOLD: int = 50
    COLD_FIELD_DAYS_THRESHOLD: int = 14
    MAX_PHYSICAL_COLUMNS_PER_TENANT: int = 15

    LIQPAY_PUBLIC_KEY: str = "sandbox_i00000000"
    LIQPAY_PRIVATE_KEY: str = "sandbox_private_key"
    WAYFORPAY_MERCHANT: str = "test_merch_n1"
    WAYFORPAY_SECRET: str = "flk3409refn54t54t*FNJRET"

    class Config:
        env_file = ".env"


settings = Settings()
