"""
LangFuse Service for logging chat interactions and monitoring
"""
import asyncio
import logging
import os
from typing import Dict, Any
from datetime import datetime
from langfuse import Langfuse

from app.core.config import settings

logger = logging.getLogger(__name__)


class LangFuseService:
    """Service for logging chat interactions to LangFuse"""

    def __init__(self):
        self.client = None
        self._initialized = False

    def _initialize_client(self):
        """Lazy initialization of LangFuse client"""
        if self._initialized:
            return

        try:
            if settings.langfuse_secret_key and settings.langfuse_public_key:
                # Set environment variables for LangFuse client
                os.environ['LANGFUSE_SECRET_KEY'] = settings.langfuse_secret_key
                os.environ['LANGFUSE_PUBLIC_KEY'] = settings.langfuse_public_key
                os.environ['LANGFUSE_HOST'] = settings.langfuse_host

                # Initialize client
                self.client = Langfuse()
                logger.info("LangFuse client initialized successfully")
            else:
                logger.warning("LangFuse keys not configured, logging disabled")
                self.client = None
        except Exception as e:
            logger.error(f"Failed to initialize LangFuse client: {str(e)}")
            self.client = None
        finally:
            self._initialized = True

    async def log_chat_interaction(
        self,
        user_query: str,
        ai_response: str,
        metadata: Dict[str, Any]
    ) -> bool:
        """
        Log a chat interaction to LangFuse

        Args:
            user_query: The user's input message
            ai_response: The AI's response
            metadata: Additional context (user_id, chat_info_code, etc.)

        Returns:
            bool: True if logging successful, False otherwise
        """
        try:
            self._initialize_client()

            if not self.client:
                logger.debug("LangFuse client not available, skipping logging")
                return False

            # Run in thread pool to avoid blocking async operations
            await asyncio.get_event_loop().run_in_executor(
                None,
                self._log_sync,
                user_query,
                ai_response,
                metadata
            )

            return True

        except Exception as e:
            logger.error(f"Failed to log chat interaction: {str(e)}")
            return False

    def _log_sync(self, user_query: str, ai_response: str, metadata: Dict[str, Any]):
        """Synchronous logging method to run in thread pool"""
        try:
            # Extract metadata
            user_id = metadata.get("user_mst_code", "anonymous")
            tenant_id = metadata.get("tenants_mst_code", "unknown")
            chat_code = metadata.get("chat_info_code", "")
            infra_vendor = metadata.get("infra_vendor_enum", "")
            environment = metadata.get("environment_enum", "")
            application = metadata.get("applications_mst_code", "")
            resource_group = metadata.get("resource_group_mst_code", "")
            service = metadata.get("services_mst_code", "")
            model_name = metadata.get("model_used", settings.openai_model)
            terraform_code = metadata.get("terraform_code")

            generation_metadata = {
                "user_id": user_id,
                "tenant_id": tenant_id,
                "chat_code": chat_code,
                "infra_vendor": infra_vendor,
                "environment": environment,
                "application": application,
                "resource_group": resource_group,
                "service": service,
                "has_terraform_code": terraform_code is not None,
                "timestamp": datetime.utcnow().isoformat()
            }

            # Structure input as chat format with conversation history
            chat_input = []

            # Add conversation messages if available
            conversation_messages = metadata.get("conversation_messages", [])
            if conversation_messages:
                seen_messages = set()
                summary_content = ""

                for msg in conversation_messages:
                    msg_type = msg.__class__.__name__
                    content = getattr(msg, 'content', '').strip()

                    if not content:
                        continue

                    # Extract conversation summary if present
                    if msg_type == "SystemMessage" and "Summary of earlier conversation" in content:
                        summary_content = content
                        logger.info(f"[LANGFUSE] Found conversation summary: {len(content)} chars")
                        continue

                    # Create unique identifier to avoid duplicates
                    msg_id = f"{msg_type}:{content[:100]}"
                    if msg_id in seen_messages:
                        continue
                    seen_messages.add(msg_id)

                    if msg_type == "SystemMessage":
                        chat_input.append({"role": "system", "content": content})
                    elif msg_type == "HumanMessage":
                        chat_input.append({"role": "user", "content": content})
                    elif msg_type == "AIMessage":
                        chat_input.append({"role": "assistant", "content": content})

                # Add conversation summary at the beginning if found
                if summary_content and chat_input:
                    insert_index = 1 if chat_input and chat_input[0]["role"] == "system" else 0
                    chat_input.insert(insert_index, {
                        "role": "system",
                        "content": f"📋 {summary_content}"
                    })
                    logger.info(f"[LANGFUSE] Added conversation summary to chat_input at index {insert_index}")
            else:
                # Fallback: just add the current query
                infrastructure_context = metadata.get("infrastructure_context", "")
                if infrastructure_context:
                    chat_input.append({"role": "system", "content": f"Infrastructure Context:\n{infrastructure_context}"})
                chat_input.append({"role": "user", "content": user_query})

            # Log to LangFuse
            with self.client.start_as_current_generation(
                name="infrastructure_chat_interaction",
                model=model_name,
                input=chat_input,
                output=ai_response,
                metadata=generation_metadata
            ) as generation:
                # Update trace-level info (user_id, session_id belong here)
                generation.update_trace(
                    user_id=user_id,
                    session_id=chat_code
                )

            # Flush to ensure data is sent
            self.client.flush()
            logger.debug(f"Successfully logged chat interaction for session {chat_code}")

        except Exception as e:
            logger.error(f"Sync logging failed: {str(e)}")
            raise

    async def log_error(
        self,
        error: Exception,
        context: Dict[str, Any]
    ) -> bool:
        """
        Log errors to LangFuse for monitoring

        Args:
            error: The exception that occurred
            context: Additional context about the error

        Returns:
            bool: True if logging successful, False otherwise
        """
        try:
            self._initialize_client()

            if not self.client:
                return False

            await asyncio.get_event_loop().run_in_executor(
                None,
                self._log_error_sync,
                error,
                context
            )

            return True

        except Exception as e:
            logger.error(f"Failed to log error: {str(e)}")
            return False

    def _log_error_sync(self, error: Exception, context: Dict[str, Any]):
        """Synchronous error logging"""
        try:
            user_id = context.get("user_mst_code", "unknown")
            chat_code = context.get("chat_info_code", "unknown")

            # Create a span for the error using the correct API
            with self.client.start_as_current_span(
                name="chat_error"
            ) as span:
                # Update the span with error details
                span.update(
                    level="ERROR",
                    status_message=str(error),
                    user_id=user_id,
                    session_id=chat_code,
                    metadata={
                        "user_id": user_id,
                        "chat_info_code": chat_code,
                        "error_type": type(error).__name__,
                        "error_message": str(error),
                        "context": context,
                        "timestamp": datetime.utcnow().isoformat()
                    }
                )

            self.client.flush()
            logger.debug("Successfully logged error to LangFuse")

        except Exception as e:
            logger.error(f"Sync error logging failed: {str(e)}")
            raise

    def shutdown(self):
        """Cleanup resources"""
        try:
            if self.client:
                self.client.flush()
                logger.info("LangFuse service shutdown complete")
        except Exception as e:
            logger.error(f"Error during LangFuse shutdown: {str(e)}")


# Singleton instance
langfuse_service = LangFuseService()