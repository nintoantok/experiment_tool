from sqlalchemy import Column, String, ForeignKey, Enum as SqlEnum, CheckConstraint, Computed, Boolean
from sqlalchemy.orm import relationship
from app.db.models.base_model import BaseModel
from app.core.enum import ServiceTypeEnum, InfraVendorEnum


class ServicesMstModel(BaseModel):
    """
    Service Master table.
    Stores service information linked to an application.
    """

    __tablename__ = "services_mst"

    # Foreign Key to application_code in ApplicationsMst
    applications_mst_code = Column(
        String(100),
        ForeignKey("applications_mst.code", ondelete="CASCADE"),
        nullable=False,
    )

    tenants_mst_code = Column(
        String(100),
        ForeignKey("tenants_mst.code", ondelete="CASCADE"),
        nullable=False,
    )

    resource_group_mst_code = Column(
         String(100),
        ForeignKey("resource_group_mst.code", ondelete="CASCADE"),
        nullable=False,
    )

    # Service type (API or Background Service)
    service_type = Column(
        SqlEnum(ServiceTypeEnum, name='servicetypeenum'),
        nullable=False,
    )

    # Hosting infrastructure type (EC2, Lambda, ECS, etc.) - REQUIRED
    infrastructuretype_ref_code = Column(
        String(100),
        ForeignKey("infrastructuretype_ref.code", ondelete="RESTRICT"),
        nullable=False,
    )

    # Reference to the actual infrastructure instance where this service is deployed
    # Links to infrastructure_mst which contains vendor account info
    infrastructure_mst_code = Column(
        String(100),
        ForeignKey("infrastructure_mst.code", ondelete="RESTRICT"),
        nullable=True,
    )

    #INFO: Added this as per discussion, Secrets and variable have region depenedancy.
    #TODO: Redo this region later
    # Infrastructure vendor where service is deployed
    infra_vendor_enum = Column(
        SqlEnum(InfraVendorEnum, name='infra_vendor_enum'),
        nullable=False,
        default=InfraVendorEnum.aws,
    )

    # Region where service is deployed (FK to region_ref for cloud vendors)
    region_ref_code = Column(
        String(100),
        ForeignKey("region_ref.code", ondelete="RESTRICT"),
        nullable=True,
    )

    # Custom region for on-prem deployments only
    region_custom = Column(
        String(100),
        nullable=True,
    )

    # Whether service is publicly accessible (has public endpoints)
    is_public_facing = Column(
        Boolean,
        nullable=False,
        default=False,
    )

    # Computed column for unified region access (PostgreSQL 12+)
    # This returns the actual region value (either custom or ref code)
    region_display = Column(
        String(100),
        Computed("COALESCE(region_custom, region_ref_code)"),
    )

    # Relationship to TenantsMstModel
    tenant = relationship(
        "TenantsMstModel",
        foreign_keys=[tenants_mst_code],
    )

    # Relationship to ApplicationsMstModel
    application = relationship(
        "ApplicationsMstModel",
        back_populates="services",
        foreign_keys=[applications_mst_code],
    )

    # Relationship to ResourceGroupMstModel
    resource_group = relationship(
        "ResourceGroupMstModel",
        back_populates="services",
        foreign_keys=[resource_group_mst_code],
    )

    # Relationship to ServiceDependencyMapModel
    dependencies = relationship(
        "ServiceDependencyMapModel",
        back_populates="service"
    )

    # Relationship to RegionRefModel
    region_ref = relationship(
        "RegionRefModel",
        foreign_keys=[region_ref_code],
    )

    # Relationship to InfrastructureTypeRefModel
    infrastructure_type = relationship(
        "InfrastructureTypeRefModel",
        foreign_keys=[infrastructuretype_ref_code],
    )

    # Relationship to InfrastructureMstModel
    infrastructure = relationship(
        "InfrastructureMstModel",
        foreign_keys=[infrastructure_mst_code],
    )

    chat_infos = relationship(
        "ChatInfoModel",
        back_populates="service",
        cascade="all, delete-orphan"
    )

    # Table constraints
    __table_args__ = (
        CheckConstraint(
            "(region_ref_code IS NOT NULL AND region_custom IS NULL) OR "
            "(region_ref_code IS NULL AND region_custom IS NOT NULL)",
            name='chk_services_region_xor'
        ),
        CheckConstraint(
            "region_custom IS NULL OR infra_vendor_enum = 'on_prem'",
            name='chk_services_region_custom_onprem'
        ),
    )

    def __repr__(self):
        return (
            f"<ServicesMst(id={self.id}, code='{self.code}', "
            f"name='{self.name}', vendor='{self.infra_vendor_enum.value}', "
            f"region={self.region_display})>"
        )
