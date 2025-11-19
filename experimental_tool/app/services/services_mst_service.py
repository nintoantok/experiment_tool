from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession

from app.repository.services_mst_repository import ServicesMstRepository
from app.repository.region_ref_repository import RegionRefRepository
from app.domain.validators.services_mst_rules import ServicesMstValidator
from app.domain.factories.services_mst_factory import make_service
from app.schemas.service_schemas import CreateServiceRequest
from app.core.enum import InfraVendorEnum


class ServicesMstService:
    """
    Service layer for Services Master operations.
    Handles business logic and orchestrates repository calls.
    """

    def __init__(self, session: AsyncSession):
        self.session = session
        self.services_repository = ServicesMstRepository(session)
        self.region_repository = RegionRefRepository(session)

    async def get_all_services(
        self,
        tenant_code: str,
        application_code: Optional[str] = None,
        resource_group_mst_code:Optional[str] = None,
        is_active: Optional[bool] = None,
        skip: int = 0,
        limit: int = 100
    ) -> Dict[str, Any]:
        """
        Get all services with complete information.

        Business Logic:
        - Enforces tenant isolation
        - Validates pagination parameters
        - Aggregates service data from multiple sources

        Args:
            tenant_code: Tenant code for isolation
            application_code: Optional application filter
            is_active: Optional status filter
            skip: Pagination offset
            limit: Page size

        Returns:
            Dict with total count and list of services

        Raises:
            ServiceValidationError: If validation fails
        """
        # Business logic: Validate request using domain validators
        ServicesMstValidator.validate_get_all_services_request(
            tenant_code=tenant_code,
            application_code=application_code,
            skip=skip,
            limit=limit
        )

        # Call repository layer
        result = await self.services_repository.get_all_services(
            tenant_code=tenant_code,
            application_code=application_code,
            resource_group_mst_code=resource_group_mst_code,
            is_active=is_active,
            skip=skip,
            limit=limit
        )

        # Business logic: Additional processing if needed
        # (e.g., calculate derived fields, apply business rules)

        return result

    async def get_service_detail(
        self,
        tenant_code: str,
        service_code: str
    ) -> Optional[Dict[str, Any]]:
        """
        Get complete details for a single service.

        Business Logic:
        - Enforces tenant isolation
        - Validates service code format
        - Returns None if service not found or not accessible

        Args:
            tenant_code: Tenant code for isolation
            service_code: Service code identifier

        Returns:
            Dict with service details or None if not found

        Raises:
            ServiceValidationError: If validation fails
        """
        # Business logic: Validate request using domain validators
        ServicesMstValidator.validate_get_service_detail_request(
            tenant_code=tenant_code,
            service_code=service_code
        )

        # Call repository layer
        result = await self.services_repository.get_service_detail(
            tenant_code=tenant_code,
            service_code=service_code
        )

        # Business logic: Additional processing if needed
        # (e.g., enrich with external data, apply business rules)

        return result

    async def _validate_region(self, data: CreateServiceRequest, tenant_code: str) -> None:
        """
        Validate vendor-region combination for cloud vendors.

        Business Logic:
        - For cloud vendors (aws, azure, gcp): Validate region_ref_code exists in region_ref table
        - For on_prem: Allow any custom region (no validation needed)

        Args:
            data: CreateServiceRequest with vendor and region information
            tenant_code: Tenant code (from JWT authentication)

        Raises:
            ValueError: If region_ref_code is invalid for cloud vendors
        """
        # For cloud vendors, validate region_ref_code exists
        if data.infra_vendor_enum in [InfraVendorEnum.aws, InfraVendorEnum.azure, InfraVendorEnum.gcp]:
            if not data.region_ref_code:
                # This should never happen due to Pydantic validation, but double-check
                raise ValueError(
                    f"Cloud vendor '{data.infra_vendor_enum.value}' requires region_ref_code"
                )

            # Check if region exists in region_ref table
            region = await self.region_repository.get_by_code(data.region_ref_code)
            if not region:
                raise ValueError(
                    f"Invalid region_ref_code '{data.region_ref_code}'. "
                    f"Region not found in reference table."
                )

            # Verify vendor-region match
            if region.infra_vendor_enum != data.infra_vendor_enum.value:
                raise ValueError(
                    f"Region '{data.region_ref_code}' belongs to '{region.infra_vendor_enum}', "
                    f"not '{data.infra_vendor_enum.value}'. Please select a valid region for your vendor."
                )

            # Check if region is active
            if not region.is_active or region.is_deleted:
                raise ValueError(
                    f"Region '{data.region_ref_code}' is not active. "
                    f"Please select an active region."
                )

        # For on_prem, region_custom is already validated by Pydantic (sanitized, non-empty)
        # No additional validation needed

    async def create_service(self, tenant_code: str, data: CreateServiceRequest) -> Dict[str, Any]:
        """
        Create a new service.

        Business Logic:
        - Validates all input fields using domain validators
        - Validates vendor-region combination (for cloud vendors)
        - Generates unique service code via factory
        - Creates service record
        - Database constraints ensure referential integrity

        Args:
            tenant_code: Tenant code (from JWT authentication)
            data: CreateServiceRequest with service details

        Returns:
            Dict with created service information

        Raises:
            ServiceValidationError: If validation fails
            ValueError: If application/resource_group doesn't exist (DB constraint)
            ValueError: If vendor-region combination is invalid
        """
        # Business logic: Validate request using domain validators
        ServicesMstValidator.validate_create_service_request(
            tenant_code=tenant_code,
            application_code=data.application_code,
            resource_group_code=data.resource_group_code,
            service_name=data.service_name,
            service_type=data.service_type
        )

        # Validate vendor-region combination
        await self._validate_region(data, tenant_code)

        # Use factory to create service data dictionary
        service_data = make_service(data, tenant_code)

        # Create service via repository (base create method)
        # Database foreign key constraints will validate references
        created_service = await self.services_repository.create(**service_data)

        # Return response data
        return {
            'id': created_service.id,
            'service_code': created_service.code,
            'service_name': created_service.name,
            'description': created_service.description,
            'tenant_code': created_service.tenants_mst_code,
            'application_code': created_service.applications_mst_code,
            'resource_group_code': created_service.resource_group_mst_code,
            'service_type': created_service.service_type,
            'infra_vendor_enum': created_service.infra_vendor_enum.value,
            'region_display': created_service.region_display,
            'is_active': created_service.is_active,
            'created_at': created_service.created_at,
            'message': 'Service created successfully'
        }
