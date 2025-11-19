from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from datetime import datetime


class RepositoryItem(BaseModel):
    """Individual repository item from GitHub"""
    id: int = Field(..., description="GitHub repository ID")
    name: str = Field(..., description="Repository name")
    full_name: str = Field(..., description="Full repository name (owner/repo)")
    description: Optional[str] = Field(None, description="Repository description")
    private: bool = Field(..., description="Whether repository is private")
    default_branch: str = Field(..., description="Default branch name (usually 'main' or 'master')")
    html_url: str = Field(..., description="Repository URL")
    updated_at: str = Field(..., description="Last updated timestamp")


class RepositoriesListResponse(BaseModel):
    """Response for repositories list endpoint"""
    repositories: List[RepositoryItem] = Field(default=[], description="List of repositories")
    total_count: int = Field(..., description="Total number of repositories returned")
    page: int = Field(..., description="Current page number")
    per_page: int = Field(..., description="Number of items per page")


class BranchCommit(BaseModel):
    """Commit information for a branch"""
    sha: str = Field(..., description="Commit SHA")


class BranchItem(BaseModel):
    """Individual branch item from GitHub"""
    name: str = Field(..., description="Branch name")
    protected: bool = Field(..., description="Whether branch is protected")


class BranchesListResponse(BaseModel):
    """Response for branches list endpoint"""
    branches: List[BranchItem] = Field(default=[], description="List of branches")
    total_count: int = Field(..., description="Total number of branches")


class CommitTerragruntRequest(BaseModel):
    """
    Request for committing a terragrunt file to GitHub

    Note: tenant is NOT included in request - it's automatically extracted
    from JWT authentication and passed separately to the service layer.
    """
    terragrunt_content: str = Field(..., description="Terragrunt HCL file content", min_length=1)
    environment: str = Field(..., description="Environment name (e.g., dev, staging, prod)", min_length=1)
    github_repository: str = Field(..., description="GitHub repository in format 'owner/repo'", min_length=1)
    branch_name: str = Field(..., description="Target branch name", min_length=1)
    commit_message: Optional[str] = Field(None, description="Custom commit message (auto-generated if not provided)")
    resource_type: Optional[str] = Field(None, description="Resource type folder name (e.g., s3-bucket, sqs). If not provided, uses INFRA_RESOURCE_TYPE from config")
    parameters: Optional[Dict[str, Any]] = Field(None, description="Service-specific parameters (e.g., for gateway: api_name, method, route)")
    product_name: Optional[str] = Field(None, description="Product name for PR workflow path construction (required for datadog/gateway)")
    product_code: Optional[str] = Field(None, description="Product/application code (used as application_code for infrastructure resources)")
    resource_group_code: Optional[str] = Field(None, description="Resource group code (optional, used for infrastructure resources)")
    region: Optional[str] = Field(None, description="Region for PR workflow path construction (required for datadog/gateway)")
    infra_vendor: Optional[str] = Field(None, description="Infrastructure vendor for chat context (aws/gcp/azure/on_prem)")
    service_code: Optional[str] = Field(None, description="Service code for chat context (optional)")


class CommitTerragruntResponse(BaseModel):
    """Response for terragrunt commit operation"""
    success: bool = Field(..., description="Whether the commit was successful")
    commit_sha: Optional[str] = Field(None, description="Git commit SHA")
    file_path: str = Field(..., description="Path where file was committed")
    commit_url: Optional[str] = Field(None, description="URL to view the commit")
    html_url: Optional[str] = Field(None, description="URL to view the file")
    message: str = Field(..., description="Result message")
