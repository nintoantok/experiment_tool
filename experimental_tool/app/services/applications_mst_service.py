from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession

from app.repository.applications_mst_repository import ApplicationsMstRepository
from app.repository.tenants_mst_repository import TenantsMstRepository
from app.repository.resource_group_mst_repository import ResourceGroupMstRepository
from app.domain.validators.applications_mst_rules import ApplicationsMstValidator, ApplicationValidationError
from app.domain.factories.applications_mst_factory import make_application
from app.domain.factories.resource_group_mst_factory import make_default_resource_group
from app.schemas.application_schemas import CreateApplicationRequest


class ApplicationsMstService:
    """
    Service layer for Applications Master operations.
    Handles business logic and orchestrates repository calls.
    """

    def __init__(self, session: AsyncSession):
        self.session = session
        self.applications_repository = ApplicationsMstRepository(session)
        self.tenants_repository = TenantsMstRepository(session)
        self.resource_groups_repository = ResourceGroupMstRepository(session)

    async def get_all_applications(
        self,
        tenant_code: str,
        is_active: Optional[bool] = None,
        skip: int = 0,
        limit: int = 100
    ) -> Dict[str, Any]:
        """
        Get all applications with complete information.

        Business Logic:
        - Enforces tenant isolation
        - Validates pagination parameters
        - Aggregates application data from multiple sources

        Args:
            tenant_code: Tenant code for isolation
            is_active: Optional status filter
            skip: Pagination offset
            limit: Page size

        Returns:
            Dict with total count and list of applications

        Raises:
            ApplicationValidationError: If validation fails
        """
        # Business logic: Validate request using domain validators
        ApplicationsMstValidator.validate_get_all_applications_request(
            tenant_code=tenant_code,
            skip=skip,
            limit=limit
        )

        # Call repository layer
        result = await self.applications_repository.get_all_applications(
            tenant_code=tenant_code,
            is_active=is_active,
            skip=skip,
            limit=limit
        )

        # Business logic: Additional processing if needed
        # (e.g., calculate derived fields, apply business rules)

        return result

    async def create_application(
        self,
        tenant_subdomain: str,
        data: CreateApplicationRequest
    ) -> Dict[str, Any]:
        """
        Create application and automatically create default resource group.

        Business Logic:
        1. Lookup tenant by subdomain (from JWT authentication)
        2. Create application with auto-generated code
        3. Auto-create default resource group
        4. Both creates are atomic (single transaction)

        Args:
            tenant_subdomain: Tenant subdomain (from JWT authentication)
            data: CreateApplicationRequest with application_name, description

        Returns:
            Dict with application and resource group details

        Raises:
            ApplicationValidationError: Validation failed
            ValueError: Tenant not found
        """
        # Step 1: Validate request
        ApplicationsMstValidator.validate_create_application_request(
            tenant=tenant_subdomain,
            application_name=data.application_name
        )

        # Step 2: Lookup tenant by subdomain (from JWT authentication)
        tenant = await self.tenants_repository.get_by_subdomain(tenant_subdomain)
        if not tenant:
            raise ValueError(f"Tenant '{tenant_subdomain}' not found")

        # Step 3: Create application using factory
        application_data = make_application(
            tenant_code=tenant.code,
            application_name=data.application_name,
            description=data.description
        )
        created_app = await self.applications_repository.create(**application_data)

        # Step 4: Create default resource group
        resource_group_data = make_default_resource_group(
            application_code=created_app.code,
            application_name=data.application_name,
            tenant_code=tenant.code
        )
        created_rg = await self.resource_groups_repository.create(**resource_group_data)

        # Step 5: Return response
        return {
            # Application details
            'id': created_app.id,
            'code': created_app.code,
            'name': created_app.name,
            'description': created_app.description,
            'tenant_code': tenant.code,
            'tenant_name': tenant.name,
            'is_active': created_app.is_active,
            'created_at': created_app.created_at,

            # Default resource group details
            'default_resource_group_code': created_rg.code,
            'default_resource_group_name': created_rg.name,

            'message': 'Application created successfully with default resource group'
        }
