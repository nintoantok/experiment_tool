from sqlalchemy import Column, String, ForeignKey, Enum as SqlEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from app.db.models.base_model import BaseModel
from app.core.enum import EnvironmentEnum


class PipelineMstModel(BaseModel):
    """
    Pipeline Master table.
    Stores pipeline configurations for CI/CD workflows.
    """

    __tablename__ = "pipeline_mst"

    # Foreign Key to services_mst
    service_mst_code = Column(
        String(100),
        ForeignKey("services_mst.code", ondelete="CASCADE"),
        nullable=False,
    )

    # Foreign Key to pipeline_vendor_mst
    pipeline_vendor_mst_code = Column(
        String(100),
        ForeignKey("pipeline_vendor_mst.code", ondelete="CASCADE"),
        nullable=False,
    )

    # Repository URL
    repo_url = Column(
        String(500),
        nullable=False,
    )

    # Repository branch
    repo_branch = Column(
        String(100),
        nullable=False,
        default="main",
    )

    # Foreign Key to language_ref
    language_ref_code = Column(
        String(100),
        ForeignKey("language_ref.code", ondelete="RESTRICT"),
        nullable=False,
    )

    # Environment (dev, staging, prod)
    environment = Column(
        SqlEnum(EnvironmentEnum, name='environment_enum'),
        nullable=False,
    )

    # Folder/directory path within the repository (optional)
    # Example: "services/payment-api" or "backend"
    folder = Column(
        String(500),
        nullable=True,
    )

    # Authentication configuration (JSONB)
    # Stores only authentication credentials (e.g., GitHub PAT, AWS credentials)
    # Example: {"github_pat": "ghp_..."}
    authentication_config = Column(
        JSONB,
        nullable=True,
    )

    # Deployment configuration (JSONB)
    # Stores deployment-related information:
    # - AWS resources: ecr_repo_url, iam_role_arn
    # - ECS IAM roles: task_execution_role_arn, task_role_arn
    # - Deployment config: cpu, memory, container_port
    # - Tracking info: github_commit_sha, workflow_file_path
    # Example: {
    #   "ecr_repo_url": "123456789.dkr.ecr.us-east-1.amazonaws.com/service-prod",
    #   "iam_role_arn": "arn:aws:iam::123456789:role/GHA-service-prod",
    #   "task_execution_role_arn": "arn:aws:iam::123456789:role/ecsTaskExecutionRole",
    #   "task_role_arn": null,
    #   "cpu": "512",
    #   "memory": "1024",
    #   "container_port": 8080,
    #   "github_commit_sha": "abc123def",
    #   "workflow_file_path": ".github/workflows/deploy-service-prod.yml"
    # }
    deployment_config = Column(
        JSONB,
        nullable=True,
        comment="Deployment configuration: ECR repo, IAM roles, CPU, memory, ports, commit info"
    )

    # Relationship to ServicesMstModel
    service = relationship(
        "ServicesMstModel",
        foreign_keys=[service_mst_code],
    )

    # Relationship to PipelineVendorMstModel
    pipeline_vendor = relationship(
        "PipelineVendorMstModel",
        back_populates="pipelines",
        foreign_keys=[pipeline_vendor_mst_code],
    )

    # Relationship to LanguageRefModel
    language_ref = relationship(
        "LanguageRefModel",
        back_populates="pipelines",
        foreign_keys=[language_ref_code],
    )

    # Relationship to PipelineRunTrackModel
    pipeline_runs = relationship(
        "PipelineRunTrackModel",
        back_populates="pipeline",
    )

    def __repr__(self):
        return (
            f"<PipelineMst(id={self.id}, code='{self.code}', "
            f"name='{self.name}', repo_url='{self.repo_url}', "
            f"branch='{self.repo_branch}', environment='{self.environment.value}')>"
        )
