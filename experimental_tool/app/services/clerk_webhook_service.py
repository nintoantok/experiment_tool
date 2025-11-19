"""
Service for processing Clerk webhook events

This service now only handles user deletion events.
User creation is handled via the /signup/create-organization API endpoint.
"""
from typing import Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from app.repository.user_mst_repository import UserMstRepository
from app.schemas.clerk_webhook_schemas import ClerkWebhookUserData, ClerkUserData
import logging

logger = logging.getLogger(__name__)


class ClerkWebhookService:
    """Service for handling Clerk webhook events (user deletion only)"""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.user_repo = UserMstRepository(db)

    def _parse_clerk_data(self, raw_data: ClerkUserData) -> ClerkWebhookUserData:
        """Parse raw Clerk data into our internal format"""
        # Extract primary email
        primary_email = None
        for email_obj in raw_data.email_addresses:
            if email_obj.id == raw_data.primary_email_address_id:
                primary_email = email_obj.email_address
                break

        if not primary_email and raw_data.email_addresses:
            # Fallback to first email if primary not found
            primary_email = raw_data.email_addresses[0].email_address

        if not primary_email:
            primary_email = "unknown@email.com"

        return ClerkWebhookUserData(
            clerkId=raw_data.id,
            firstName=raw_data.first_name or "Unknown",
            lastName=raw_data.last_name or "User",
            email_address=primary_email,
            # Metadata fields (not used for deletion)
            organizationName=None,
            organizationSubdomain=None,
            isOrganizationOwner=None,
            userRole=None,
            unSafeOrganizationName=None,
            unSafeOrganizationSubdomain=None,
            unSafeIsOrganizationOwner=None,
            unSafeUserRole=None
        )

    async def process_webhook(self, event_type: str, raw_data: ClerkUserData) -> Dict[str, Any]:
        """
        Process Clerk webhook events

        Currently only handles user.deleted events.
        user.created and user.updated are ignored (handled via API).
        """
        logger.info(f"[WEBHOOK] Processing webhook event: {event_type}")
        logger.info(f"[WEBHOOK] User ID: {raw_data.id}")

        try:
            if event_type == "user.deleted":
                # Parse data
                data = self._parse_clerk_data(raw_data)
                result = await self._handle_user_deleted(data)
            elif event_type == "user.created":
                logger.info(f"[WEBHOOK] user.created event ignored - handled via /signup/create-organization API")
                result = {
                    "received": True,
                    "message": "user.created events are handled via API, not webhook"
                }
            elif event_type == "user.updated":
                logger.info(f"[WEBHOOK] user.updated event ignored - profile updates handled via API")
                result = {
                    "received": True,
                    "message": "user.updated events are ignored"
                }
            else:
                logger.warning(f"[WEBHOOK] Unknown event type: {event_type}")
                result = {"received": True, "message": f"Unknown event type: {event_type}"}

            # Commit transaction
            await self.db.commit()
            logger.info(f"[WEBHOOK] Transaction committed successfully")
            return result

        except Exception as e:
            logger.error(f"[WEBHOOK] Error processing webhook: {str(e)}")
            await self.db.rollback()
            raise

    async def _handle_user_deleted(self, data: ClerkWebhookUserData) -> Dict[str, Any]:
        """
        Handle user deletion webhook

        When a user is deleted from Clerk (e.g., via Clerk dashboard),
        soft delete the corresponding user in our database.
        """
        logger.info(f"[WEBHOOK] Processing user.deleted for {data.clerkId}")

        # Get user
        user = await self.user_repo.get_by_auth_provider_id(data.clerkId)
        if not user:
            logger.warning(f"[WEBHOOK] User {data.clerkId} not found for deletion")
            return {
                "received": True,
                "message": "User not found (may have been already deleted)"
            }

        # Soft delete user
        await self.user_repo.soft_delete(user.id)

        logger.info(f"[WEBHOOK] Soft deleted user: {user.code} (email: {user.email_id})")

        return {
            "received": True,
            "message": "User deleted successfully",
            "user_code": user.code
        }
