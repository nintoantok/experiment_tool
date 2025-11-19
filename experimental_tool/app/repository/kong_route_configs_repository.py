"""
Kong Route Config repository with specific route operations
"""

from typing import Optional, List
from datetime import datetime, timezone
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.kong_route_config_model import KongRouteConfigModel
from app.repository.base_repository import BaseRepository
from app.core.enum import DeploymentStatusEnum


class KongRouteConfigsRepository(BaseRepository[KongRouteConfigModel]):
    """Repository for KongRouteConfig operations"""

    def __init__(self, session: AsyncSession):
        super().__init__(KongRouteConfigModel, session)

    async def check_route_exists(
        self,
        api_name: str,
        http_method: str,
        route_path: str,
        services_code: Optional[str] = None
    ) -> Optional[KongRouteConfigModel]:
        """
        Check if a route already exists for given API, method, and path.

        Args:
            api_name: API identifier in kong_configs
            http_method: HTTP method (GET, POST, etc.)
            route_path: Kong route pattern
            services_code: Optional service code (for service-specific routes)

        Returns:
            KongRouteConfigModel if exists, None otherwise

        Example:
            existing = await repo.check_route_exists(
                api_name="user_api",
                http_method="GET",
                route_path="~/api/v1/users$"
            )
        """
        stmt = select(self.model).where(
            self.model.api_name == api_name,
            self.model.http_method == http_method,
            self.model.route_path == route_path
        )

        if services_code:
            stmt = stmt.where(self.model.services_mst_code == services_code)

        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def update_creation_status(
        self,
        route_id: int,
        status: DeploymentStatusEnum,
        updated_by: Optional[str] = None
    ) -> Optional[KongRouteConfigModel]:
        """
        Update creation_status and related tracking fields for a route.

        Args:
            route_id: Route ID to update
            status: New deployment status
            updated_by: Email or username of updater (optional)

        Returns:
            Updated KongRouteConfigModel or None if not found

        Example:
            route = await repo.update_creation_status(
                route_id=123,
                status=DeploymentStatusEnum.PR_CREATED,
                updated_by="admin@example.com"
            )
        """
        route = await self.get_by_id(route_id)
        if not route:
            return None

        updates = {
            "creation_status": status,
            "creation_status_updated_at": datetime.now(timezone.utc)
        }
        if updated_by:
            updates["creation_status_updated_by"] = updated_by

        return await self.update(route, updates)

    async def link_to_gitops_workflow(
        self,
        route_ids: List[int],
        workflow_id: int
    ) -> None:
        """
        Link multiple routes to a GitOps workflow.

        Used when multiple routes share one PR/workflow.

        Args:
            route_ids: List of route IDs to link
            workflow_id: GitOps workflow detail ID

        Example:
            # Link multiple routes to same workflow
            await repo.link_to_gitops_workflow(
                route_ids=[1, 2, 3],
                workflow_id=789
            )
        """
        stmt = (
            update(self.model)
            .where(self.model.id.in_(route_ids))
            .values(gitops_workflow_id=workflow_id)
        )
        await self.session.execute(stmt)

    async def update_resource_identifier(
        self,
        route_id: int,
        resource_identifier: str
    ) -> Optional[KongRouteConfigModel]:
        """
        Update resource_identifier after Kong route is created.

        Args:
            route_id: Route ID to update
            resource_identifier: Kong route ID from vendor

        Returns:
            Updated KongRouteConfigModel or None if not found

        Example:
            route = await repo.update_resource_identifier(
                route_id=123,
                resource_identifier="kong-route-abc123"
            )
        """
        route = await self.get_by_id(route_id)
        if not route:
            return None

        return await self.update(route, {"resource_identifier": resource_identifier})
