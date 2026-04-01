from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    app_name: str = "AppTester Pro"
    version: str = "2.0.0"
    debug: bool = False
    
    # API Settings
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    
    # Docker Settings
    docker_socket: str = "unix:///var/run/docker.sock"
    monitoring_interval: int = 10
    health_check_timeout: int = 30
    
    # Chaos Engineering
    chaos_enabled: bool = True
    max_impact_duration: int = 300
    
    # Recovery Settings
    max_retry_attempts: int = 3
    retry_backoff_base: int = 2
    circuit_breaker_threshold: int = 5
    
    # Prometheus
    prometheus_url: str = "http://prometheus:9090"
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
