"""
Pipeline Management Schemas

This module contains Pydantic schemas for pipeline management API endpoints.
These schemas are used for request validation and response serialization.
"""

from pydantic import BaseModel, Field, field_validator
from typing import Optional, List, Dict
from datetime import datetime
from enum import Enum
from app.core.enum import EnvironmentEnum, PipelineAgentEnum


class DeploymentStatus(str, Enum):
    """Deployment status enumeration"""
    SUCCESS = "success"
    FAILED = "failed"
    IN_PROGRESS = "in_progress"
    PENDING = "pending"


class Environment(str, Enum):
    """Environment enumeration"""
    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"


class CreatePipelineRequest(BaseModel):
    """Request schema for creating a new pipeline"""

    service_code: str = Field(
        ...,
        description="Service code from services_mst",
        min_length=1,
        max_length=100
    )

    pipeline_name: str = Field(
        ...,
        description="Human-readable name for the pipeline",
        min_length=1,
        max_length=255
    )

    github_repository: str = Field(
        ...,
        description="GitHub repository in format: org/repo",
        min_length=1,
        max_length=500
    )

    branch_name: str = Field(
        ...,
        description="Git branch name (e.g., main, develop)",
        min_length=1,
        max_length=100
    )

    folder: Optional[str] = Field(
        None,
        description="Optional folder/directory path within repo (e.g., 'services/payment-api')",
        max_length=500
    )

    language_code: str = Field(
        ...,
        description="Language reference code from language_ref table",
        min_length=1,
        max_length=100
    )

    environment: EnvironmentEnum = Field(
        ...,
        description="Deployment environment (dev, staging, prod)"
    )

    # Deployment configuration (optional, for ECS and EC2 deployments)
    cpu: Optional[str] = Field(
        None,
        description="CPU units for ECS tasks (e.g., '256', '512', '1024'). Required for ECS deployments."
    )

    memory: Optional[str] = Field(
        None,
        description="Memory for ECS tasks in MiB (e.g., '512', '1024', '2048'). Required for ECS deployments."
    )

    container_port: Optional[int] = Field(
        None,
        description="Container port for ECS tasks (e.g., 8080, 3000). Required for ECS deployments.",
        ge=1,
        le=65535
    )

    @field_validator("service_code")
    @classmethod
    def validate_service_code(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("service_code cannot be empty or whitespace")
        return v.strip()

    @field_validator("pipeline_name")
    @classmethod
    def validate_pipeline_name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("pipeline_name cannot be empty or whitespace")
        return v.strip()

    @field_validator("github_repository")
    @classmethod
    def validate_github_repository(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("github_repository cannot be empty")
        return v

    @field_validator("branch_name")
    @classmethod
    def validate_branch_name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("branch_name cannot be empty or whitespace")
        return v.strip()

    @field_validator("folder")
    @classmethod
    def validate_folder(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        return v

    @field_validator("language_code")
    @classmethod
    def validate_language_code(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("language_code cannot be empty or whitespace")
        return v.strip()


class CreatePipelineResponse(BaseModel):
    """Response schema for pipeline creation"""

    status: str = Field(
        ...,
        description="Operation status (e.g., 'success', 'partial')"
    )

    message: str = Field(
        ...,
        description="Human-readable message describing the result"
    )

    pipeline_code: str = Field(
        ...,
        description="Generated pipeline code"
    )

    ecr_repo_url: str = Field(
        ...,
        description="AWS ECR repository URI"
    )

    iam_role_arn: str = Field(
        ...,
        description="AWS IAM role ARN for GitHub Actions"
    )

    yaml_content: str = Field(
        ...,
        description="Generated GitHub Actions workflow YAML content"
    )

    github_commit_sha: Optional[str] = Field(
        None,
        description="GitHub commit SHA after pushing workflow file (null if commit failed)"
    )

    workflow_file_path: Optional[str] = Field(
        None,
        description="Path to the workflow file in the repository (e.g., .github/workflows/deploy-service-prod.yml)"
    )

    github_commit_url: Optional[str] = Field(
        None,
        description="Direct URL to view the GitHub commit"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "status": "success",
                "message": "Pipeline created successfully",
                "pipeline_code": "pipeline_01",
                "ecr_repo_url": "123456789012.dkr.ecr.us-east-1.amazonaws.com/acme_us-east-1_prod_payment-api",
                "iam_role_arn": "arn:aws:iam::123456789012:role/GitHubActions_payment_api_acme-payment-service_prod",
                "yaml_content": "name: Deploy Payment API to Production\n...",
                "github_commit_sha": "a1b2c3d4e5f6g7h8i9j0",
                "workflow_file_path": ".github/workflows/deploy-payment-api-prod.yml",
                "github_commit_url": "https://github.com/owner/repo/commit/a1b2c3d4e5f6g7h8i9j0"
            }
        }


class GetAllPipelinesRequest(BaseModel):
    """Request schema for getting all pipelines"""
    skip: int = Field(default=0, ge=0, description="Number of records to skip")
    limit: int = Field(default=100, ge=1, le=500, description="Maximum number of records to return")
    environment: Optional[Environment] = Field(None, description="Filter by environment")
    language: Optional[str] = Field(None, description="Filter by programming language")
    deployment_status: Optional[DeploymentStatus] = Field(None, description="Filter by deployment status")


class PipelineListItem(BaseModel):
    """Individual pipeline item in the list"""
    id: int = Field(..., description="Pipeline ID")
    name: str = Field(..., description="Pipeline name")
    environment: str = Field(..., description="Deployment environment")
    last_deployment: str = Field(..., description="Last deployment timestamp (ISO format)")
    deployment_status: str = Field(..., description="Current deployment status")
    build_logs: str = Field(..., description="URL to build logs")
    repo: str = Field(..., description="Repository URL")
    branch: str = Field(..., description="Git branch name")
    language: str = Field(..., description="Programming language")
    version: str = Field(..., description="Language version")
    deployment_number: int = Field(..., description="Number of deployments")


class GetAllPipelinesResponse(BaseModel):
    """Response schema for getting all pipelines"""
    total: int = Field(..., description="Total number of pipelines")
    skip: int = Field(..., description="Number of records skipped")
    limit: int = Field(..., description="Maximum number of records returned")
    pipelines: List[PipelineListItem] = Field(default=[], description="List of pipelines")


class LanguagesResponse(BaseModel):
    """Response schema for supported languages"""
    languages: List[str] = Field(..., description="List of supported programming languages")


class LanguageVersionsResponse(BaseModel):
    """Response schema for language versions"""
    language: str = Field(..., description="Programming language")
    versions: List[str] = Field(..., description="List of supported versions for the language")


class RepositoriesResponse(BaseModel):
    """Response schema for available repositories"""
    repositories: List[str] = Field(..., description="List of available GitHub repositories")


class BranchesResponse(BaseModel):
    """Response schema for available branches"""
    branches: List[str] = Field(..., description="List of available Git branches")


class RunPipelineRequest(BaseModel):
    """Request schema for triggering/running a pipeline"""
    pipeline_code: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Unique code of the pipeline to run"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "pipeline_code": "pipeline_payment_prod_main"
            }
        }


class RunPipelineResponse(BaseModel):
    """Response schema for running a pipeline"""
    status: str = Field(..., description="Status of the operation (success/error)")
    message: str = Field(..., description="Descriptive message about the operation")

    run_code: str = Field(
        ...,
        description="Unique code for this pipeline run"
    )

    run_status: str = Field(
        ...,
        description="Initial status of the pipeline run (PENDING, RUNNING, etc.)"
    )

    commit_sha: Optional[str] = Field(
        None,
        description="GitHub commit SHA that triggered the pipeline"
    )

    commit_url: Optional[str] = Field(
        None,
        description="URL to view the commit on GitHub"
    )

    log_url: Optional[str] = Field(
        None,
        description="URL to view the pipeline execution logs (if available)"
    )

    error_message: Optional[str] = Field(
        None,
        description="Error message if the trigger failed"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "status": "success",
                "message": "Pipeline run triggered successfully",
                "run_code": "pipeline_payment_prod_main_run_1730793600",
                "run_status": "PENDING",
                "commit_sha": "a1b2c3d4e5f6g7h8i9j0",
                "commit_url": "https://github.com/owner/repo/commit/a1b2c3d4e5f6g7h8i9j0",
                "log_url": None,
                "error_message": None
            }
        }


