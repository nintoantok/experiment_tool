from typing import Dict, Any, List
from app.core.config import settings
from app.integrations.github_integration import GitHubIntegration
from app.domain.validators.github_rules import GitHubValidator, GitHubValidationError


class GitHubMgmtService:
    """
    Service layer for GitHub integration operations.
    Handles business logic and orchestrates GitHub API calls.

    Note: This service does NOT require database session as it only
    interacts with external GitHub API.
    """

    def __init__(self):
        """Initialize GitHub service with settings from environment"""
        self.github_token = settings.github_token
        self.github_base_url = settings.github_base_url

    async def get_repositories(
        self,
        page: int = 1,
        per_page: int = 30
    ) -> Dict[str, Any]:
        """
        Get all repositories for the authenticated GitHub user.

        Business Logic:
        - Validates pagination parameters
        - Validates GitHub token format
        - Fetches repositories from GitHub API
        - Transforms response to match our schema

        Args:
            page: Page number (default: 1)
            per_page: Items per page (default: 30, max: 100)

        Returns:
            Dict with repositories list and metadata

        Raises:
            GitHubValidationError: If validation fails
            Exception: If GitHub API call fails
        """
        # Step 1: Validate pagination
        GitHubValidator.validate_pagination(page, per_page)

        # Step 2: Validate token format
        GitHubValidator.validate_token_format(self.github_token)

        # Step 3: Call GitHub integration
        result = GitHubIntegration.fetch_user_repositories(
            token=self.github_token,
            base_url=self.github_base_url,
            page=page,
            per_page=per_page
        )

        # Step 4: Transform response
        repositories_data = result.get("repositories", [])
        transformed_repos = []

        for repo in repositories_data:
            transformed_repos.append({
                "id": repo.get("id"),
                "name": repo.get("name"),
                "full_name": repo.get("full_name"),
                "description": repo.get("description"),
                "private": repo.get("private", False),
                "default_branch": repo.get("default_branch", "main"),
                "html_url": repo.get("html_url"),
                "updated_at": repo.get("updated_at")
            })

        return {
            "repositories": transformed_repos,
            "total_count": result.get("total_count", len(transformed_repos)),
            "page": page,
            "per_page": per_page
        }

    async def get_repository_branches(
        self,
        owner: str,
        repo: str
    ) -> Dict[str, Any]:
        """
        Get all branches for a specific GitHub repository.

        Business Logic:
        - Validates owner and repo parameters
        - Validates GitHub token format
        - Fetches branches from GitHub API
        - Transforms response to match our schema

        Args:
            owner: Repository owner (username or organization)
            repo: Repository name

        Returns:
            Dict with branches list and metadata

        Raises:
            GitHubValidationError: If validation fails
            Exception: If GitHub API call fails
        """
        # Step 1: Validate repository parameters
        GitHubValidator.validate_repository_params(owner, repo)

        # Step 2: Validate token format
        GitHubValidator.validate_token_format(self.github_token)

        # Step 3: Call GitHub integration
        result = GitHubIntegration.fetch_repository_branches(
            token=self.github_token,
            base_url=self.github_base_url,
            owner=owner,
            repo=repo
        )

        # Step 4: Transform response
        branches_data = result.get("branches", [])
        transformed_branches = []

        for branch in branches_data:
            transformed_branches.append({
                "name": branch.get("name"),
                "protected": branch.get("protected", False)
            })

        return {
            "branches": transformed_branches,
            "total_count": result.get("total_count", len(transformed_branches))
        }
