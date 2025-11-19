"""
Language Reference Repository
Handles data access operations for language_ref table
"""
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.models.language_ref_model import LanguageRefModel
from app.repository.base_repository import BaseRepository


class LanguageRefRepository(BaseRepository[LanguageRefModel]):
    """Repository for LanguageRef operations"""

    def __init__(self, session: AsyncSession):
        super().__init__(LanguageRefModel, session)

    async def get_by_code(self, code: str) -> Optional[LanguageRefModel]:
        """
        Get language reference by code.

        Args:
            code: Language reference code (e.g., 'PYTHON_3_12')

        Returns:
            Language reference if found, None otherwise
        """
        return await self.get_by(code=code)

    async def get_all_active(self) -> List[LanguageRefModel]:
        """
        Get all active language references.

        Returns:
            List of active language references ordered by name and version
        """
        filters = [self.model.is_active == True, self.model.is_deleted == False]
        result = await self.session.execute(
            select(self.model)
            .where(*filters)
            .order_by(self.model.name, self.model.version)
        )
        return list(result.scalars().all())

    async def get_by_platform(self, platform: str, is_active: bool = True) -> List[LanguageRefModel]:
        """
        Get all language references that support a specific CI/CD platform.

        Uses JSONB query to check if the platform key exists in yaml_templates.

        Args:
            platform: Platform name (e.g., 'github_actions', 'gitlab_ci')
            is_active: Filter by active status (default: True)

        Returns:
            List of language references that support the specified platform
        """
        filters = [
            self.model.is_deleted == False,
            self.model.yaml_templates.has_key(platform)  # JSONB ? operator
        ]

        if is_active is not None:
            filters.append(self.model.is_active == is_active)

        result = await self.session.execute(
            select(self.model)
            .where(*filters)
            .order_by(self.model.name, self.model.version)
        )
        return list(result.scalars().all())

    async def get_filtered(
        self,
        platform: Optional[str] = None,
        is_active: bool = True
    ) -> List[LanguageRefModel]:
        """
        Get language references with optional filters.

        Args:
            platform: Optional platform filter (checks JSONB for key existence)
            is_active: Filter by active status (default: True)

        Returns:
            List of filtered language references
        """
        filters = [
            self.model.is_deleted == False
        ]

        if is_active is not None:
            filters.append(self.model.is_active == is_active)

        if platform is not None:
            filters.append(self.model.yaml_templates.has_key(platform))

        result = await self.session.execute(
            select(self.model)
            .where(*filters)
            .order_by(self.model.name, self.model.version)
        )
        return list(result.scalars().all())
