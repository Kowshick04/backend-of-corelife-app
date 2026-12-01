import os
from pydantic_settings import BaseSettings, SettingsConfigDict

_backend_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_root_dir = os.path.dirname(_backend_dir)

class Settings(BaseSettings):
    PROJECT_NAME: str = "Lokmangal Industrial API Backend"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    
    # Keycloak Auth
    AUTH_ENABLED: bool = os.getenv("AUTH_ENABLED", "true").lower() == "true"
    KEYCLOAK_URL: str = os.getenv("KEYCLOAK_URL", "http://127.0.0.1:8280/realms/lokmangal-realm")
    KEYCLOAK_JWKS_URL: str = os.getenv(
        "KEYCLOAK_JWKS_URL", 
        "http://127.0.0.1:8280/realms/lokmangal-realm/protocol/openid-connect/certs"
    )
    KEYCLOAK_CLIENT_ID: str = os.getenv("KEYCLOAK_CLIENT_ID", "lokmangal-backend")
    KEYCLOAK_AUDIENCE: str = os.getenv("KEYCLOAK_AUDIENCE", "account")
    
    # MQTT Broker Ingestion
    MQTT_BROKER: str = os.getenv("MQTT_BROKER", "broker.emqx.io")
    MQTT_PORT: int = int(os.getenv("MQTT_PORT", 1883))
    MQTT_TOPIC: str = os.getenv("MQTT_TOPIC", "lokmangal/plant/live")
    MQTT_TOPICS: list[str] = ["brownsugar", "PytTank", "PMM", "Settings"]
    MQTT_CLIENT_ID: str = os.getenv("MQTT_CLIENT_ID", "lokmangal_backend_ingest_01")

    # PostgreSQL SCADA Historian
    POSTGRES_HOST: str = os.getenv("POSTGRES_HOST", "192.168.68.75")
    POSTGRES_PORT: int = int(os.getenv("POSTGRES_PORT", 5432))
    POSTGRES_DB: str = os.getenv("POSTGRES_DB", "lokmangal_scada")
    POSTGRES_USER: str = os.getenv("POSTGRES_USER", "auraliss_admin")
    POSTGRES_PASSWORD: str = os.getenv("POSTGRES_PASSWORD", "ArcangelPostgres2026!")

    @property
    def postgres_dsn(self) -> str:
        return (
            f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )
    
    # Security & De-morphing
    SECURITY_DICTIONARY_PATH: str = os.getenv(
        "SECURITY_DICTIONARY_PATH", 
        os.path.join(_root_dir, "tag_morphing_dictionary.json")
    )

    # Server Binding
    BACKEND_HOST: str = os.getenv("BACKEND_HOST", "0.0.0.0")
    BACKEND_PORT: int = int(os.getenv("BACKEND_PORT", 8011))
    SCADA_REQUIRE_AUTH: bool = os.getenv("SCADA_REQUIRE_AUTH", "false").lower() == "true"
    CORS_ALLOW_ALL: bool = os.getenv("CORS_ALLOW_ALL", "true").lower() == "true"
    RATE_LIMIT_RPM: int = int(os.getenv("RATE_LIMIT_RPM", 3000))

    # Directories
    ROOT_DIR: str = _root_dir
    BACKEND_DIR: str = _backend_dir
    DATA_DIR: str = os.path.join(_backend_dir, "data")

    # Plant Economics Config File Path
    PLANT_ECONOMICS_PATH: str = os.getenv(
        "PLANT_ECONOMICS_PATH",
        os.path.join(_backend_dir, "data", "plant_economics.json")
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=True,
        extra="ignore"
    )

settings = Settings()