class GetPipelinesByServiceRequest(BaseModel):
    """Request schema for fetching pipelines by service"""
    service_mst_code: str = Field(
        ...,
        description="Service code to filter pipelines",
        min_length=1,
        max_length=100
    )
    skip: int = Field(
        default=0,
        ge=0,
        description="Number of records to skip for pagination"
    )
    limit: int = Field(
        default=100,
        ge=1,
        le=500,
        description="Maximum number of records to return"
    )

    @field_validator("service_mst_code")
    @classmethod
    def validate_service_code(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("service_mst_code cannot be empty or whitespace")
        return v.strip()


class PipelineDetailItem(BaseModel):
    """Individual pipeline detail item"""
    environment: str = Field(..., description="Deployment environment (dev, staging, prod)")
    created_at: datetime = Field(..., description="Pipeline creation timestamp")
    name: str = Field(..., description="Pipeline name")
    code: str = Field(..., description="Pipeline code")
    description: Optional[str] = Field(None, description="Pipeline description")
    repo_url: str = Field(..., description="Repository URL")
    repo_branch: str = Field(..., description="Repository branch")
    folder: Optional[str] = Field(None, description="Folder path within repository")
    pipeline_agent: str = Field(..., description="Pipeline agent type (e.g., GitHub Actions, Jenkins)")
    language: str = Field(..., description="Programming language name")
    last_deploy_time: Optional[datetime] = Field(None, description="Timestamp of the most recent pipeline run")
    last_deploy_status: Optional[str] = Field(None, description="Status of the most recent pipeline run (PENDING, RUNNING, COMPLETED, FAILED, etc.)")

    class Config:
        from_attributes = True


class GetPipelinesByServiceResponse(BaseModel):
    """Response schema for fetching pipelines by service"""
    total: int = Field(..., description="Total number of pipelines for the service")
    skip: int = Field(..., description="Number of records skipped")
    limit: int = Field(..., description="Maximum number of records returned")
    pipelines: List[PipelineDetailItem] = Field(default=[], description="List of pipeline details")


class GetPipelineRunHistoryRequest(BaseModel):
    """Request schema for fetching pipeline run history"""
    pipeline_mst_code: Optional[str] = Field(
        None,
        description="Pipeline code to filter runs (if not provided, returns all runs)",
        min_length=1,
        max_length=100
    )
    skip: int = Field(
        default=0,
        ge=0,
        description="Number of records to skip for pagination"
    )
    limit: int = Field(
        default=100,
        ge=1,
        le=500,
        description="Maximum number of records to return"
    )

    @field_validator("pipeline_mst_code")
    @classmethod
    def validate_pipeline_code(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        return v


class PipelineRunHistoryItem(BaseModel):
    """Individual pipeline run history item"""
    id: int = Field(..., description="Run ID")
    pipeline_mst_code: str = Field(..., description="Pipeline code")
    code: str = Field(..., description="Unique run code")
    status: str = Field(..., description="Run status (PENDING, RUNNING, COMPLETED, FAILED, etc.)")
    log_url: Optional[str] = Field(None, description="URL to view the pipeline execution logs")
    created_at: datetime = Field(..., description="Run creation timestamp")
    updated_at: Optional[datetime] = Field(None, description="Last update timestamp")
    commit_sha: Optional[str] = Field(None, description="GitHub commit SHA that triggered the run")
    github_run_id: Optional[str] = Field(None, description="GitHub Actions run ID")
    error_message: Optional[str] = Field(None, description="Error message if run failed")

    class Config:
        from_attributes = True


class GetPipelineRunHistoryResponse(BaseModel):
    """Response schema for fetching pipeline run history"""
    total: int = Field(..., description="Total number of pipeline runs")
    skip: int = Field(..., description="Number of records skipped")
    limit: int = Field(..., description="Maximum number of records returned")
    runs: List[PipelineRunHistoryItem] = Field(default=[], description="List of pipeline run history")