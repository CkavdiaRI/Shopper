from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    supplier_base_url: str
    database_url: str
    groq_api_key: str = ""
    auth_jwks_url: str = "http://localhost:8001/.well-known/jwks.json"  # where the user service publishes its public key
    auth_issuer: str = "userauthservice"  # who must have made the token
    auth_audience: str = "shopnest-api"  # who the token must be for
    groq_url: str = "https://api.groq.com/openai/v1/chat/completions"


settings = Settings()