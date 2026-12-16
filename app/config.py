"""Infrastructure settings come from environment variables (read at call time).

Business numbers (limits, fee rules, timeouts, retry delays) live in the database table
``system_config`` and in ``fee_rules`` so an administrator can change them without a redeploy.
"""

import os


class Settings:
    @property
    def database_url(self) -> str:
        url = os.environ.get("DATABASE_URL", "postgresql://paylink:paylink@localhost:5432/paylink")
        if url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+psycopg://", 1)
        return url

    @property
    def event_dispatch(self) -> str:
        """'inline' = handlers run right after commit; 'worker' = a separate worker process."""
        return os.environ.get("EVENT_DISPATCH", "inline")

    @property
    def electroco_url(self) -> str:
        return os.environ.get("ELECTROCO_URL", "http://localhost:9001")

    @property
    def aquaco_url(self) -> str:
        return os.environ.get("AQUACO_URL", "http://localhost:9002")

    @property
    def topupnet_url(self) -> str:
        return os.environ.get("TOPUPNET_URL", "http://localhost:9003")

    @property
    def electroco_api_version(self) -> str:
        return os.environ.get("ELECTROCO_API_VERSION", "v2")

    @property
    def electroco_secret(self) -> str:
        return os.environ.get("ELECTROCO_SECRET", "electroco-dev-secret")

    @property
    def callback_base_url(self) -> str:
        return os.environ.get("CALLBACK_BASE_URL", "http://localhost:8000")

    @property
    def password_iterations(self) -> int:
        return int(os.environ.get("PASSWORD_HASH_ITERATIONS", "100000"))


settings = Settings()
