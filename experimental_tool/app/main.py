from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.v1.router import api_router
from app.core.config import settings, ALLOWED_ORIGINS
from app.middleware.audit_middleware import AuditMiddleware

# Import all models to ensure they're registered with SQLAlchemy before any queries
import app.db.models  # noqa: F401

app = FastAPI(
    title="ObsTool Monitor API",
    description="API for managing observability alerts and monitoring",
    version="1.0.0"
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,  # Add wildcard pattern
    allow_credentials=True,
    allow_methods=["*"],  # Allow all methods (GET, POST, PUT, DELETE, etc.)
    allow_headers=["*"],  # Allow all headers
)

# Add Audit Middleware (captures IP, user agent, etc. for audit logging)
app.add_middleware(AuditMiddleware)

# Include API v1 router
app.include_router(api_router, prefix="/api/v1")

@app.get("/")
def root():
    return {
        "message": "ObsTool Monitor API running",
        "version": "1.0.0",
        "docs": "/docs"
    }

@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "database": settings.db_name
    }
