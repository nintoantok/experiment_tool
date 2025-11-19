"""
Chat Info Repository for managing chat sessions
"""
import hashlib
from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.models.chat_info_model import ChatInfoModel
from app.repository.base_repository import BaseRepository
from app.core.enum import EnvironmentEnum, InfraVendorEnum


class ChatInfoRepository(BaseRepository[ChatInfoModel]):
    """Repository for chat_info table operations"""

    def __init__(self, session: AsyncSession):
        super().__init__(ChatInfoModel, session)

    def _generate_chat_code(
        self,
        tenants_mst_code: str,
        user_mst_code: str,
        infra_vendor_enum: InfraVendorEnum,
        applications_mst_code: Optional[str] = None,
        resource_group_mst_code: Optional[str] = None,
        services_mst_code: Optional[str] = None,
        environment_enum: Optional[EnvironmentEnum] = None,
    ) -> str:
        """
        Generate deterministic chat_info_code based on context combination.
        Same context = same code = same chat session.
        """
        context_string = (
            f"{tenants_mst_code}|"
            f"{user_mst_code}|"
            f"{infra_vendor_enum.value}|"
            f"{applications_mst_code or 'none'}|"
            f"{resource_group_mst_code or 'none'}|"
            f"{services_mst_code or 'none'}|"
            f"{environment_enum.value if environment_enum else 'none'}"
        )
        hash_digest = hashlib.sha256(context_string.encode()).hexdigest()
        return f"CHAT_{hash_digest[:16].upper()}"

    async def find_or_create(
        self,
        tenants_mst_code: str,
        user_mst_code: str,
        infra_vendor_enum: InfraVendorEnum,
        applications_mst_code: Optional[str] = None,
        resource_group_mst_code: Optional[str] = None,
        services_mst_code: Optional[str] = None,
        environment_enum: Optional[EnvironmentEnum] = None,
    ) -> tuple[ChatInfoModel, bool]:
        """
        Find existing chat_info by context combination or create new one.

        Returns:
            tuple[ChatInfoModel, bool]: (chat_info, is_new)
                - chat_info: The found or created chat_info record
                - is_new: True if newly created, False if found existing
        """
        # Generate deterministic code
        chat_code = self._generate_chat_code(
            tenants_mst_code=tenants_mst_code,
            user_mst_code=user_mst_code,
            infra_vendor_enum=infra_vendor_enum,
            applications_mst_code=applications_mst_code,
            resource_group_mst_code=resource_group_mst_code,
            services_mst_code=services_mst_code,
            environment_enum=environment_enum,
        )

        # Try to find existing chat_info
        stmt = select(ChatInfoModel).where(ChatInfoModel.code == chat_code)
        result = await self.session.execute(stmt)
        existing_chat = result.scalar_one_or_none()

        if existing_chat:
            return existing_chat, False

        # Generate a descriptive name for the chat session
        name_parts = [infra_vendor_enum.value.upper()]
        if environment_enum:
            name_parts.append(environment_enum.value.upper())
        if applications_mst_code:
            name_parts.append(applications_mst_code)
        chat_name = f"Chat - {' '.join(name_parts)}"

        # Create new chat_info
        new_chat = ChatInfoModel(
            code=chat_code,
            name=chat_name,
            description=f"Infrastructure chat session for {tenants_mst_code}",
            tenants_mst_code=tenants_mst_code,
            user_mst_code=user_mst_code,
            infra_vendor_enum=infra_vendor_enum,
            applications_mst_code=applications_mst_code,
            resource_group_mst_code=resource_group_mst_code,
            services_mst_code=services_mst_code,
            environment_enum=environment_enum,
        )

        self.session.add(new_chat)
        await self.session.flush()
        await self.session.refresh(new_chat)

        return new_chat, True

    async def get_by_code(self, code: str) -> Optional[ChatInfoModel]:
        """Get chat_info by code"""
        stmt = select(ChatInfoModel).where(ChatInfoModel.code == code)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
