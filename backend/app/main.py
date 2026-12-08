from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .db import pool
from .routers import catalog, mileage, runs, setups, tests


@asynccontextmanager
async def lifespan(_: FastAPI):
    pool.open()
    yield
    pool.close()


app = FastAPI(
    title="Test Data Manager",
    description="Historical database of Formula Student testing: seasons, tests, runs, "
                "laps, setups, tyres, measurements and log files. Units are SI; see the schema.",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

for r in (catalog.router, tests.router, runs.router, setups.router, mileage.router):
    app.include_router(r, prefix="/api")


@app.get("/api/health")
def health():
    return {"status": "ok"}
