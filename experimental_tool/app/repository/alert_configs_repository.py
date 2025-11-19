"""
User repository with specific user operations
"""

from typing import Optional, List
from uuid import UUID
from datetime import datetime, timezone
from sqlalchemy import select, or_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.alert_config_model import AlertConfigModel
from app.repository.base_repository import BaseRepository
from app.schemas.alert_schemas import CreateAlert
from app.core.enum import DeploymentStatusEnum


class ObsAlertsRepository(BaseRepository[AlertConfigModel]):
    """Repository for AlertConfig operations"""

    def __init__(self, session: AsyncSession):
        super().__init__(AlertConfigModel, session)

    async def check_alert_exists(
        self,
        services_code: str,
        monitoring_policy_code: str
    ) -> Optional[AlertConfigModel]:
        """
        Check if an alert already exists for a service + monitoring policy combination.

        Args:
            services_code: Service code to check
            monitoring_policy_code: Monitoring policy code to check

        Returns:
            AlertConfigModel if exists, None otherwise

        Example:
            existing = await repo.check_alert_exists("service_001", "ec2_cpu_default")
            if existing:
                print(f"Alert already exists with ID: {existing.id}")
        """
        stmt = select(self.model).where(
            self.model.services_mst_code == services_code,
            self.model.monitoring_policy_defaults_ref_code == monitoring_policy_code
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def update_creation_status(
        self,
        alert_id: int,
        status: DeploymentStatusEnum,
        updated_by: Optional[str] = None
    ) -> Optional[AlertConfigModel]:
        """
        Update creation_status and related tracking fields for an alert.

        Args:
            alert_id: Alert ID to update
            status: New deployment status
            updated_by: Email or username of updater (optional)

        Returns:
            Updated AlertConfigModel or None if not found

        Example:
            alert = await repo.update_creation_status(
                alert_id=123,
                status=DeploymentStatusEnum.PR_CREATED,
                updated_by="admin@example.com"
            )
        """
        alert = await self.get_by_id(alert_id)
        if not alert:
            return None

        updates = {
            "creation_status": status,
            "creation_status_updated_at": datetime.now(timezone.utc)
        }
        if updated_by:
            updates["creation_status_updated_by"] = updated_by

        return await self.update(alert, updates)

    async def bulk_update_creation_status(
        self,
        alert_ids: List[int],
        status: DeploymentStatusEnum,
        updated_by: Optional[str] = None
    ) -> None:
        """
        Bulk update creation_status for multiple alerts.

        Used in bulk operations where multiple alerts share the same workflow.

        Args:
            alert_ids: List of alert IDs to update
            status: New deployment status
            updated_by: Email or username of updater (optional)

        Example:
            # Update status for 25 alerts in bulk operation
            await repo.bulk_update_creation_status(
                alert_ids=[1, 2, 3, ..., 25],
                status=DeploymentStatusEnum.PR_CREATED,
                updated_by="admin@example.com"
            )
        """
        values = {
            "creation_status": status,
            "creation_status_updated_at": datetime.now(timezone.utc)
        }
        if updated_by:
            values["creation_status_updated_by"] = updated_by

        stmt = (
            update(self.model)
            .where(self.model.id.in_(alert_ids))
            .values(**values)
        )
        await self.session.execute(stmt)

    async def link_to_gitops_workflow(
        self,
        alert_ids: List[int],
        workflow_id: int
    ) -> None:
        """
        Link multiple alerts to a GitOps workflow.

        Used in bulk operations where multiple alerts share one PR/workflow.

        Args:
            alert_ids: List of alert IDs to link
            workflow_id: GitOps workflow detail ID

        Example:
            # Link 25 alerts to same workflow (bulk operation)
            await repo.link_to_gitops_workflow(
                alert_ids=[1, 2, 3, ..., 25],
                workflow_id=789
            )
        """
        stmt = (
            update(self.model)
            .where(self.model.id.in_(alert_ids))
            .values(gitops_workflow_id=workflow_id)
        )
        await self.session.execute(stmt)

