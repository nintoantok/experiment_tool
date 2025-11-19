"""
Secrets and Parameters Management Schemas

Generic Pydantic schemas for secrets and parameters management across multiple vendors (AWS, GCP, Azure).
These schemas provide request validation and response serialization for the secrets management API.
"""

from pydantic import BaseModel, Field
from typing import Optional, Dict, Any, List


# ==================== Request Schemas ====================

class GetServiceSecretsRequest(BaseModel):
    """Request schema for getting all secrets and parameters for a service"""
    environment: str = Field("prod", description="Environment (dev, staging, prod)")
    resource_type: Optional[str] = Field(None, description="Filter by type (secret or parameter)")


class LinkExistingSecretRequest(BaseModel):
    """Request schema for linking an existing secret from cloud vendor"""
    service_code: str = Field(..., description="Service code")
    secret_name: str = Field(
        ...,
        description="Secret name in cloud vendor (will also be used as resource path)"
    )
    environment: str = Field("prod", description="Environment (default: prod)")


class CreateSecretRequest(BaseModel):
    """Request schema for creating a new secret in cloud vendor"""
    service_code: str = Field(..., description="Service code")
    secret_name: str = Field(..., description="Secret name (will also be used as resource path)")
    secret_value: Dict[str, Any] = Field(
        ...,
        description="Secret key-value pairs (e.g., {'api_key': 'value', 'api_secret': 'value'}) or string"
    )
    tags: Optional[List[Dict[str, str]]] = Field(
        None,
        description="Optional tags in format [{'Key': 'Environment', 'Value': 'prod'}]"
    )
    environment: str = Field("prod", description="Environment (default: prod)")


class UpdateSecretRequest(BaseModel):
    """Request schema for updating secret values"""
    secret_value: Dict[str, Any] = Field(..., description="Updated secret key-value pairs")


class LinkExistingParameterRequest(BaseModel):
    """Request schema for linking an existing parameter from cloud vendor"""
    service_code: str = Field(..., description="Service code")
    parameter_name: str = Field(
        ...,
        description="Full parameter path in AWS (will also be used as resource path)"
    )
    environment: str = Field("prod", description="Environment (default: prod)")


class CreateParameterRequest(BaseModel):
    """Request schema for creating a new parameter in cloud vendor"""
    service_code: str = Field(..., description="Service code")
    parameter_name: str = Field(..., description="Parameter name (will also be used as resource path)")
    parameter_value: str = Field(..., description="Parameter value")
    parameter_type: str = Field(
        "String",
        description="Parameter type (AWS: String/StringList/SecureString)"
    )
    tags: Optional[List[Dict[str, str]]] = Field(
        None,
        description="Optional tags"
    )
    environment: str = Field("prod", description="Environment (default: prod)")


class UpdateParameterRequest(BaseModel):
    """Request schema for updating parameter value"""
    parameter_value: str = Field(..., description="Updated parameter value")
    description: Optional[str] = Field(None, description="Optional updated description")


# ==================== Response Item Schemas ====================

class SecretResourceItem(BaseModel):
    """Individual secret resource metadata"""
    id: int = Field(..., description="Database record ID")
    code: str = Field(..., description="Unique record code")
    name: Optional[str] = Field(None, description="Display name")
    type: str = Field(..., description="Resource type (secret)")
    vendor: str = Field(..., description="Cloud vendor (aws, gcp, azure)")
    resource_path: str = Field(..., description="Full vendor-specific path")
    resource_identifier: str = Field(..., description="Vendor-specific identifier (ARN, resource name, URI)")
    environment: str = Field(..., description="Environment (dev, staging, prod)")
    is_deleted: bool = Field(..., description="True if deleted in vendor but tracked in DB")
    created_at: Optional[str] = Field(None, description="Creation timestamp (ISO format)")
    updated_at: Optional[str] = Field(None, description="Last update timestamp (ISO format)")
    description: Optional[str] = Field(None, description="Description")


