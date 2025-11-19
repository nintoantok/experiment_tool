"""
Schemas for organization creation and management
"""
from pydantic import BaseModel, Field, validator
from typing import Optional
import re


class CreateOrganizationRequest(BaseModel):
    """
    Request schema for creating a new organization

    This endpoint is called after user signs up with Clerk.
    Frontend sends organization data. User identity comes from JWT token (secure).

    Security Note:
    - Clerk user ID is extracted from JWT token by backend (NOT from request body)
    - Email, firstName, lastName are optional - can be obtained from Clerk if needed
    """
    # User details (optional, for convenience - can be fetched from Clerk via JWT)
    email: str = Field(..., description="User email from Clerk session")
    firstName: str = Field(..., description="User first name from Clerk session")
    lastName: str = Field(..., description="User last name from Clerk session")

    # From organization form
    organizationName: str = Field(..., min_length=1, max_length=255, description="Organization name")
    organizationSubdomain: str = Field(..., min_length=3, max_length=63, description="Unique subdomain for organization")
    userRole: str = Field(..., min_length=1, max_length=100, description="User's role in organization")
    isOrganizationOwner: bool = Field(default=True, description="Whether user is organization owner")

    @validator('organizationSubdomain')
    def validate_subdomain(cls, v):
        """Validate subdomain format: lowercase, alphanumeric and hyphens only"""
        if not v:
            raise ValueError('Subdomain is required')

        v = v.lower().strip()

        # Check format: alphanumeric and hyphens only
        if not re.match(r'^[a-z0-9-]+$', v):
            raise ValueError('Subdomain must contain only lowercase letters, numbers, and hyphens')

        # Cannot start or end with hyphen
        if v.startswith('-') or v.endswith('-'):
            raise ValueError('Subdomain cannot start or end with a hyphen')

        # Cannot contain consecutive hyphens
        if '--' in v:
            raise ValueError('Subdomain cannot contain consecutive hyphens')

        return v

    @validator('email')
    def validate_email(cls, v):
        """Basic email validation"""
        if not v or '@' not in v:
            raise ValueError('Invalid email address')
        return v.lower().strip()


class UserResponse(BaseModel):
    """User information in response"""
    code: str
    email: str = Field(alias="email_id")
    first_name: str
    last_name: str
    is_org_owner: bool
    tenant_code: Optional[str] = Field(alias="tenants_mst_code")

    class Config:
        from_attributes = True
        populate_by_name = True


class TenantResponse(BaseModel):
    """Tenant/Organization information in response"""
    code: str
    name: str
    subdomain: str

    class Config:
        from_attributes = True


class CreateOrganizationResponse(BaseModel):
    """Response schema for organization creation"""
    success: bool
    message: str
    user: UserResponse
    tenant: TenantResponse
