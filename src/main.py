from fastapi import FastAPI

app = FastAPI(title="Online Cinema API", version="0.1.0")


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    return {"status": "ok"}