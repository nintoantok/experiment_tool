from sqlalchemy import Column, String
from sqlalchemy.orm import relationship
from app.db.models.base_model import BaseModel


class TenantsMstModel(BaseModel):
    """
    Tenant Master table.
    Stores tenant information.
    """

    __tablename__ = "tenants_mst"

    # Organization subdomain (from Clerk)
    subdomain = Column(String(100), unique=True, nullable=True)

    # Relationship — link by tenant_code instead of tenant_id
    applications = relationship(
        "ApplicationsMstModel",
        back_populates="tenant",
        cascade="all, delete-orphan"
    )

    chat_infos = relationship(
        "ChatInfoModel",
        back_populates="tenant",
        cascade="all, delete-orphan"
    )

    def __repr__(self):
        return (
            f"<TenantsMst(id={self.id}, tenant_code='{self.code}', "
            f"tenant_name='{self.name}')>"
        )
