from typing import Optional
from pydantic import BaseModel, Field
from datetime import datetime


class GitopsWorkflowDetailInfo(BaseModel):
    """
    Response schema for GitOps workflow detail information.

    Used to provide PR and workflow execution details in API responses.
    """
    id: int = Field(..., description="Workflow record ID")
    code: str = Field(..., description="Unique workflow code")
    name: str = Field(..., description="Workflow name")
    git_repository: Optional[str] = Field(None, description="GitHub repository")
    git_branch: Optional[str] = Field(None, description="Feature branch name")
    git_commit_sha: Optional[str] = Field(None, description="Git commit SHA")
    pr_number: Optional[int] = Field(None, description="GitHub pull request number")
    pr_url: Optional[str] = Field(None, description="Direct URL to pull request")
    workflow_run_id: Optional[str] = Field(None, description="GitHub Actions workflow run ID")
    workflow_run_url: Optional[str] = Field(None, description="Direct URL to workflow logs")
    run_initiated_at: Optional[datetime] = Field(None, description="When workflow started")
    run_completed_at: Optional[datetime] = Field(None, description="When workflow completed")
    created_at: Optional[datetime] = Field(None, description="When record was created")

    class Config:
        from_attributes = True  # Pydantic v2 (was orm_mode in v1)
