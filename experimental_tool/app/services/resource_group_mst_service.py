from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession

from app.repository.resource_group_mst_repository import ResourceGroupMstRepository


class ResourceGroupMstService:
    """
    Service layer for Resource Group Master operations.
    Handles business logic and orchestrates repository calls.
    """

    def __init__(self, session: AsyncSession):
        self.session = session
        self.resource_groups_repository = ResourceGroupMstRepository(session)

    async def get_all_resource_groups(
        self,
        tenant_code: str,
        application_code: Optional[str] = None,
        skip: int = 0,
        limit: int = 100
    ) -> Dict[str, Any]:
        """
        Get all resource groups with complete information.

        Business Logic:
        - Enforces tenant isolation
        - Validates pagination parameters
        - Optionally filters by application

        Args:
            tenant_code: Tenant code for isolation (required)
            application_code: Optional application code filter
            skip: Pagination offset
            limit: Page size

        Returns:
            Dict with total count and list of resource groups

        Raises:
            ValueError: If validation fails
        """
        # Basic validation
        if not tenant_code or not tenant_code.strip():
            raise ValueError("tenant_code is required")

        if skip < 0:
            raise ValueError("skip must be >= 0")

        if limit < 1 or limit > 500:
            raise ValueError("limit must be between 1 and 500")

        # Delegate to repository
        return await self.resource_groups_repository.get_all_resource_groups(
            tenant_code=tenant_code,
            application_code=application_code,
            skip=skip,
            limit=limit
        )
