from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
from app.core.enum import EnvironmentEnum, InfraVendorEnum


class ChatMessageSchema(BaseModel):
    """Schema for individual chat messages."""
    role: str  # "user" or "agent"
    message: str
    created_at: Optional[datetime] = None


class ChatContextSchema(BaseModel):
    """
    Schema for chat context from Infrastructure Studio UI dropdowns.

    Note: tenants_mst_code and user_mst_code are now automatically
    extracted from JWT authentication and should NOT be sent from frontend.
    """
    infra_vendor_enum: InfraVendorEnum
    applications_mst_code: Optional[str] = None
    resource_group_mst_code: Optional[str] = None
    services_mst_code: Optional[str] = None
    environment_enum: Optional[EnvironmentEnum] = None

    # These fields are populated by the backend from JWT, not sent by frontend
    tenants_mst_code: Optional[str] = None
    user_mst_code: Optional[str] = None


class ChatRequestSchema(BaseModel):
    """Schema for incoming chat request."""
    message: str = Field(..., min_length=1, description="User message")
    context: ChatContextSchema


class ChatResponseSchema(BaseModel):
    """Schema for chat response."""
    chat_info_code: str
    response: str
    terraform_code: Optional[str] = None  # Extracted Terraform code if any
    service_type: Optional[str] = None  # "s3", "sqs", or "gateway"
    is_ready: bool = False  # Whether configuration is ready to generate
    parameters: Optional[Dict[str, Any]] = None  # Service-specific extracted parameters
    created_at: datetime


class ChatHistorySchema(BaseModel):
    """Schema for chat history response."""
    chat_info_code: str
    messages: List[ChatMessageSchema]
    summary: Optional[str] = None
    context: ChatContextSchema


class GetChatByContextRequest(BaseModel):
    """
    Request schema for fetching chat messages by context combination.

    Note: tenants_mst_code and user_mst_code are NOT included in request -
    they are automatically extracted from JWT authentication and injected by backend.
    """
    infra_vendor_enum: InfraVendorEnum = Field(..., description="Infrastructure vendor (required)")
    applications_mst_code: Optional[str] = Field(None, description="Application code (optional)")
    resource_group_mst_code: Optional[str] = Field(None, description="Resource group code (optional)")
    services_mst_code: Optional[str] = Field(None, description="Service code (optional)")
    environment_enum: Optional[EnvironmentEnum] = Field(None, description="Environment (optional)")


class ChatMessageDetailSchema(BaseModel):
    """Detailed schema for individual chat message including metadata."""
    id: int
    code: str
    role: str
    message: str
    summary_status: bool
    created_at: datetime

    class Config:
        from_attributes = True


class GetChatByContextResponse(BaseModel):
    """Response schema for fetching chat messages by context."""
    chat_info_code: Optional[str] = Field(None, description="Chat session code (null if no chat exists)")
    chat_exists: bool = Field(..., description="Whether a chat session exists for this context")
    total_messages: int = Field(default=0, description="Total number of messages in the chat")
    messages: List[ChatMessageDetailSchema] = Field(default=[], description="List of chat messages")
    context: ChatContextSchema = Field(..., description="The context used for filtering")