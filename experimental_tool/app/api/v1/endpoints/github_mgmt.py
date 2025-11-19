from typing import Tuple
from fastapi import APIRouter, HTTPException, Query, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db, get_current_user_and_tenant
from app.db.models.user_mst_model import UserMstModel
from app.db.models.tenants_mst_model import TenantsMstModel
from app.services.github_mgmt_service import GitHubMgmtService
from app.domain.validators.github_rules import GitHubValidationError
from app.schemas.github_schemas import (
    RepositoriesListResponse,
    BranchesListResponse
)

router = APIRouter()


@router.get("/repositories", response_model=RepositoriesListResponse, summary="Get GitHub Repositories")
async def get_repositories(
    page: int = Query(default=1, ge=1, description="Page number (minimum 1)"),
    per_page: int = Query(default=30, ge=1, le=100, description="Items per page (1-100)"),
    user_and_tenant: Tuple[UserMstModel, TenantsMstModel] = Depends(get_current_user_and_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Get all repositories for the authenticated GitHub user.

    Security:
        - JWT authentication required

    This endpoint fetches repositories from GitHub API using the token configured
    in environment variables. No database interaction - pure API proxy.

    Query Parameters:
        - page (optional): Page number for pagination (default: 1)
        - per_page (optional): Number of repositories per page (default: 30, max: 100)

    Response:
        - repositories: List of repository objects with:
            - id: GitHub repository ID
            - name: Repository name
            - full_name: Full name (owner/repo)
            - description: Repository description
            - private: Whether repository is private
            - default_branch: Default branch name
            - html_url: Repository URL
            - updated_at: Last updated timestamp
        - total_count: Total number of repositories returned
        - page: Current page number
        - per_page: Items per page

    Raises:
        400: Validation error (invalid pagination parameters)
        401: Invalid or expired GitHub token
        403: GitHub API rate limit exceeded or insufficient permissions
        500: Internal server error or GitHub API error

    Examples:
        # Get first page of repositories (default 30 per page)
        GET /api/v1/github/repositories

        # Get second page with 50 repositories per page
        GET /api/v1/github/repositories?page=2&per_page=50

        Response: {
            "repositories": [
                {
                    "id": 123456,
                    "name": "my-repo",
                    "full_name": "username/my-repo",
                    "description": "My awesome repository",
                    "private": false,
                    "default_branch": "main",
                    "html_url": "https://github.com/username/my-repo",
                    "updated_at": "2025-01-15T10:30:00Z"
                }
            ],
            "total_count": 1,
            "page": 1,
            "per_page": 30
        }
    """
    try:
        # Extract authenticated user and tenant from JWT
        user, tenant = user_and_tenant

        # DEBUG: Log authenticated access
        print("\n" + "="*80)
        print("🔍 GET GITHUB REPOSITORIES - AUTHENTICATED ACCESS")
        print(f"   User Code: {user.code}")
        print(f"   Tenant Code: {tenant.code}")
        print(f"   Page: {page}, Per Page: {per_page}")
        print("="*80 + "\n")

        # Initialize service (no db session needed)
        service = GitHubMgmtService()

        # Call service
        result = await service.get_repositories(page=page, per_page=per_page)

        return result
    except HTTPException:
        raise
    except GitHubValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        error_message = str(e)

        # Map specific GitHub errors to appropriate HTTP status codes
        if "authentication failed" in error_message.lower() or "invalid" in error_message.lower():
            raise HTTPException(status_code=401, detail=error_message)
        elif "rate limit" in error_message.lower() or "insufficient permissions" in error_message.lower():
            raise HTTPException(status_code=403, detail=error_message)
        else:
            raise HTTPException(status_code=500, detail=f"Failed to fetch repositories: {error_message}")


@router.get("/repositories/{owner}/{repo}/branches", response_model=BranchesListResponse, summary="Get Repository Branches")
async def get_repository_branches(
    owner: str,
    repo: str,
    user_and_tenant: Tuple[UserMstModel, TenantsMstModel] = Depends(get_current_user_and_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Get all branches for a specific GitHub repository.

    Security:
        - JWT authentication required

    This endpoint fetches branches from GitHub API using the token configured
    in environment variables. No database interaction - pure API proxy.

    Path Parameters:
        - owner (required): Repository owner (username or organization)
        - repo (required): Repository name

    Response:
        - branches: List of branch objects with:
            - name: Branch name
            - commit: Latest commit information
                - sha: Commit SHA
            - protected: Whether branch is protected
        - total_count: Total number of branches

    Raises:
        400: Validation error (invalid owner/repo parameters)
        401: Invalid or expired GitHub token
        403: GitHub API rate limit exceeded or insufficient permissions
        404: Repository not found or no access
        500: Internal server error or GitHub API error

    Examples:
        # Get branches for a repository
        GET /api/v1/github/repositories/octocat/Hello-World/branches

        Response: {
            "branches": [
                {
                    "name": "main",
                    "commit": {
                        "sha": "abc123def456..."
                    },
                    "protected": true
                },
                {
                    "name": "develop",
                    "commit": {
                        "sha": "def456abc123..."
                    },
                    "protected": false
                }
            ],
            "total_count": 2
        }
    """
    try:
        # Extract authenticated user and tenant from JWT
        user, tenant = user_and_tenant

        # DEBUG: Log authenticated access
        print("\n" + "="*80)
        print("🔍 GET REPOSITORY BRANCHES - AUTHENTICATED ACCESS")
        print(f"   User Code: {user.code}")
        print(f"   Tenant Code: {tenant.code}")
        print(f"   Repository: {owner}/{repo}")
        print("="*80 + "\n")

        # Initialize service (no db session needed)
        service = GitHubMgmtService()

        # Call service
        result = await service.get_repository_branches(owner=owner, repo=repo)

        return result
    except HTTPException:
        raise
    except GitHubValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        error_message = str(e)

        # Map specific GitHub errors to appropriate HTTP status codes
        if "authentication failed" in error_message.lower() or "invalid" in error_message.lower():
            raise HTTPException(status_code=401, detail=error_message)
        elif "rate limit" in error_message.lower() or "insufficient permissions" in error_message.lower():
            raise HTTPException(status_code=403, detail=error_message)
        elif "not found" in error_message.lower():
            raise HTTPException(status_code=404, detail=error_message)
        else:
            raise HTTPException(status_code=500, detail=f"Failed to fetch branches: {error_message}")
