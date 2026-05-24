from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    mgas_env: str = "development"
    db_path: str = "/vault/data/mgas.db"
    db_key: str = "change-me-in-production"
    pkcs11_so_path: str = "/usr/lib/softhsm/libsofthsm2.so"
    hsm_token_label: str = "mgas-vault"
    hsm_user_pin: str = "change-me-in-production"
    hsm_mkek_label: str = "mgas-mkek"
    worker_url: str = "http://worker:8001"
    worker_attestation_url: str = "http://worker:8001/attest"
    worker_expected_measurement: str = "dev-mock-measurement-hash-abc123"
    totp_dev_secret: str = "JBSWY3DPEHPK3PXP"
    secret_key: str = "change-me-in-production"
    session_timeout_minutes: int = 15
    privacy_officer_email: str = "privacy@example.com"
    volume_alert_threshold: int = 3

    @property
    def is_dev(self) -> bool:
        return self.mgas_env == "development"

    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()
