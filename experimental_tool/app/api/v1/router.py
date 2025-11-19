from fastapi import APIRouter
from app.api.v1.endpoints import (
    auth,
    user_signup,
    invitations,
    team_members,
    obs_alerts_mgmt,
    services,
    applications,
    clerk_webhook,
    datadog_mgmt,
    monitoring_policies,
    alert_types,
    infrastructure_types,
    resource_groups,
    regions,
    pipeline,
    pipeline_mgmt,
    environment_variable,
    secrets_parameters,
    github_mgmt,
    terragrunt_mgmt,
    chat,
    language_ref,
    audit_trail
)


# Create main API v1 router
api_router = APIRouter()

# Include all endpoint routers
api_router.include_router(
    auth.router,
    prefix="/auth",
    tags=["Authentication"]
)

# User signup endpoint
api_router.include_router(
    user_signup.router,
    tags=["User Signup"]
)

# Invitations endpoint
api_router.include_router(
    invitations.router,
    tags=["Invitations"]
)

# Team Members endpoint
api_router.include_router(
    team_members.router,
    tags=["Team Members"]
)

api_router.include_router(
    obs_alerts_mgmt.router,
    prefix="/alerts",
    tags=["Alerts Management"]
)

api_router.include_router(
    services.router,
    prefix="/services",
    tags=["Services"]
)

api_router.include_router(
    applications.router,
    prefix="/applications",
    tags=["Applications"]
)

api_router.include_router(
    monitoring_policies.router,
    prefix="/monitoring-policies",
    tags=["Monitoring Policies"]
)

api_router.include_router(
    clerk_webhook.router,
    prefix="/webhooks",
    tags=["Webhooks"]
)

api_router.include_router(
    datadog_mgmt.router,
    prefix="/datadog-mgmt",
    tags=["Datadog Management"]
)

api_router.include_router(
    alert_types.router,
    prefix="/alert-types",
    tags=["Reference Data"]
)

api_router.include_router(
    infrastructure_types.router,
    prefix="/infrastructure-types",
    tags=["Reference Data"]
)

api_router.include_router(
    resource_groups.router,
    prefix="/resource-groups",
    tags=["Reference Data"]
)

api_router.include_router(
    regions.router,
    prefix="/regions",
    tags=["Reference Data"]
)

api_router.include_router(
    pipeline.router,
    prefix="/pipelines",
    tags=["Pipelines"]
)

api_router.include_router(
    pipeline_mgmt.router,
    prefix="/pipeline-management",
    tags=["Pipeline Management"]
)

api_router.include_router(
    environment_variable.router,
    prefix="/environment-variables",
    tags=["Environment Variables"]
)

api_router.include_router(
    secrets_parameters.router,
    prefix="/secrets-parameters",
    tags=["Secrets & Parameters Management"]
)

api_router.include_router(
    github_mgmt.router,
    prefix="/github",
    tags=["GitHub Integration"]
)

api_router.include_router(
    terragrunt_mgmt.router,
    prefix="/terragrunt",
    tags=["Terragrunt Management"]
)

api_router.include_router(
    chat.router,
    prefix="",
    tags=["Chat"]
)

api_router.include_router(
    language_ref.router,
    prefix="/languages",
    tags=["Language Reference"]
)

api_router.include_router(
    audit_trail.router,
    prefix="/audit-trail",
    tags=["Audit Trail"]
)
