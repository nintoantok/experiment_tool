from enum import Enum

class ComparatorEnum(str, Enum):
    gt = "gt"
    lt = "lt"
    eq = "eq"
    gte = "gte"
    lte = "lte"

class SeverityEnum(str, Enum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"

class StatusEnum(str, Enum):
    active="active"
    inactive="inactive"

class HttpMethodEnum(str, Enum):
    """HTTP methods supported by Kong Gateway"""
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    DELETE = "DELETE"
    PATCH = "PATCH"
    OPTIONS = "OPTIONS"
    HEAD = "HEAD"

class ThresholdUnitEnum(str, Enum):
    percent = "percent"
    ms = "ms"
    count = "count"
    seconds = "seconds"
    count_per_min = "count/min"
    minutes = "minutes"
    mbps = "mbps"
    event = "event"

class ObsVendorEnum(str, Enum):
    datadog = "datadog"
    grafana_prom = "grafana_prom"
    loki = "loki"
    cloudwatch = "cloudwatch"

class SignalKindEnum(str, Enum):
    metric = "metric"
    log = "log"
    trace = "trace"
    event = "event"

class InfraFamilyEnum(str, Enum):
    workload = "workload" #EC2, Lambda, ECS, etc.
    database = "database" #RDS, DynamoDB, etc.
    infra = "infra" #General infrastructure
    network = "network" #VPC, VPN, etc.
    storage = "storage" #S3, EBS, etc.

class InfraVendorEnum(str, Enum):
    on_prem = "on_prem"
    aws = "aws"
    gcp = "gcp"
    azure = "azure"

class EnvironmentEnum(str, Enum):
    dev = "dev"
    staging = "staging"
    prod = "prod"

class RegionEnum(str, Enum):
    us_east_1 = "us-east-1"
    us_west_2 = "us-west-2"
    eu_west_1 = "eu-west-1"
    ap_southeast_1 = "ap-southeast-1"

class IntegrationStatusEnum(str, Enum):
    INITIATED = "INITIATED"          # Request initiated, waiting for processing
    IN_PROGRESS = "IN_PROGRESS"      # Request is being processed
    SUCCESS = "SUCCESS"              # Response received successfully
    FAILED = "FAILED"                # Call completed but failed (HTTP error, etc.)
    TIMEOUT = "TIMEOUT"              # Request timed out
    RETRYING = "RETRYING"            # Retrying due to transient failure
    CANCELLED = "CANCELLED"          # Request cancelled manually or by logic
    INVALID_RESPONSE = "INVALID_RESPONSE"  # Response received but invalid schema/format
    UNAUTHORIZED = "UNAUTHORIZED"    # Auth or API key error
    RATE_LIMITED = "RATE_LIMITED"    # Hit rate limit or quota
    NETWORK_ERROR = "NETWORK_ERROR"  # Network issue (DNS, connection refused, etc.)

class DeploymentStatusEnum(str, Enum):
    """Deployment workflow status tracking for GitOps pipeline"""
    INITIATED = "INITIATED"                     # Deployment request initiated
    TERRAFORM_GENERATED = "TERRAFORM_GENERATED" # Terragrunt files generated
    GIT_COMMITTED = "GIT_COMMITTED"             # Changes committed to Git
    PR_CREATED = "PR_CREATED"                   # Pull request created
    PR_OPEN = "PR_OPEN"                         # Pull request is open
    PR_APPROVED = "PR_APPROVED"                 # Pull request approved
    PR_MERGED = "PR_MERGED"                     # Pull request merged
    GITOPS_TRIGGERED = "GITOPS_TRIGGERED"       # GitHub Actions workflow triggered
    TERRAFORM_APPLYING = "TERRAFORM_APPLYING"   # Terraform apply in progress
    TERRAFORM_APPLIED = "TERRAFORM_APPLIED"     # Terraform apply completed
    VENDOR_CREATED = "VENDOR_CREATED"           # Resource created in vendor (Datadog/AWS)
    ACTIVE = "ACTIVE"                           # Resource is active and verified
    FAILED = "FAILED"                           # Deployment failed at any stage

class AuthProviderEnum(str, Enum):
    clerk = "clerk"
    auth0 = "auth0"
    cognito = "cognito"
    firebase = "firebase"
    okta = "okta"
    manual = "manual"  # For manually created users

class ServiceTypeEnum(str, Enum):
    API = "API"
    BACKGROUND_SERVICE = "BACKGROUND_SERVICE"

class AWSResourceTypeEnum(str, Enum):
    secret = "secret"
    parameter = "parameter"

class ResourceGroupKindEnum(str, Enum):
    service = "service"
    infra = "infra"

class PipelineAgentEnum(str, Enum):
    aws_codepipeline = "aws_codepipeline"
    azure_devops = "azure_devops"
    github_actions = "github_actions"
    gitlab_ci = "gitlab_ci"
    bitbucket_pipelines = "bitbucket_pipelines"
    circleci = "circleci"
    travisci = "travisci"
    drone = "drone"
    wercker = "wercker"
    buildkite = "buildkite"

class PipelineRunStatusEnum(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    TIMEOUT = "TIMEOUT"

class AuditActionEnum(str, Enum):
    """Audit trail action types"""
    # CRUD Operations
    CREATE = "CREATE"
    READ = "READ"
    UPDATE = "UPDATE"
    DELETE = "DELETE"

    # Authentication & Authorization
    LOGIN = "LOGIN"
    LOGOUT = "LOGOUT"
    LOGIN_FAILED = "LOGIN_FAILED"
    PASSWORD_CHANGE = "PASSWORD_CHANGE"
    PASSWORD_RESET = "PASSWORD_RESET"

    # Access Control
    PERMISSION_GRANT = "PERMISSION_GRANT"
    PERMISSION_REVOKE = "PERMISSION_REVOKE"
    ROLE_ASSIGN = "ROLE_ASSIGN"
    ROLE_REMOVE = "ROLE_REMOVE"

    # Data Export & Reporting
    EXPORT = "EXPORT"
    REPORT_GENERATE = "REPORT_GENERATE"

    # Configuration Changes
    CONFIG_UPDATE = "CONFIG_UPDATE"

    # Integration Actions
    INTEGRATION_CONNECT = "INTEGRATION_CONNECT"
    INTEGRATION_DISCONNECT = "INTEGRATION_DISCONNECT"

    # Pipeline Actions
    PIPELINE_TRIGGER = "PIPELINE_TRIGGER"
    PIPELINE_CANCEL = "PIPELINE_CANCEL"

    # Alert Actions
    ALERT_CREATE = "ALERT_CREATE"
    ALERT_UPDATE = "ALERT_UPDATE"
    ALERT_DELETE = "ALERT_DELETE"
    ALERT_ACKNOWLEDGE = "ALERT_ACKNOWLEDGE"

    # System Events
    SYSTEM_STARTUP = "SYSTEM_STARTUP"
    SYSTEM_SHUTDOWN = "SYSTEM_SHUTDOWN"