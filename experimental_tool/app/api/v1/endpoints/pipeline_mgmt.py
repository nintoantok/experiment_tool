"""
Pipeline Management API Endpoints

Handles CI/CD pipeline creation and management operations.
"""

from typing import Tuple
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
import logging

from app.api.dependencies import get_db, get_current_user_and_tenant
from app.db.models.user_mst_model import UserMstModel
from app.db.models.tenants_mst_model import TenantsMstModel
from app.schemas.pipeline_schemas import (
    CreatePipelineRequest,
    CreatePipelineResponse,
    RunPipelineRequest,
    RunPipelineResponse,
    GetPipelinesByServiceRequest,
    GetPipelinesByServiceResponse,
    GetPipelineRunHistoryRequest,
    GetPipelineRunHistoryResponse
)
from app.services.pipeline_mgmt_service import PipelineMgmtService

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/create",
    summary="Create Pipeline",
    response_model=CreatePipelineResponse,
    response_model_exclude_none=True,
    status_code=201
)
async def create_pipeline(
    data: CreatePipelineRequest,
    user_and_tenant: Tuple[UserMstModel, TenantsMstModel] = Depends(get_current_user_and_tenant),
    db: AsyncSession = Depends(get_db)
) -> CreatePipelineResponse:
    """
    Create a new CI/CD pipeline with AWS resources and YAML generation.

    Security:
        - JWT authentication required

    This endpoint performs the following operations:
    1. Validates input and checks for duplicate pipelines
    2. Lookups service and pipeline vendor configuration (hierarchical)
    3. Creates AWS ECR repository for container images
    4. Creates GitHub OIDC IAM role with necessary permissions
    5. Generates GitHub Actions workflow YAML from template
    6. Saves pipeline configuration to database

    **Requirements:**
    - Service must exist and use AWS infrastructure
    - Pipeline vendor must be configured (service → resource group → application → tenant)
    - Language reference must exist and support GitHub Actions
    - AWS vendor account must be configured with valid credentials

    **AWS Resources Created:**
    - ECR Repository: `{tenant}_{region}_{env}_{service}`
    - IAM Role: `GitHubActions_{service_code}_{repo}_{env}`
    - GitHub OIDC Provider (if not exists)

    **Returns:**
    - Pipeline code for reference
    - ECR repository URL for pushing images
    - IAM role ARN for GitHub Actions
    - Generated YAML workflow content

    **Errors:**
    - 400: Validation error or duplicate pipeline
    - 404: Service, language, or vendor configuration not found
    - 500: AWS operation failed or template not found
    """
    try:
        # Extract authenticated user and tenant from JWT
        user, tenant = user_and_tenant

        # DEBUG: Log authenticated access
        print("\n" + "="*80)
        print("🔍 CREATE PIPELINE - AUTHENTICATED ACCESS")
        print(f"   User Code: {user.code}")
        print(f"   Tenant Code: {tenant.code}")
        print(f"   Service Code: {data.service_code}")
        print(f"   Pipeline Name: {data.pipeline_name}")
        print(f"   Environment: {data.environment}")
        print("="*80 + "\n")

        service = PipelineMgmtService(db)
        result = await service.create_pipeline(data)
        return result
    except HTTPException:
        # Re-raise HTTP exceptions from service layer
        raise
    except ValueError as e:
        # Business logic validation errors
        logger.error(f"Validation error in create_pipeline: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        # Unexpected errors
        logger.error(f"Unexpected error in create_pipeline: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while creating the pipeline"
        )


@router.post(
    "/run",
    summary="Run Pipeline",
    response_model=RunPipelineResponse,
    response_model_exclude_none=True,
    status_code=200
)
async def run_pipeline(
    data: RunPipelineRequest,
    user_and_tenant: Tuple[UserMstModel, TenantsMstModel] = Depends(get_current_user_and_tenant),
    db: AsyncSession = Depends(get_db)
) -> RunPipelineResponse:
    """
    Trigger a pipeline run via empty commit.

    Security:
        - JWT authentication required

    This endpoint performs the following operations:
    1. Validates that the pipeline exists and is active
    2. Creates a PipelineRunTrack record with PENDING status
    3. Creates an empty commit on the pipeline's branch
    4. The empty commit triggers the GitHub Actions workflow
    5. Updates the run track with commit SHA

    **How it works:**
    - Creates an empty commit (same tree as parent, new commit message)
    - The commit message includes a timestamp
    - GitHub Actions detects the new commit and runs the workflow
    - The run track record is created BEFORE the commit for tracking

    **Requirements:**
    - Pipeline must exist and be active
    - GitHub token must be configured with 'workflow' scope
    - Repository and branch must exist

    **Returns:**
    - Run tracking code for reference
    - Commit SHA and URL
    - Initial run status (PENDING)
    - Error message if trigger failed

    **Errors:**
    - 400: Pipeline is not active
    - 404: Pipeline not found
    - 500: GitHub API error or commit failed
    """
    try:
        # Extract authenticated user and tenant from JWT
        user, tenant = user_and_tenant

        # DEBUG: Log authenticated access
        print("\n" + "="*80)
        print("🔍 RUN PIPELINE - AUTHENTICATED ACCESS")
        print(f"   User Code: {user.code}")
        print(f"   Tenant Code: {tenant.code}")
        print(f"   Pipeline Code: {data.pipeline_code}")
        print("="*80 + "\n")

        service = PipelineMgmtService(db)
        result = await service.run_pipeline(data.pipeline_code)
        return RunPipelineResponse(**result)
    except HTTPException:
        # Re-raise HTTP exceptions from service layer
        raise
    except ValueError as e:
        # Business logic validation errors
        logger.error(f"Validation error in run_pipeline: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        # Unexpected errors
        logger.error(f"Unexpected error in run_pipeline: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while running the pipeline"
        )


@router.post(
    "/get-pipelines-by-service",
    summary="Get Pipelines by Service",
    response_model=GetPipelinesByServiceResponse,
    status_code=200
)
async def get_pipelines_by_service(
    data: GetPipelinesByServiceRequest,
    user_and_tenant: Tuple[UserMstModel, TenantsMstModel] = Depends(get_current_user_and_tenant),
    db: AsyncSession = Depends(get_db)
) -> GetPipelinesByServiceResponse:
    """
    Fetch all pipelines for a specific service with pagination.

    Security:
        - JWT authentication required

    This endpoint retrieves all pipelines associated with a service and includes
    related data from joined tables:
    - Pipeline vendor information (pipeline agent type)
    - Language reference information (programming language name)

    **Requirements:**
    - Valid service_mst_code

    **Returns:**
    - Total count of pipelines for the service
    - Paginated list of pipeline details including:
      - Environment (dev, staging, prod)
      - Creation timestamp
      - Pipeline name and description
      - Repository URL and branch
      - Folder path (if specified)
      - Pipeline agent type (e.g., GitHub Actions)
      - Programming language

    **Errors:**
    - 400: Validation error (invalid service code)
    - 500: Database error or unexpected failure
    """
    try:
        # Extract authenticated user and tenant from JWT
        user, tenant = user_and_tenant

        # DEBUG: Log authenticated access
        print("\n" + "="*80)
        print("🔍 GET PIPELINES BY SERVICE - AUTHENTICATED ACCESS")
        print(f"   User Code: {user.code}")
        print(f"   Tenant Code: {tenant.code}")
        print(f"   Service Code: {data.service_mst_code}")
        print("="*80 + "\n")

        service = PipelineMgmtService(db)
        result = await service.get_pipelines_by_service(
            service_mst_code=data.service_mst_code,
            skip=data.skip,
            limit=data.limit
        )

        return GetPipelinesByServiceResponse(
            total=result["total"],
            skip=data.skip,
            limit=data.limit,
            pipelines=result["pipelines"]
        )
    except HTTPException:
        # Re-raise HTTP exceptions from service layer
        raise
    except ValueError as e:
        # Business logic validation errors
        logger.error(f"Validation error in get_pipelines_by_service: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        # Unexpected errors
        logger.error(f"Unexpected error in get_pipelines_by_service: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while fetching pipelines"
        )


@router.post(
    "/get-run-history",
    summary="Get Pipeline Run History",
    response_model=GetPipelineRunHistoryResponse,
    status_code=200
)
async def get_pipeline_run_history(
    data: GetPipelineRunHistoryRequest,
    user_and_tenant: Tuple[UserMstModel, TenantsMstModel] = Depends(get_current_user_and_tenant),
    db: AsyncSession = Depends(get_db)
) -> GetPipelineRunHistoryResponse:
    """
    Fetch pipeline run history with optional filtering by pipeline code.

    Security:
        - JWT authentication required

    This endpoint retrieves the execution history of pipeline runs from the
    `pipeline_run_track` table. It supports:
    - Filtering by specific pipeline code
    - Fetching all pipeline runs (when pipeline_mst_code is not provided)
    - Pagination for large result sets

    **Query Parameters:**
    - `pipeline_mst_code` (optional): Filter runs for a specific pipeline
      - If provided: Returns runs for that pipeline only
      - If omitted/null: Returns all pipeline runs across all pipelines
    - `skip` (default: 0): Number of records to skip for pagination
    - `limit` (default: 100, max: 500): Maximum number of records to return

    **Returns:**
    - Total count of runs matching the filter
    - Paginated list of run history including:
      - Run ID and unique run code
      - Pipeline code that was executed
      - Current status (PENDING, RUNNING, COMPLETED, FAILED, etc.)
      - Log URL for viewing execution details
      - Timestamps (created_at, updated_at)
      - GitHub commit SHA and run ID
      - Error message (if run failed)

    **Use Cases:**
    - View all runs for a specific pipeline: Set `pipeline_mst_code`
    - Monitor all pipeline executions: Omit `pipeline_mst_code`
    - Paginate through large history: Use `skip` and `limit`

    **Errors:**
    - 400: Validation error (invalid pipeline code format)
    - 500: Database error or unexpected failure
    """
    try:
        # Extract authenticated user and tenant from JWT
        user, tenant = user_and_tenant

        # DEBUG: Log authenticated access
        print("\n" + "="*80)
        print("🔍 GET PIPELINE RUN HISTORY - AUTHENTICATED ACCESS")
        print(f"   User Code: {user.code}")
        print(f"   Tenant Code: {tenant.code}")
        print(f"   Pipeline Code Filter: {data.pipeline_mst_code if data.pipeline_mst_code else 'All'}")
        print("="*80 + "\n")

        service = PipelineMgmtService(db)
        result = await service.get_pipeline_run_history(
            pipeline_mst_code=data.pipeline_mst_code,
            skip=data.skip,
            limit=data.limit
        )

        return GetPipelineRunHistoryResponse(
            total=result["total"],
            skip=data.skip,
            limit=data.limit,
            runs=result["runs"]
        )
    except HTTPException:
        # Re-raise HTTP exceptions from service layer
        raise
    except ValueError as e:
        # Business logic validation errors
        logger.error(f"Validation error in get_pipeline_run_history: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        # Unexpected errors
        logger.error(f"Unexpected error in get_pipeline_run_history: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while fetching pipeline run history"
        )
