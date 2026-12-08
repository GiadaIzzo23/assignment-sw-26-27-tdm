import os

class Settings:
    database_url: str = os.getenv("DATABASE_URL", "postgresql://tdm:tdm@localhost:5432/tdm")

    @property
    def sqlalchemy_url(self) -> str:
        return self.database_url.replace("postgresql://", "postgresql+psycopg://", 1)

settings = Settings()
