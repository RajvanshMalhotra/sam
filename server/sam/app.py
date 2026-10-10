from fastapi import FastAPI


def create_app() -> FastAPI:
    app = FastAPI(title="Sam")

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True}

    return app


app = create_app()
