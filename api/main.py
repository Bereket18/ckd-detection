from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import config
from api.observability import ObservabilityMiddleware, configure_logging
from api.routes import assessment, auth, health, metrics, model, privacy, review
from src.services import audit


configure_logging()
audit.configure_logging()

app = FastAPI(
    title="EthioCKD Clinical API",
    version="1.0.0",
    description="Verified tabular CKD screening API for the EthioCKD-Agent prototype.",
)

# CORS is a deployment decision. With no configured origins the middleware is
# absent, so a browser gets no cross-origin grant at all (TD-14).
if config.CORS_ALLOW_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.CORS_ALLOW_ORIGINS),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

# Added after CORS so it is the outermost user middleware and sees every
# response, including CORS preflights.
app.add_middleware(ObservabilityMiddleware)

app.include_router(health.router)
app.include_router(model.router)
app.include_router(assessment.router)
app.include_router(metrics.router)
app.include_router(privacy.router)
app.include_router(auth.router)
app.include_router(review.router)
