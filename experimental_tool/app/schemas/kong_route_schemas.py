"""
Kong Route Configuration Schemas

Pydantic schemas for Kong Gateway route configuration requests and responses.
"""

from typing import Optional
from pydantic import BaseModel, Field, field_validator
from app.core.enum import HttpMethodEnum, DeploymentStatusEnum


class CreateKongRouteRequest(BaseModel):
    """Request schema for creating a Kong Gateway route"""

    api_name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="API identifier in kong_configs (e.g., 'user-api', 'payment-service')"
    )
    http_method: HttpMethodEnum = Field(
        ...,
        description="HTTP method for the route"
    )
    route_path: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="Kong route pattern (e.g., '~/api/v1/users$', '/api/v1/users$')"
    )
    services_mst_code: Optional[str] = Field(
        None,
        max_length=100,
        description="Optional service code from services_mst table"
    )

    @field_validator("api_name")
    @classmethod
    def validate_api_name_whitespace(cls, v: str) -> str:
        """Validate and strip API name"""
        v = v.strip()
        if not v:
            raise ValueError("API name cannot be empty or whitespace")
        return v

    @field_validator("route_path")
    @classmethod
    def validate_route_path_whitespace(cls, v: str) -> str:
        """Validate and strip route path"""
        v = v.strip()
        if not v:
            raise ValueError("Route path cannot be empty or whitespace")
        return v

    class Config:
        json_schema_extra = {
            "example": {
                "api_name": "user_api",
                "http_method": "GET",
                "route_path": "~/api/v1/users$",
                "services_mst_code": "SVC_12345"
            }
        }


class KongRouteResponse(BaseModel):
    """Response schema for Kong route creation"""

    success: bool = Field(..., description="Operation success status")
    route_code: str = Field(..., description="Unique route code (e.g., KRC_ABC123)")
    route_id: int = Field(..., description="Database route ID")
    creation_status: DeploymentStatusEnum = Field(
        ...,
        description="Current deployment status"
    )
    pr_number: Optional[int] = Field(None, description="GitHub PR number")
    pr_url: Optional[str] = Field(None, description="GitHub PR URL")
    feature_branch: Optional[str] = Field(None, description="Git feature branch name")
    message: str = Field(..., description="Operation result message")

    class Config:
        json_schema_extra = {
            "example": {
                "success": True,
                "route_code": "KRC_ABC12345",
                "route_id": 42,
                "creation_status": "PR_CREATED",
                "pr_number": 123,
                "pr_url": "https://github.com/org/repo/pull/123",
                "feature_branch": "gateway/route-user-api-1731974000",
                "message": "Kong route created successfully and PR #123 opened"
            }
        }


class KongRouteListResponse(BaseModel):
    """Response schema for listing Kong routes"""

    routes: list[dict] = Field(..., description="List of Kong route configurations")
    total: int = Field(..., description="Total number of routes")

    class Config:
        json_schema_extra = {
            "example": {
                "routes": [
                    {
                        "id": 1,
                        "code": "KRC_ABC123",
                        "api_name": "user_api",
                        "http_method": "GET",
                        "route_path": "~/api/v1/users$",
                        "creation_status": "PR_CREATED",
                        "created_at": "2025-01-18T10:00:00Z"
                    }
                ],
                "total": 1
            }
        }
