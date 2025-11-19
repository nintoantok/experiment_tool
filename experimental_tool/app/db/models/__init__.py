# Import all models to ensure they are registered with SQLAlchemy
# Order matters: import parent models before child models to avoid circular dependency issues

# Base models first
from app.db.models.base_model import Base, BaseModel, AlertBaseConfig

# Reference tables (no dependencies)
from app.db.models.infrastructuretype_ref_model import InfrastructureTypeRefModel
from app.db.models.alerttype_ref_model import AlertTypeRefModel
from app.db.models.region_ref_model import RegionRefModel
from app.db.models.language_ref_model import LanguageRefModel

# Master tables (hierarchical order: tenant -> application -> service/resource_group)
from app.db.models.tenants_mst_model import TenantsMstModel
from app.db.models.applications_mst_model import ApplicationsMstModel
from app.db.models.services_mst_model import ServicesMstModel
from app.db.models.resource_group_mst_model import ResourceGroupMstModel
from app.db.models.user_mst_model import UserMstModel
from app.db.models.invitation_mst_model import InvitationMstModel

# Infrastructure and vendor accounts
from app.db.models.infra_vendor_accounts_mst_model import InfraVendorAccountsMstModel
from app.db.models.obs_vendor_accounts_mst_model import ObsVendorAccountsMstModel
from app.db.models.infrastructure_mst_model import InfrastructureMstModel

# Pipeline tables (order matters: vendor -> pipeline -> run track)
from app.db.models.pipeline_vendor_mst_model import PipelineVendorMstModel
from app.db.models.pipeline_mst_model import PipelineMstModel
from app.db.models.pipeline_run_track_model import PipelineRunTrackModel

# Policy and configuration tables
from app.db.models.monitoring_policy_defaults_ref_model import MonitoringPolicyDefaultsRefModel
from app.db.models.monitoring_policy_overrides_mst_model import MonitoringPolicyOverridesMstModel
from app.db.models.alert_config_model import AlertConfigModel

# Dependency mapping
from app.db.models.service_dependency_map_model import ServiceDependencyMapModel

# AWS Resources
from app.db.models.aws_secrets_parameters_mst_model import AWSSecretsParametersMstModel

# Chat tables
from app.db.models.chat_info_model import ChatInfoModel
from app.db.models.chat_message_model import ChatMessageModel
from app.db.models.chat_summary_model import ChatSummaryModel

# Audit trail (3 normalized tables: actor -> event -> field_change)
from app.db.models.audit_log_model import AuditActorModel, AuditEventModel, AuditFieldChangeModel

__all__ = [
    "Base",
    "BaseModel",
    "AlertBaseConfig",
    "InfrastructureTypeRefModel",
    "AlertTypeRefModel",
    "RegionRefModel",
    "LanguageRefModel",
    "TenantsMstModel",
    "ApplicationsMstModel",
    "ServicesMstModel",
    "ResourceGroupMstModel",
    "UserMstModel",
    "InvitationMstModel",
    "InfraVendorAccountsMstModel",
    "ObsVendorAccountsMstModel",
    "InfrastructureMstModel",
    "PipelineVendorMstModel",
    "PipelineMstModel",
    "PipelineRunTrackModel",
    "MonitoringPolicyDefaultsRefModel",
    "MonitoringPolicyOverridesMstModel",
    "AlertConfigModel",
    "ServiceDependencyMapModel",
    "AWSSecretsParametersMstModel",
    "ChatInfoModel",
    "ChatMessageModel",
    "ChatSummaryModel",
    "AuditActorModel",
    "AuditEventModel",
    "AuditFieldChangeModel",
]
