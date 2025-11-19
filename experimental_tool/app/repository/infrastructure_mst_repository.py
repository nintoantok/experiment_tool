from typing import Optional, List
from datetime import datetime, timezone
from sqlalchemy import select, and_, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.db.models.infrastructure_mst_model import InfrastructureMstModel
from app.repository.base_repository import BaseRepository
from app.core.enum import EnvironmentEnum, DeploymentStatusEnum


class InfrastructureMstRepository(BaseRepository[InfrastructureMstModel]):
    """Repository for Infrastructure Master operations"""

    def __init__(self, session: AsyncSession):
        super().__init__(InfrastructureMstModel, session)

    async def get_by_code(self, code: str) -> Optional[InfrastructureMstModel]:
        """Get infrastructure by code with infra_vendor_account relationship loaded"""
        stmt = (
            select(self.model)
            .options(joinedload(self.model.infra_vendor_account))
            .where(self.model.code == code)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_service_hierarchy(
        self,
        service_code: str,
        resource_group_code: Optional[str],
        application_code: Optional[str],
        tenant_code: str,
        environment: EnvironmentEnum,
        infrastructuretype_ref_code: str
    ) -> Optional[InfrastructureMstModel]:
        """
        Find infrastructure instance using hierarchical lookup with tenant isolation.

        Lookup priority with proper isolation:
        1. Resource Group level (within application and tenant)
        2. Application level (within tenant)
        3. Tenant level

        Multi-tenant isolation ensures:
        - Resource groups are only searched within their parent application and tenant
        - Applications are only searched within their parent tenant
        - Each level maintains the hierarchy: Tenant → Application → Resource Group

        Args:
            service_code: Service code (for future direct lookup)
            resource_group_code: Resource group code (optional)
            application_code: Application code (optional)
            tenant_code: Tenant code (required)
            environment: Environment enum (dev, staging, prod)
            infrastructuretype_ref_code: Infrastructure type code (EC2, ECS, Lambda, etc.)

        Returns:
            InfrastructureMstModel with infra_vendor_account relationship loaded, or None
        """

        # Base query with vendor account relationship and tenant isolation
        base_stmt = (
            select(self.model)
            .options(joinedload(self.model.infra_vendor_account))
            .where(
                and_(
                    self.model.is_deleted == False,
                    self.model.tenants_mst_code == tenant_code,  # Always filter by tenant
                    self.model.environments_enum == environment,
                    self.model.infrastructuretype_ref_code == infrastructuretype_ref_code
                )
            )
        )

        # 1. Try resource group level (most specific) - within application and tenant
        if resource_group_code and application_code:
            stmt = base_stmt.where(
                and_(
                    self.model.resource_group_mst_code == resource_group_code,
                    self.model.applications_mst_code == application_code
                )
            )
            result = await self.session.execute(stmt)
            infrastructure = result.scalar_one_or_none()
            if infrastructure:
                return infrastructure

        # 2. Try application level - within tenant
        if application_code:
            stmt = base_stmt.where(self.model.applications_mst_code == application_code)
            result = await self.session.execute(stmt)
            infrastructure = result.scalar_one_or_none()
            if infrastructure:
                return infrastructure

        # 3. Try tenant level (most generic)
        result = await self.session.execute(base_stmt)
        infrastructure = result.scalar_one_or_none()

        return infrastructure

    async def check_s3_bucket_exists(
        self,
        bucket_identifier: str,
        tenant_code: str,
        environment: EnvironmentEnum
    ) -> Optional[InfrastructureMstModel]:
        """
        Check if an S3 bucket already exists for a tenant + environment combination.

        Args:
            bucket_identifier: S3 bucket name/identifier
            tenant_code: Tenant code
            environment: Environment enum

        Returns:
            InfrastructureMstModel if exists, None otherwise

        Example:
            existing = await repo.check_s3_bucket_exists(
                bucket_identifier="my-app-logs",
                tenant_code="vance",
                environment=EnvironmentEnum.DEV
            )
            if existing:
                print(f"Bucket already exists with ID: {existing.id}")
        """
        # Query infrastructure_mst for S3 bucket with matching locator.bucket_name
        stmt = select(self.model).where(
            and_(
                self.model.tenants_mst_code == tenant_code,
                self.model.environments_enum == environment,
                self.model.infrastructuretype_ref_code.like('s3%'),  # Match s3_infrastructuretype_ref
                self.model.locator['bucket_name'].astext == bucket_identifier,
                self.model.is_deleted == False
            )
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def check_sqs_queue_exists(
        self,
        queue_identifier: str,
        tenant_code: str,
        environment: EnvironmentEnum
    ) -> Optional[InfrastructureMstModel]:
        """
        Check if an SQS queue already exists for a tenant + environment combination.

        Args:
            queue_identifier: SQS queue name/identifier
            tenant_code: Tenant code
            environment: Environment enum

        Returns:
            InfrastructureMstModel if exists, None otherwise

        Example:
            existing = await repo.check_sqs_queue_exists(
                queue_identifier="core-queue-1",
                tenant_code="vance",
                environment=EnvironmentEnum.DEV
            )
            if existing:
                print(f"Queue already exists with ID: {existing.id}")
        """
        # Query infrastructure_mst for SQS queue with matching locator.queue_name
        stmt = select(self.model).where(
            and_(
                self.model.tenants_mst_code == tenant_code,
                self.model.environments_enum == environment,
                self.model.infrastructuretype_ref_code.like('sqs%'),  # Match sqs_infrastructuretype_ref
                self.model.locator['queue_name'].astext == queue_identifier,
                self.model.is_deleted == False
            )
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def update_infra_status(
        self,
        infrastructure_id: int,
        status: DeploymentStatusEnum,
        updated_by: Optional[str] = None
    ) -> Optional[InfrastructureMstModel]:
        """
        Update infra_status and related tracking fields for an infrastructure record.

        Args:
            infrastructure_id: Infrastructure ID to update
            status: New deployment status
            updated_by: Email or username of updater (optional)

        Returns:
            Updated InfrastructureMstModel or None if not found

        Example:
            infrastructure = await repo.update_infra_status(
                infrastructure_id=123,
                status=DeploymentStatusEnum.PR_CREATED,
                updated_by="admin@example.com"
            )
        """
        infrastructure = await self.get_by_id(infrastructure_id)
        if not infrastructure:
            return None

        updates = {
            "infra_status": status,
            "infra_status_updated_at": datetime.now(timezone.utc)
        }
        if updated_by:
            updates["infra_status_updated_by"] = updated_by

        return await self.update(infrastructure, updates)

    async def link_to_gitops_workflow(
        self,
        infrastructure_ids: List[int],
        workflow_id: int
    ) -> None:
        """
        Link multiple infrastructure records to a GitOps workflow.

        Used in bulk operations where multiple infrastructure resources share one PR/workflow.

        Args:
            infrastructure_ids: List of infrastructure IDs to link
            workflow_id: GitOps workflow detail ID

        Example:
            # Link 5 S3 buckets to same workflow (bulk operation)
            await repo.link_to_gitops_workflow(
                infrastructure_ids=[1, 2, 3, 4, 5],
                workflow_id=789
            )
        """
        stmt = (
            update(self.model)
            .where(self.model.id.in_(infrastructure_ids))
            .values(gitops_workflow_id=workflow_id)
        )
        await self.session.execute(stmt)

    async def update_resource_identifier(
        self,
        infrastructure_id: int,
        resource_identifier: str
    ) -> Optional[InfrastructureMstModel]:
        """
        Update resource_identifier field (e.g., AWS S3 bucket ARN).

        This is typically called after the infrastructure resource is created
        by the vendor to store the actual resource ARN/ID.

        Args:
            infrastructure_id: Infrastructure ID to update
            resource_identifier: AWS ARN or resource identifier

        Returns:
            Updated InfrastructureMstModel or None if not found

        Example:
            infrastructure = await repo.update_resource_identifier(
                infrastructure_id=123,
                resource_identifier="arn:aws:s3:::my-bucket"
            )
        """
        infrastructure = await self.get_by_id(infrastructure_id)
        if not infrastructure:
            return None

        return await self.update(infrastructure, {"resource_identifier": resource_identifier})
