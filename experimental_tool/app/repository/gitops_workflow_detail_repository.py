"""
GitOps Workflow Detail repository with specific workflow operations
"""

from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.gitops_workflow_detail_model import GitopsWorkflowDetailModel
from app.repository.base_repository import BaseRepository


class GitopsWorkflowDetailRepository(BaseRepository[GitopsWorkflowDetailModel]):
    """
    Repository for GitOps Workflow Detail operations.

    Handles CRUD operations for tracking GitHub PRs and workflow executions.
    """

    def __init__(self, session: AsyncSession):
        super().__init__(GitopsWorkflowDetailModel, session)

    async def get_by_pr_number(self, pr_number: int) -> Optional[GitopsWorkflowDetailModel]:
        """
        Get workflow detail by GitHub PR number.

        Args:
            pr_number: GitHub pull request number

        Returns:
            GitopsWorkflowDetailModel if found, None otherwise

        Example:
            workflow = await repo.get_by_pr_number(456)
            if workflow:
                print(f"PR #{workflow.pr_number} has {len(workflow.alert_configs)} alerts")
        """
        stmt = select(self.model).where(self.model.pr_number == pr_number)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_workflow_run_id(
        self,
        workflow_run_id: str
    ) -> Optional[GitopsWorkflowDetailModel]:
        """
        Get workflow detail by GitHub Actions workflow run ID.

        Args:
            workflow_run_id: GitHub Actions workflow run ID

        Returns:
            GitopsWorkflowDetailModel if found, None otherwise

        Example:
            workflow = await repo.get_by_workflow_run_id("98765432")
            if workflow:
                print(f"Workflow started at: {workflow.run_initiated_at}")
        """
        stmt = select(self.model).where(
            self.model.workflow_run_id == workflow_run_id
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_git_commit_sha(
        self,
        commit_sha: str
    ) -> Optional[GitopsWorkflowDetailModel]:
        """
        Get workflow detail by Git commit SHA.

        Args:
            commit_sha: Git commit SHA

        Returns:
            GitopsWorkflowDetailModel if found, None otherwise

        Example:
            workflow = await repo.get_by_git_commit_sha("a1b2c3d4...")
            if workflow:
                print(f"Commit deployed via PR #{workflow.pr_number}")
        """
        stmt = select(self.model).where(self.model.git_commit_sha == commit_sha)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_id(self, workflow_id: int) -> Optional[GitopsWorkflowDetailModel]:
        """
        Get GitOps workflow by ID.

        Args:
            workflow_id: Workflow ID

        Returns:
            GitopsWorkflowDetailModel if found, None otherwise

        Example:
            workflow = await repo.get_by_id(42)
            if workflow:
                print(f"PR #{workflow.pr_number}: {workflow.pr_url}")
        """
        stmt = select(self.model).where(self.model.id == workflow_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
