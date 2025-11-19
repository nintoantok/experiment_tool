from sqlalchemy import Column, String, Integer, TIMESTAMP
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from app.db.models.base_model import BaseModel


class GitopsWorkflowDetailModel(BaseModel):
    """
    Model for tracking GitHub PR and workflow execution details.

    This table stores shared workflow information for deployments.
    Multiple resources (alerts/infrastructure) can reference the same workflow.

    Relationship: MANY resources → ONE workflow (via gitops_workflow_id FK)

    Example:
        Bulk deployment of 25 alerts creates:
        - 25 alert_configs records
        - 1 gitops_workflow_detail record (this table)
        - All 25 alerts have gitops_workflow_id pointing to same workflow
    """

    __tablename__ = "gitops_workflow_detail"

    # GIT TRACKING
    git_repository = Column(
        String(200),
        nullable=True,
        comment="GitHub repository (e.g., 'regobs/datadog-terraform-repo')"
    )
    git_branch = Column(
        String(100),
        nullable=True,
        comment="Feature branch name"
    )
    git_commit_sha = Column(
        String(40),
        nullable=True,
        comment="Git commit SHA that triggered workflow"
    )

    # PULL REQUEST TRACKING
    pr_number = Column(
        Integer,
        nullable=True,
        comment="GitHub pull request number"
    )
    pr_url = Column(
        String(500),
        nullable=True,
        comment="Direct URL to pull request"
    )

    # GITHUB ACTIONS WORKFLOW (for future webhook integration)
    workflow_run_id = Column(
        String(100),
        nullable=True,
        comment="GitHub Actions workflow run ID"
    )
    workflow_run_url = Column(
        String(500),
        nullable=True,
        comment="Direct URL to workflow run logs"
    )
    workflow_run_outputs = Column(
        JSONB,
        nullable=True,
        comment="Terraform outputs (monitor IDs, ARNs, etc.)"
    )

    # WORKFLOW TIMING (for future webhook integration)
    run_initiated_at = Column(
        TIMESTAMP(timezone=True),
        nullable=True,
        comment="When workflow execution started"
    )
    run_completed_at = Column(
        TIMESTAMP(timezone=True),
        nullable=True,
        comment="When workflow execution completed"
    )

    # RELATIONSHIPS
    # Back-reference to alerts using this workflow
    alert_configs = relationship(
        "AlertConfigModel",
        back_populates="gitops_workflow",
        foreign_keys="[AlertConfigModel.gitops_workflow_id]"
    )

    # Back-reference to Kong routes using this workflow
    kong_route_configs = relationship(
        "KongRouteConfigModel",
        back_populates="gitops_workflow",
        foreign_keys="[KongRouteConfigModel.gitops_workflow_id]"
    )

    # Back-reference to infrastructure records using this workflow
    infrastructure_records = relationship(
        "InfrastructureMstModel",
        back_populates="gitops_workflow",
        foreign_keys="[InfrastructureMstModel.gitops_workflow_id]"
    )
