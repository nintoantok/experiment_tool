from typing import Optional, List
from pydantic import BaseModel, Field, field_validator, model_validator
from datetime import datetime
from app.core.enum import ServiceTypeEnum, InfraVendorEnum


class GetAllServicesRequest(BaseModel):
    """
    Request schema for getting all services.

    Note: tenant_code is automatically extracted from JWT authentication
    and should NOT be sent from frontend.
    """
    application_code: Optional[str] = None
    resource_group_mst_code: Optional[str] = None
    is_active: Optional[bool] = None
    skip: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=500)

    @field_validator("application_code")
    @classmethod
    def validate_application_code(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not v.strip():
            raise ValueError("application_code cannot be empty string")
        return v.strip() if v else None


class ServiceListItem(BaseModel):
    """Individual service item for list response"""
    id: int
    service_code: str
    service_name: str
    description: Optional[str] = None
    tenant_code: str
    tenant_name: str
    application_code: str
    application_name: str
    resource_group_code: str
    resource_group_name: str
    resource_group_kind: str
    status: str  # "active" or "inactive"
    infrastructuretype_ref_code: Optional[str] = None  # Infrastructure type code (e.g., 'ecs_fargate', 'lambda', 'ec2')
    service_type: Optional[str] = None  # Service type: API or BACKGROUND_SERVICE
    infra_vendor_enum: Optional[str] = None  # Infrastructure vendor (aws, azure, gcp, on_prem)
    region_display: Optional[str] = None  # Unified region display
    alerts_configured: int = 0
    alerts_total: int = 0
    alerts_failed: int = 0
    infrastructure_count: int = 0
    dependency_count: int = 0
    created_at: datetime
    updated_at: Optional[datetime] = None


class ServicesListResponse(BaseModel):
    """Response for services list endpoint"""
    total: int = Field(..., description="Total number of services matching the query")
    skip: int = Field(default=0, description="Pagination offset")
    limit: int = Field(default=100, description="Page size")
    services: List[ServiceListItem] = Field(default=[], description="List of services")


class GetServiceByCodeRequest(BaseModel):
    """
    Request schema for getting service by code.

    Note: tenant_code is automatically extracted from JWT authentication
    and should NOT be sent from frontend.
    """
    service_code: str = Field(..., description="Auto-generated service code")

    @field_validator("service_code")
    @classmethod
    def validate_service_code(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("service_code is required and cannot be empty")
        return v.strip()


class ServiceDetailResponse(BaseModel):
    """Response schema for single service detail"""
    id: int
    service_code: str
    service_name: str
    description: Optional[str] = None
    tenant_code: str
    tenant_name: str
    application_code: str
    application_name: str
    resource_group_code: str
    resource_group_name: str
    resource_group_kind: str
    status: str  # "active" or "inactive"
    is_active: bool
    infrastructuretype_ref_code: Optional[str] = None  # Infrastructure type code (e.g., 'ecs_fargate', 'lambda', 'ec2')
    service_type: Optional[str] = None  # Service type: API or BACKGROUND_SERVICE
    infra_vendor_enum: str
    region_display: Optional[str] = None  # Computed column
    alerts_configured: int = 0
    alerts_total: int = 0
    alerts_failed: int = 0
    infrastructure_count: int = 0
    dependency_count: int = 0
    created_at: datetime
    updated_at: Optional[datetime] = None


class CreateServiceRequest(BaseModel):
    """
    Request schema for creating a new service.

    Note: tenant_code is NOT included in request - it's automatically extracted
    from JWT authentication and passed separately to the service layer.
    """
    application_code: str = Field(..., description="Application code this service belongs to")
    resource_group_code: str = Field(..., description="Resource group code this service belongs to")
    service_name: str = Field(..., min_length=1, max_length=255, description="Service name")
    service_type: ServiceTypeEnum = Field(..., description="Service type: API or Background Service")
    description: Optional[str] = Field(None, max_length=500, description="Service description")
    is_active: bool = Field(default=True, description="Active status (default: True)")

    # Hosting infrastructure type (EC2, Lambda, ECS, etc.)
    infrastructuretype_ref_code: str = Field(..., description="Infrastructure type code (e.g., 'ecs_fargate', 'lambda', 'ec2')")

    # Region fields (Approach 3: Hybrid)
    infra_vendor_enum: InfraVendorEnum = Field(..., description="Infrastructure vendor (aws, azure, gcp, on_prem)")
    region_ref_code: Optional[str] = Field(None, description="Region reference code (for cloud vendors)")
    region_custom: Optional[str] = Field(None, max_length=100, description="Custom region (for on_prem only)")

    @field_validator("application_code")
    @classmethod
    def validate_application_code(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("application_code is required and cannot be empty")
        return v.strip()

    @field_validator("resource_group_code")
    @classmethod
    def validate_resource_group_code(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("resource_group_code is required and cannot be empty")
        return v.strip()

    @field_validator("service_name")
    @classmethod
    def validate_service_name(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("service_name is required and cannot be empty")
        return v.strip()

    @field_validator("description")
    @classmethod
    def validate_description(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v.strip():
            return v.strip()
        return None

    @field_validator("region_custom")
    @classmethod
    def validate_region_custom(cls, v: Optional[str]) -> Optional[str]:
        """Sanitize custom region string"""
        if v is not None and v.strip():
            return v.strip().lower()
        return None

    @model_validator(mode='after')
    def validate_region_fields(self):
        """
        Validate region fields based on vendor type.

        Rules:
        1. Exactly one region field must be populated (XOR constraint)
        2. Cloud vendors (aws, azure, gcp) MUST use region_ref_code
        3. On-prem MUST use region_custom
        4. Custom regions only allowed for on_prem
        """
        vendor = self.infra_vendor_enum
        region_ref = self.region_ref_code
        region_custom = self.region_custom

        # Rule 1: Exactly one region field must be populated
        if not region_ref and not region_custom:
            raise ValueError(
                "Region is required. Provide either region_ref_code or region_custom."
            )

        if region_ref and region_custom:
            raise ValueError(
                "Cannot specify both region_ref_code and region_custom. "
                "Choose one based on your deployment type."
            )

        # Rule 2: Cloud vendors must use region_ref_code
        if vendor in [InfraVendorEnum.aws, InfraVendorEnum.azure, InfraVendorEnum.gcp]:
            if not region_ref:
                raise ValueError(
                    f"Cloud vendor '{vendor.value}' requires selecting a region "
                    f"from the predefined list (region_ref_code)."
                )
            if region_custom:
                raise ValueError(
                    f"Custom regions are not allowed for cloud vendor '{vendor.value}'. "
                    f"Please select a region from the dropdown."
                )

        # Rule 3: On-prem must use region_custom
        if vendor == InfraVendorEnum.on_prem:
            if not region_custom:
                raise ValueError(
                    "On-prem deployments require a custom region name (region_custom)."
                )
            if region_ref:
                raise ValueError(
                    "On-prem deployments should use region_custom, not region_ref_code."
                )

        return self


class CreateServiceResponse(BaseModel):
    """Response schema for created service"""
    id: int
    service_code: str = Field(..., description="Auto-generated service code")
    service_name: str
    description: Optional[str] = None
    tenant_code: str
    application_code: str
    resource_group_code: str
    service_type: ServiceTypeEnum
    infra_vendor_enum: str
    region_display: Optional[str] = None  # Computed column
    is_active: bool
    created_at: datetime
    message: str = Field(default="Service created successfully")
