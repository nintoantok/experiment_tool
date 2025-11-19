from typing import Optional, Dict, Any
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload
import uuid

from app.db.models.services_mst_model import ServicesMstModel
from app.db.models.resource_group_mst_model import ResourceGroupMstModel
from app.db.models.applications_mst_model import ApplicationsMstModel
from app.db.models.tenants_mst_model import TenantsMstModel
from app.db.models.alert_config_model import AlertConfigModel
from app.db.models.service_dependency_map_model import ServiceDependencyMapModel
from app.db.models.infrastructure_mst_model import InfrastructureMstModel
from app.repository.base_repository import BaseRepository
from app.core.enum import ServiceTypeEnum


class ServicesMstRepository(BaseRepository[ServicesMstModel]):
    """Repository for Services Master operations"""

    def __init__(self, session: AsyncSession):
        super().__init__(ServicesMstModel, session)

    async def get_by_code(self, code: str) -> Optional[ServicesMstModel]:
        """Get service by code with region_ref, tenant, application, and infrastructure relationships loaded"""
        stmt = (
            select(self.model)
            .options(
                joinedload(self.model.region_ref),
                joinedload(self.model.tenant),
                joinedload(self.model.application),
                joinedload(self.model.infrastructure)
                .joinedload(InfrastructureMstModel.infra_vendor_account)
            )
            .where(self.model.code == code)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_application_code(self, application_code: str) -> list[ServicesMstModel]:
        """Get all services for an application"""
        stmt = select(self.model).where(self.model.applications_mst_code == application_code)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_service_detail(
        self,
        tenant_code: str,
        service_code: str
    ) -> Optional[Dict[str, Any]]:
        """
        Get single service with complete details and tenant isolation.

        Args:
            tenant_code: Tenant code (for tenant isolation)
            service_code: Service code (auto-generated identifier)

        Returns:
            Dict with service details or None if not found

        Security:
            Enforces tenant isolation - service must belong to specified tenant
        """
        # Query with joins to get complete service information
        stmt = (
            select(
                ServicesMstModel.id,
                ServicesMstModel.code.label('service_code'),
                ServicesMstModel.name.label('service_name'),
                ServicesMstModel.description,
                ServicesMstModel.is_active,
                ServicesMstModel.service_type,
                ServicesMstModel.infrastructuretype_ref_code,
                ServicesMstModel.infra_vendor_enum,
                ServicesMstModel.region_display,
                ServicesMstModel.created_at,
                ServicesMstModel.updated_at,
                TenantsMstModel.code.label('tenant_code'),
                TenantsMstModel.name.label('tenant_name'),
                ApplicationsMstModel.code.label('application_code'),
                ApplicationsMstModel.name.label('application_name'),
                ResourceGroupMstModel.code.label('resource_group_code'),
                ResourceGroupMstModel.name.label('resource_group_name'),
                ResourceGroupMstModel.kind.label('resource_group_kind'),
                func.count(AlertConfigModel.id).label('alerts_configured'),
            )
            .select_from(ServicesMstModel)
            .join(
                ResourceGroupMstModel,
                ServicesMstModel.resource_group_mst_code == ResourceGroupMstModel.code
            )
            .join(
                ApplicationsMstModel,
                ServicesMstModel.applications_mst_code == ApplicationsMstModel.code
            )
            .join(
                TenantsMstModel,
                ServicesMstModel.tenants_mst_code == TenantsMstModel.code
            )
            .outerjoin(
                AlertConfigModel,
                ServicesMstModel.code == AlertConfigModel.services_mst_code
            )
            .where(ServicesMstModel.is_deleted == False)
            .where(ServicesMstModel.tenants_mst_code == tenant_code)  # Tenant isolation
            .where(ServicesMstModel.code == service_code)  # Service lookup
            .group_by(
                ServicesMstModel.id,
                ServicesMstModel.code,
                ServicesMstModel.name,
                ServicesMstModel.description,
                ServicesMstModel.is_active,
                ServicesMstModel.service_type,
                ServicesMstModel.infrastructuretype_ref_code,
                ServicesMstModel.infra_vendor_enum,
                ServicesMstModel.region_display,
                ServicesMstModel.created_at,
                ServicesMstModel.updated_at,
                TenantsMstModel.code,
                TenantsMstModel.name,
                ApplicationsMstModel.code,
                ApplicationsMstModel.name,
                ResourceGroupMstModel.code,
                ResourceGroupMstModel.name,
                ResourceGroupMstModel.kind,
            )
        )

        result = await self.session.execute(stmt)
        row = result.one_or_none()

        if not row:
            return None

        # Get additional counts for this service
        # Get total alerts count (including configured)
        total_stmt = select(func.count()).where(
            AlertConfigModel.services_mst_code == row.service_code
        )
        total_result = await self.session.execute(total_stmt)
        alerts_total = total_result.scalar() or 0

        # Get failed alerts count
        failed_stmt = select(func.count()).where(
            AlertConfigModel.services_mst_code == row.service_code,
            AlertConfigModel.vendor_status == 'FAILED'
        )
        failed_result = await self.session.execute(failed_stmt)
        alerts_failed = failed_result.scalar() or 0

        # Get dependency count
        dep_stmt = select(func.count()).where(
            ServiceDependencyMapModel.services_mst_code == row.service_code
        )
        dep_result = await self.session.execute(dep_stmt)
        dependency_count = dep_result.scalar() or 0

        # Get infrastructure count from dependencies
        infra_stmt = select(func.count(func.distinct(ServiceDependencyMapModel.infrastructure_mst_code))).where(
            ServiceDependencyMapModel.services_mst_code == row.service_code
        )
        infra_result = await self.session.execute(infra_stmt)
        infrastructure_count = infra_result.scalar() or 0

        return {
            'id': row.id,
            'service_code': row.service_code,
            'service_name': row.service_name,
            'description': row.description,
            'tenant_code': row.tenant_code,
            'tenant_name': row.tenant_name,
            'application_code': row.application_code,
            'application_name': row.application_name,
            'resource_group_code': row.resource_group_code,
            'resource_group_name': row.resource_group_name,
            'resource_group_kind': row.resource_group_kind,
            'status': 'active' if row.is_active else 'inactive',
            'is_active': row.is_active,
            'service_type': row.service_type.value if row.service_type else None,
            'infrastructuretype_ref_code': row.infrastructuretype_ref_code,
            'infra_vendor_enum': row.infra_vendor_enum.value if row.infra_vendor_enum else None,
            'region_display': row.region_display,
            'alerts_configured': row.alerts_configured,
            'alerts_total': alerts_total,
            'alerts_failed': alerts_failed,
            'infrastructure_count': infrastructure_count,
            'dependency_count': dependency_count,
            'created_at': row.created_at,
            'updated_at': row.updated_at,
        }

    async def get_all_services(
        self,
        tenant_code: str,
        application_code: Optional[str] = None,
        resource_group_mst_code: Optional[str] = None,
        is_active: Optional[bool] = None,
        skip: int = 0,
        limit: int = 100
    ) -> Dict[str, Any]:
        """
        Get all services with complete information including tenant, application,
        resource group, alert counts, and dependencies.

        Args:
            tenant_code: Tenant code (required for tenant isolation)
            application_code: Filter by application code (optional)
            is_active: Filter by active status - True/False/None (optional)
            skip: Pagination offset (default: 0)
            limit: Page size (default: 100, max: 500)

        Returns:
            Dictionary with:
            - total: Total number of matching services
            - services: List of service details with relationships

        Example:
            # Get all services
            result = await repo.get_all_services()

            # Get services for specific tenant
            result = await repo.get_all_services(tenant_code="acme_corp")

            # With pagination
            result = await repo.get_all_services(tenant_code="acme_corp", skip=0, limit=20)
        """
        # Build base query with joins
        stmt = (
            select(
                ServicesMstModel.id,
                ServicesMstModel.code.label('service_code'),
                ServicesMstModel.name.label('service_name'),
                ServicesMstModel.description,
                ServicesMstModel.is_active,
                ServicesMstModel.service_type,
                ServicesMstModel.infrastructuretype_ref_code,
                ServicesMstModel.infra_vendor_enum,
                ServicesMstModel.region_display,
                ServicesMstModel.created_at,
                ServicesMstModel.updated_at,
                TenantsMstModel.code.label('tenant_code'),
                TenantsMstModel.name.label('tenant_name'),
                ApplicationsMstModel.code.label('application_code'),
                ApplicationsMstModel.name.label('application_name'),
                ResourceGroupMstModel.code.label('resource_group_code'),
                ResourceGroupMstModel.name.label('resource_group_name'),
                ResourceGroupMstModel.kind.label('resource_group_kind'),
                func.count(AlertConfigModel.id).label('alerts_configured'),
            )
            .select_from(ServicesMstModel)
            .join(
                ResourceGroupMstModel,
                ServicesMstModel.resource_group_mst_code == ResourceGroupMstModel.code
            )
            .join(
                ApplicationsMstModel,
                ServicesMstModel.applications_mst_code == ApplicationsMstModel.code
            )
            .join(
                TenantsMstModel,
                ServicesMstModel.tenants_mst_code == TenantsMstModel.code
            )
            .outerjoin(
                AlertConfigModel,
                ServicesMstModel.code == AlertConfigModel.services_mst_code
            )
            .where(ServicesMstModel.is_deleted == False)
            .where(ServicesMstModel.tenants_mst_code == tenant_code)  # Mandatory tenant isolation
        )

        # Apply optional filters
        if application_code:
            stmt = stmt.where(ServicesMstModel.applications_mst_code == application_code)
        if resource_group_mst_code:
            stmt = stmt.where(ServicesMstModel.resource_group_mst_code == resource_group_mst_code)
        if is_active is not None:
            stmt = stmt.where(ServicesMstModel.is_active == is_active)

        # Group by to handle COUNT aggregation
        stmt = stmt.group_by(
            ServicesMstModel.id,
            ServicesMstModel.code,
            ServicesMstModel.name,
            ServicesMstModel.description,
            ServicesMstModel.is_active,
            ServicesMstModel.service_type,
            ServicesMstModel.infrastructuretype_ref_code,
            ServicesMstModel.infra_vendor_enum,
            ServicesMstModel.region_display,
            ServicesMstModel.created_at,
            ServicesMstModel.updated_at,
            TenantsMstModel.code,
            TenantsMstModel.name,
            ApplicationsMstModel.code,
            ApplicationsMstModel.name,
            ResourceGroupMstModel.code,
            ResourceGroupMstModel.name,
            ResourceGroupMstModel.kind
        )

        # Count total results before pagination
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total_result = await self.session.execute(count_stmt)
        total = total_result.scalar() or 0

        # Apply pagination and ordering
        stmt = stmt.order_by(ServicesMstModel.created_at.desc()).offset(skip).limit(limit)

        # Execute query
        result = await self.session.execute(stmt)
        services_data = result.all()

        # Get additional counts for each service
        services = []
        for row in services_data:
            # Get total alerts count (all alert configs for this service)
            total_stmt = select(func.count()).where(
                AlertConfigModel.services_mst_code == row.service_code
            )
            total_result = await self.session.execute(total_stmt)
            alerts_total = total_result.scalar() or 0

            # Get failed alerts count
            failed_stmt = select(func.count()).where(
                AlertConfigModel.services_mst_code == row.service_code,
                AlertConfigModel.vendor_status == 'FAILED'
            )
            failed_result = await self.session.execute(failed_stmt)
            failed_count = failed_result.scalar() or 0

            # Get dependency count
            dep_stmt = select(func.count()).where(
                ServiceDependencyMapModel.services_mst_code == row.service_code
            )
            dep_result = await self.session.execute(dep_stmt)
            dep_count = dep_result.scalar() or 0

            # Get infrastructure count from dependencies
            infra_stmt = select(func.count()).where(
                ServiceDependencyMapModel.services_mst_code == row.service_code
            )
            infra_result = await self.session.execute(infra_stmt)
            infra_count = infra_result.scalar() or 0

            services.append({
                'id': row.id,
                'service_code': row.service_code,
                'service_name': row.service_name,
                'description': row.description,
                'tenant_code': row.tenant_code,
                'tenant_name': row.tenant_name,
                'application_code': row.application_code,
                'application_name': row.application_name,
                'resource_group_code': row.resource_group_code,
                'resource_group_name': row.resource_group_name,
                'resource_group_kind': row.resource_group_kind,
                'status': 'active' if row.is_active else 'inactive',
                'service_type': row.service_type.value if row.service_type else None,
                'infrastructuretype_ref_code': row.infrastructuretype_ref_code,
                'infra_vendor_enum': row.infra_vendor_enum.value if row.infra_vendor_enum else None,
                'region_display': row.region_display,
                'alerts_configured': row.alerts_configured,
                'alerts_total': alerts_total,
                'alerts_failed': failed_count,
                'infrastructure_count': infra_count,
                'dependency_count': dep_count,
                'created_at': row.created_at,
                'updated_at': row.updated_at
            })

        return {
            'total': total,
            'services': services
        }