class ParameterResourceItem(BaseModel):
    """Individual parameter resource metadata"""
    id: int = Field(..., description="Database record ID")
    code: str = Field(..., description="Unique record code")
    name: Optional[str] = Field(None, description="Display name")
    type: str = Field(..., description="Resource type (parameter)")
    vendor: str = Field(..., description="Cloud vendor (aws, gcp, azure)")
    parameter_type: Optional[str] = Field(None, description="Parameter type (String, StringList, SecureString)")
    resource_path: str = Field(..., description="Full vendor-specific path")
    resource_identifier: str = Field(..., description="Vendor-specific identifier (ARN, resource name, URI)")
    environment: str = Field(..., description="Environment (dev, staging, prod)")
    is_deleted: bool = Field(..., description="True if deleted in vendor but tracked in DB")
    created_at: Optional[str] = Field(None, description="Creation timestamp (ISO format)")
    updated_at: Optional[str] = Field(None, description="Last update timestamp (ISO format)")
    description: Optional[str] = Field(None, description="Description")


class ServiceInfo(BaseModel):
    """Service information in response"""
    code: str = Field(..., description="Service code")
    name: str = Field(..., description="Service name")
    vendor: str = Field(..., description="Cloud vendor")
    tenant_code: str = Field(..., description="Tenant code")
    tenant_name: Optional[str] = Field(None, description="Tenant name")
    application_code: str = Field(..., description="Application code")
    environment: str = Field(..., description="Environment")
    region: str = Field(..., description="Region")


# ==================== Response Schemas ====================

class GetServiceSecretsResponse(BaseModel):
    """Response schema for getting all secrets and parameters for a service"""
    status: str = Field(..., description="Response status (success, error)")
    service: ServiceInfo = Field(..., description="Service information")
    secrets: List[SecretResourceItem] = Field(default=[], description="List of secret resources")
    parameters: List[ParameterResourceItem] = Field(default=[], description="List of parameter resources")
    has_configuration: bool = Field(..., description="True if any secrets/parameters configured")
    total_secrets: int = Field(..., description="Total number of secrets")
    total_parameters: int = Field(..., description="Total number of parameters")


class LinkExistingSecretResponse(BaseModel):
    """Response schema for linking existing secret"""
    status: str = Field(..., description="Response status (success, error)")
    message: str = Field(..., description="Success or error message")
    secret: SecretResourceItem = Field(..., description="Linked secret metadata")


class CreateSecretResponse(BaseModel):
    """Response schema for creating new secret"""
    status: str = Field(..., description="Response status (success, error)")
    message: str = Field(..., description="Success or error message")
    secret: SecretResourceItem = Field(..., description="Created secret metadata")


class GetSecretValuesResponse(BaseModel):
    """Response schema for getting secret values"""
    status: str = Field(..., description="Response status (success, error)")
    secret: Dict[str, Any] = Field(..., description="Secret metadata and values")


class UpdateSecretResponse(BaseModel):
    """Response schema for updating secret"""
    status: str = Field(..., description="Response status (success, error)")
    message: str = Field(..., description="Success or error message")
    secret: Dict[str, Any] = Field(..., description="Updated secret metadata")


class LinkExistingParameterResponse(BaseModel):
    """Response schema for linking existing parameter"""
    status: str = Field(..., description="Response status (success, error)")
    message: str = Field(..., description="Success or error message")
    parameter: ParameterResourceItem = Field(..., description="Linked parameter metadata")


class CreateParameterResponse(BaseModel):
    """Response schema for creating new parameter"""
    status: str = Field(..., description="Response status (success, error)")
    message: str = Field(..., description="Success or error message")
    parameter: ParameterResourceItem = Field(..., description="Created parameter metadata")


class GetParameterValueResponse(BaseModel):
    """Response schema for getting parameter value"""
    status: str = Field(..., description="Response status (success, error)")
    parameter: Dict[str, Any] = Field(..., description="Parameter metadata and value")


class UpdateParameterResponse(BaseModel):
    """Response schema for updating parameter"""
    status: str = Field(..., description="Response status (success, error)")
    message: str = Field(..., description="Success or error message")
    parameter: Dict[str, Any] = Field(..., description="Updated parameter metadata")
