"""
AWS Secrets and Parameters repository
"""

from typing import Optional, List
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.enum import AWSResourceTypeEnum, EnvironmentEnum

from app.db.models.aws_secrets_parameters_mst_model import AWSSecretsParametersMstModel
from app.repository.base_repository import BaseRepository


class AWSSecretsParametersMstRepository(BaseRepository[AWSSecretsParametersMstModel]):
    """Repository for AWS Secrets and Parameters operations"""

    def __init__(self, session: AsyncSession):
        super().__init__(AWSSecretsParametersMstModel, session)

    async def get_by_service_and_name(
        self,
        service_code: str,
        environment: EnvironmentEnum,
        resource_type: AWSResourceTypeEnum,
        name: Optional[str] = None
    ) -> Optional[AWSSecretsParametersMstModel]:
        """
        Get AWS resource by service, environment, type, and optional name.

        Args:
            service_code: Service code
            environment: Environment (dev, staging, prod)
            resource_type: Resource type (secret or parameter)
            name: Optional resource name (from BaseModel.name)

        Returns:
            AWSSecretsParametersMstModel or None
        """
        conditions = [
            self.model.services_mst_code == service_code,
            self.model.environments_enum == environment,
            self.model.resource_type == resource_type,
            self.model.is_active == True,
            self.model.is_deleted == False
        ]

        if name is None:
            conditions.append(self.model.name.is_(None))
        else:
            conditions.append(self.model.name == name)

        stmt = select(self.model).where(and_(*conditions)).limit(1)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_full_path(
        self,
        full_resource_path: str
    ) -> Optional[AWSSecretsParametersMstModel]:
        """
        Get AWS resource by full resource path.

        Args:
            full_resource_path: Full path (e.g., "tenant/env/region/service/name")

        Returns:
            AWSSecretsParametersMstModel or None
        """
        stmt = select(self.model).where(
            and_(
                self.model.full_resource_path == full_resource_path,
                self.model.is_active == True,
                self.model.is_deleted == False
            )
        ).limit(1)

        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_all_by_service(
        self,
        service_code: str,
        environment: Optional[EnvironmentEnum] = None,
        resource_type: Optional[AWSResourceTypeEnum] = None
    ) -> List[AWSSecretsParametersMstModel]:
        """
        Get all AWS resources for a service.

        Args:
            service_code: Service code
            environment: Optional filter by environment
            resource_type: Optional filter by resource type

        Returns:
            List of AWSSecretsParametersMstModel
        """
        conditions = [
            self.model.services_mst_code == service_code,
            self.model.is_active == True,
            self.model.is_deleted == False
        ]

        if environment:
            conditions.append(self.model.environments_enum == environment)
        if resource_type:
            conditions.append(self.model.resource_type == resource_type)

        stmt = select(self.model).where(and_(*conditions))
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_by_service_code_and_environment(
        self,
        service_code: str,
        environment: EnvironmentEnum
    ) -> List[AWSSecretsParametersMstModel]:
        """
        Get all active secrets/parameters for service in specific environment.
        Used for auto-injection into pipeline deployments.

        Args:
            service_code: Service code
            environment: Environment enum (dev/staging/prod)

        Returns:
            List of active secrets/parameters
        """
        return await self.get_all_by_service(
            service_code=service_code,
            environment=environment,
            resource_type=None  # Get both secrets and parameters
        )

    async def get_all_by_tenant(
        self,
        tenant_code: str,
        environment: Optional[EnvironmentEnum] = None,
        resource_type: Optional[AWSResourceTypeEnum] = None
    ) -> List[AWSSecretsParametersMstModel]:
        """
        Get all AWS resources for a tenant.

        Args:
            tenant_code: Tenant code
            environment: Optional filter by environment
            resource_type: Optional filter by resource type

        Returns:
            List of AWSSecretsParametersMstModel
        """
        conditions = [
            self.model.tenants_mst_code == tenant_code,
            self.model.is_active == True,
            self.model.is_deleted == False
        ]

        if environment:
            conditions.append(self.model.environments_enum == environment)
        if resource_type:
            conditions.append(self.model.resource_type == resource_type)

        stmt = select(self.model).where(and_(*conditions))
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_by_service_resource_path(
        self,
        service_code: str,
        resource_path: str,
        environment: EnvironmentEnum
    ) -> Optional[AWSSecretsParametersMstModel]:
        """
        Get AWS resource by service code, full resource path, and environment.

        Args:
            service_code: Service code
            resource_path: Full resource path (e.g., tenant/prod/region/name)
            environment: Environment

        Returns:
            AWSSecretsParametersMstModel or None
        """
        stmt = select(self.model).where(
            and_(
                self.model.services_mst_code == service_code,
                self.model.full_resource_path == resource_path,
                self.model.environments_enum == environment,
                self.model.is_active == True,
                self.model.is_deleted == False
            )
        ).limit(1)

        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def mark_as_deleted(self, record_id: int) -> None:
        """
        Mark a secret/parameter as deleted in AWS.

        Args:
            record_id: Record ID to mark as deleted
        """
        stmt = select(self.model).where(self.model.id == record_id)
        result = await self.session.execute(stmt)
        record = result.scalar_one_or_none()

        if record:
            record.is_secret_deleted = True
            await self.session.commit()

    async def check_if_deleted(self, record_id: int) -> bool:
        """
        Check if secret/parameter is marked as deleted.

        Args:
            record_id: Record ID to check

        Returns:
            True if marked as deleted, False otherwise
        """
        stmt = select(self.model.is_secret_deleted).where(self.model.id == record_id)
        result = await self.session.execute(stmt)
        is_deleted = result.scalar_one_or_none()

        return is_deleted if is_deleted is not None else False
