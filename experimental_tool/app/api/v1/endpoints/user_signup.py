"""
API endpoints for user self-service signup with organization creation
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
import logging

from app.schemas.user_signup_schemas import (
    CreateOrganizationRequest,
    CreateOrganizationResponse
)
from app.services.user_signup_service import UserSignupService
from app.api.dependencies import get_db, get_clerk_user_id_from_jwt

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/signup", tags=["signup"])


@router.post("/create-organization", response_model=CreateOrganizationResponse)
async def create_organization(
    request: CreateOrganizationRequest,
    clerk_user_id: str = Depends(get_clerk_user_id_from_jwt),
    db: AsyncSession = Depends(get_db)
):
    """
    Create organization and user account

    This endpoint is called after user signs up with Clerk.
    User exists in Clerk (has session) but NOT in our database yet.

    Flow:
    1. User signs up with Clerk (frontend) → Gets session
    2. User fills organization form (frontend)
    3. Frontend calls this endpoint with ALL data
    4. Backend creates tenant and user in database
    5. Backend updates Clerk public metadata with subdomain
    6. Frontend redirects to dashboard

    Security:
    - Requires valid Clerk JWT token
    - Validates subdomain availability
    - Prevents duplicate user creation

    Args:
        request: Organization creation request with user and org details
        clerk_user_id: Clerk user ID extracted from JWT token
        db: Database session

    Returns:
        CreateOrganizationResponse with user and tenant information

    Raises:
        400: User already exists or subdomain taken
        401: Invalid JWT token
        500: Server error during creation
    """
    logger.info("=" * 60)
    logger.info("[SIGNUP API] Received organization creation request")
    logger.info(f"[SIGNUP API] Clerk User ID (from JWT): {clerk_user_id}")
    logger.info(f"[SIGNUP API] Email: {request.email}")
    logger.info(f"[SIGNUP API] Name: {request.firstName} {request.lastName}")
    logger.info(f"[SIGNUP API] Organization: {request.organizationName}")
    logger.info(f"[SIGNUP API] Subdomain: {request.organizationSubdomain}")
    logger.info(f"[SIGNUP API] User Role: {request.userRole}")
    logger.info("=" * 60)

    # Initialize signup service
    signup_service = UserSignupService(db)

    try:
        # Create organization and user
        result = await signup_service.create_organization(
            clerk_user_id=clerk_user_id,
            email=request.email,
            first_name=request.firstName,
            last_name=request.lastName,
            organization_name=request.organizationName,
            organization_subdomain=request.organizationSubdomain,
            user_role=request.userRole,
            is_organization_owner=request.isOrganizationOwner
        )

        logger.info(
            f"[SIGNUP API] Successfully created organization. "
            f"User: {result['user'].code}, Tenant: {result['tenant'].code}"
        )

        return CreateOrganizationResponse(
            success=result["success"],
            message=result["message"],
            user=result["user"],
            tenant=result["tenant"]
        )

    except HTTPException:
        # Re-raise HTTP exceptions from service layer
        raise

    except Exception as e:
        logger.error(f"[SIGNUP API] Unexpected error during organization creation: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create organization: {str(e)}"
        )
