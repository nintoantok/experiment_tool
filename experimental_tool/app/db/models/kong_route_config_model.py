from typing import Optional
from sqlalchemy import Column, String, ForeignKey, BigInteger, TIMESTAMP
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy import Enum as SqlEnum
from app.db.models.base_model import BaseModel
from app.core.enum import DeploymentStatusEnum


class KongRouteConfigModel(BaseModel):
    """
    Kong Route Configuration Model
    Represents Kong Gateway routes deployed via GitOps PR workflow.
    """
    __tablename__ = "kong_route_configs"

    # Foreign Keys (nullable for plugin/global routes not tied to a service)
    services_mst_code = Column(
        String(100),
        ForeignKey("services_mst.code", ondelete="CASCADE"),
        nullable=True,
        comment="Service this route belongs to (NULL for plugin/global routes)"
    )

    # Kong Route Configuration
    api_name = Column(
        String(100),
        nullable=False,
        comment="API identifier in kong_configs"
    )
    http_method = Column(
        String(10),
        nullable=False,
        comment="HTTP method (GET, POST, PUT, DELETE, PATCH, OPTIONS)"
    )
    route_path = Column(
        String(500),
        nullable=False,
        comment="Kong route pattern (regex with $ suffix)"
    )

    # PR WORKFLOW TRACKING (following alert_configs pattern)
    creation_status = Column(
        SqlEnum(DeploymentStatusEnum, name="deployment_status_enum"),
        nullable=True,
        default=DeploymentStatusEnum.INITIATED,
        comment="Deployment workflow status"
    )
    creation_status_updated_by = Column(
        String(255),
        nullable=True,
        comment="Email or GitHub username of user/system that updated status"
    )
    creation_status_updated_at = Column(
        TIMESTAMP(timezone=True),
        nullable=True,
        comment="Timestamp of last status update"
    )
    gitops_workflow_id = Column(
        BigInteger,
        ForeignKey("gitops_workflow_detail.id", ondelete="SET NULL"),
        nullable=True,
        comment="Foreign key to gitops_workflow_detail (MANY routes → ONE workflow)"
    )
    resource_identifier = Column(
        String(500),
        nullable=True,
        comment="Kong route ID (populated after deployment)"
    )
    creation_error = Column(
        String(500),
        nullable=True,
        comment="Error message if route creation/deployment failed"
    )

    # RELATIONSHIPS
    service = relationship(
        "ServicesMstModel",
        foreign_keys=[services_mst_code]
    )
    gitops_workflow = relationship(
        "GitopsWorkflowDetailModel",
        back_populates="kong_route_configs",
        foreign_keys=[gitops_workflow_id]
    )

    def __repr__(self):
        return (
            f"<KongRouteConfig(id={self.id}, api_name='{self.api_name}', "
            f"method='{self.http_method}', route='{self.route_path}', "
            f"status='{self.creation_status}')>"
        )
