"""
Chat Summary Repository for managing conversation summaries
"""
from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.models.chat_summary_model import ChatSummaryModel
from app.repository.base_repository import BaseRepository


class ChatSummaryRepository(BaseRepository[ChatSummaryModel]):
    """Repository for chat_summary table operations"""

    def __init__(self, session: AsyncSession):
        super().__init__(ChatSummaryModel, session)

    async def get_by_chat_code(self, chat_info_code: str) -> Optional[ChatSummaryModel]:
        """Get summary for a specific chat session"""
        stmt = select(ChatSummaryModel).where(
            ChatSummaryModel.chat_info_code == chat_info_code
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_or_update_summary(
        self,
        chat_info_code: str,
        summary_text: str,
        message_count: int,
    ) -> ChatSummaryModel:
        """
        Create new summary or update existing one.

        Args:
            chat_info_code: The chat session code
            summary_text: The generated summary text
            message_count: Number of messages summarized

        Returns:
            Created or updated ChatSummaryModel
        """
        existing_summary = await self.get_by_chat_code(chat_info_code)

        if existing_summary:
            # Update existing summary
            existing_summary.summary_text = summary_text
            existing_summary.message_count = message_count
            self.session.add(existing_summary)
            await self.session.flush()
            await self.session.refresh(existing_summary)
            return existing_summary
        else:
            # Create new summary
            summary_code = f"SUMMARY_{chat_info_code}"
            summary_preview = summary_text[:100] + "..." if len(summary_text) > 100 else summary_text

            return await self.create(
                code=summary_code,
                name=f"Summary for {chat_info_code}",
                description=summary_preview,
                chat_info_code=chat_info_code,
                summary_text=summary_text,
                message_count=message_count
            )
