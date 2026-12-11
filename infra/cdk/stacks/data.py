from __future__ import annotations

from typing import Any

from aws_cdk import Duration, RemovalPolicy, Stack
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_kms as kms
from aws_cdk import aws_rds as rds
from aws_cdk import aws_s3 as s3
from constructs import Construct

from stacks.env_config import load_env_config, uses_aurora_vpc

_ORIGIN_KEYS = (
    'cors_allowed_origins',
    'allowed_origins',
    'allowed_cors_origins',
    'cors_origins',
    'web_origins',
    'frontend_origins',
    'app_origins',
    'api_origins',
    'allowed_web_origins',
    'origins',
    'web_origin',
    'frontend_origin',
    'app_origin',
    'origin',
    'allowed_origin',
)
_ORIGIN_CONTAINER_KEYS = (
    'cors',
    'web',
    'frontend',
    'app',
    'ui',
    'frontend_app',
    'storage',
    'data',
    'network',
    'edge',
    'http',
)


def _collect_cors_allowed_origins(value: object, origins: list[str], seen: set[str]) -> None:
    if value is None:
        return
    if isinstance(value, str):
        candidate = value.strip()
        if candidate and candidate not in seen:
            seen.add(candidate)
            origins.append(candidate)
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        for item in value:
            _collect_cors_allowed_origins(item, origins, seen)
        return
    if not isinstance(value, dict):
        return
    for key in _ORIGIN_KEYS:
        if key in value:
            _collect_cors_allowed_origins(value[key], origins, seen)
    for container in _ORIGIN_CONTAINER_KEYS:
        nested = value.get(container)
        if isinstance(nested, dict):
            for key in _ORIGIN_KEYS:
                if key in nested:
                    _collect_cors_allowed_origins(nested[key], origins, seen)


# Retired placeholder origin. It must never reach a deployed bucket: the
# browser preflight from the real dashboard origin would be rejected.
_PLACEHOLDER_ORIGINS = frozenset({'https://app.example.com'})


def _resolve_cors_allowed_origins(config: dict[str, Any], env_name: str) -> list[str]:
    origins: list[str] = []
    seen: set[str] = set()
    _collect_cors_allowed_origins(config, origins, seen)
    origins = [origin for origin in origins if origin not in _PLACEHOLDER_ORIGINS]
    if origins:
        return origins
    if str(env_name).lower() in {'prod', 'production'}:
        raise ValueError(
            f'Environment {env_name!r} is missing data.cors_allowed_origins; '
            'set it to the deployed dashboard origin(s) so browser uploads '
            'pass the S3 preflight'
        )
    return ['*', 'http://localhost:3000', 'http://127.0.0.1:3000']


_REMOVAL_POLICIES = {
    'retain': RemovalPolicy.RETAIN,
    'destroy': RemovalPolicy.DESTROY,
}

# CORS is required for browser PUT/GET/HEAD requests against presigned S3
# upload URLs.  Origins are resolved from environment config (see
# ``stacks.cors_config``) so they are never hard-coded per env.
_CORS_ALLOWED_HEADERS = ['*']
_CORS_EXPOSED_HEADERS = ['ETag']
_CORS_MAX_AGE_SECONDS = 3000


def _required(config: dict[str, Any], key: str) -> object:
    if key not in config or config[key] is None:
        raise ValueError(f'Missing required data setting: {key!r}')
    return config[key]


def _required_section(config: dict[str, Any], key: str) -> dict[str, Any]:
    value = _required(config, key)
    if not isinstance(value, dict):
        raise TypeError(f'Data setting {key!r} must be a mapping')
    return value


def _removal_policy(config: dict[str, Any]) -> RemovalPolicy:
    name = str(_required(config, 'removal_policy')).lower()
    try:
        return _REMOVAL_POLICIES[name]
    except KeyError as exc:
        raise ValueError(
            f'Unknown removal_policy {name!r}; expected one of {sorted(_REMOVAL_POLICIES)}'
        ) from exc


def _encryption(
    scope: Construct, env_name: str, key_mode: str, removal_policy: RemovalPolicy
) -> tuple[dynamodb.TableEncryption, s3.BucketEncryption, kms.IKey | None]:
    """Return the table, bucket and Aurora key settings for one key mode."""
    if key_mode == 'aws_managed':
        return (
            dynamodb.TableEncryption.AWS_MANAGED,
            s3.BucketEncryption.S3_MANAGED,
            None,
        )
    if key_mode == 'kms_customer':
        key = kms.Key(
            scope,
            f'DataKey{env_name}',
            description=f'FinSight {env_name} data key',
            enable_key_rotation=True,
            removal_policy=removal_policy,
        )
        return (
            dynamodb.TableEncryption.CUSTOMER_MANAGED,
            s3.BucketEncryption.KMS,
            key,
        )
    raise ValueError(f'Unknown key_mode {key_mode!r}; expected aws_managed or kms_customer')


def _dynamo_table(
    scope: Construct,
    construct_id: str,
    *,
    table_name: str,
    partition_key: str,
    sort_key: str | None = None,
    encryption: dynamodb.TableEncryption,
    encryption_key: kms.IKey | None,
    point_in_time_recovery: bool,
    removal_policy: RemovalPolicy,
    time_to_live_attribute: str | None = None,
) -> dynamodb.Table:
    """Build one encrypted pay-per-request table with environment retention.

    DynamoDB holds rebuildable views and caches only. Aurora remains the source
    of truth, so a lost table can be rebuilt from Aurora without data loss.
    """
    key_kwargs: dict[str, Any] = {}
    if encryption_key is not None:
        key_kwargs['encryption_key'] = encryption_key
    if sort_key is not None:
        key_kwargs['sort_key'] = dynamodb.Attribute(
            name=sort_key, type=dynamodb.AttributeType.STRING
        )
    return dynamodb.Table(
        scope,
        construct_id,
        table_name=table_name,
        partition_key=dynamodb.Attribute(name=partition_key, type=dynamodb.AttributeType.STRING),
        billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
        encryption=encryption,
        point_in_time_recovery=point_in_time_recovery,
        time_to_live_attribute=time_to_live_attribute,
        removal_policy=removal_policy,
        **key_kwargs,
    )


class DataStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        env_name: str,
        vpc: ec2.Vpc | None = None,
        env_config: dict[str, Any] | None = None,
        **kwargs: object,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        config = env_config if env_config is not None else load_env_config(env_name)
        removal_policy = _removal_policy(config)
        data_config = _required_section(config, 'data')
        point_in_time_recovery = bool(_required(data_config, 'point_in_time_recovery'))
        aurora_backup_days = int(_required(data_config, 'aurora_backup_retention_days'))
        aurora_deletion_protection = bool(_required(data_config, 'aurora_deletion_protection'))
        table_encryption, bucket_encryption, encryption_key = _encryption(
            self, env_name, str(_required(config, 'key_mode')), removal_policy
        )
        bucket_key_kwargs: dict[str, Any] = {}
        if encryption_key is not None:
            bucket_key_kwargs['encryption_key'] = encryption_key
        table_kwargs: dict[str, Any] = {
            'encryption': table_encryption,
            'encryption_key': encryption_key,
            'point_in_time_recovery': point_in_time_recovery,
            'removal_policy': removal_policy,
        }

        # The same switch gates Aurora and its VPC. The pilot needs only the
        # VPC-independent buckets and tables, so no VPC is supplied there.
        use_aurora = uses_aurora_vpc(env_name, config)
        if use_aurora and vpc is None:
            raise ValueError(f'Environment {env_name!r} uses aurora_pgvector and requires a VPC')

        cors_allowed_origins = _resolve_cors_allowed_origins(config, env_name)
        cors_rule = s3.CorsRule(
            allowed_methods=[
                s3.HttpMethods.GET,
                s3.HttpMethods.PUT,
                s3.HttpMethods.HEAD,
            ],
            allowed_origins=cors_allowed_origins,
            allowed_headers=_CORS_ALLOWED_HEADERS,
            exposed_headers=_CORS_EXPOSED_HEADERS,
            max_age=_CORS_MAX_AGE_SECONDS,
        )

        # S3 buckets (parameterized by env)
        self.documents_bucket = s3.Bucket(
            self,
            f'DocumentsBucket{env_name}',
            bucket_name=f'finsight-{env_name}-documents',
            encryption=bucket_encryption,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            removal_policy=removal_policy,
            auto_delete_objects=removal_policy == RemovalPolicy.DESTROY,
            cors=[cors_rule],
            **bucket_key_kwargs,
        )
        self.reports_bucket = s3.Bucket(
            self,
            f'ReportsBucket{env_name}',
            bucket_name=f'finsight-{env_name}-reports',
            encryption=bucket_encryption,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            removal_policy=removal_policy,
            auto_delete_objects=removal_policy == RemovalPolicy.DESTROY,
            cors=[cors_rule],
            **bucket_key_kwargs,
        )
        self.backups_bucket = s3.Bucket(
            self,
            f'BackupsBucket{env_name}',
            bucket_name=f'finsight-{env_name}-backups',
            encryption=bucket_encryption,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            removal_policy=removal_policy,
            auto_delete_objects=removal_policy == RemovalPolicy.DESTROY,
            cors=[cors_rule],
            **bucket_key_kwargs,
        )

        # DynamoDB: rebuildable views and caches. Aurora is the sole source of
        # truth for job state; every row here can be recreated from Aurora and
        # the supporting Postgres records.
        self.answer_cache = _dynamo_table(
            self,
            f'AnswerCache{env_name}',
            table_name=f'finsight-{env_name}-answer-cache',
            partition_key='pk',
            sort_key='sk',
            time_to_live_attribute='ttl',
            **table_kwargs,
        )
        self.role_cache = _dynamo_table(
            self,
            f'RoleCache{env_name}',
            table_name=f'finsight-{env_name}-role-cache',
            partition_key='pk',
            sort_key='sk',
            time_to_live_attribute='ttl',
            **table_kwargs,
        )
        self.metering = _dynamo_table(
            self,
            f'Metering{env_name}',
            table_name=f'finsight-{env_name}-metering',
            partition_key='pk',
            sort_key='sk',
            **table_kwargs,
        )
        self.job_progress = _dynamo_table(
            self,
            f'JobProgress{env_name}',
            table_name=f'finsight-{env_name}-job-progress',
            partition_key='job_id',
            sort_key='company_id',
            **table_kwargs,
        )
        # Sessions are looked up by the opaque session id the BFF receives in
        # the cookie, so session_id is the partition key. The company id is a
        # plain attribute: partitioning by it would make every read/write
        # require the cookie to carry the tenant as well.
        self.sessions = _dynamo_table(
            self,
            f'Sessions{env_name}',
            table_name=f'finsight-{env_name}-sessions',
            partition_key='session_id',
            **table_kwargs,
        )
        self.chat_history = _dynamo_table(
            self,
            f'ChatHistory{env_name}',
            table_name=f'finsight-{env_name}-chat-history',
            partition_key='company_id',
            sort_key='message_id',
            **table_kwargs,
        )

        # Aurora PostgreSQL with pgvector (parameterized; no hardcoded creds).
        # Aurora is the source of truth for documents, jobs and chat metadata.
        # Only created when vector_store == 'aurora_pgvector'.
        if use_aurora:
            aurora_kwargs: dict[str, Any] = {}
            if encryption_key is not None:
                aurora_kwargs['storage_encryption_key'] = encryption_key
            self.cluster = rds.DatabaseCluster(
                self,
                f'AuroraCluster{env_name}',
                engine=rds.DatabaseClusterEngine.aurora_postgres(
                    version=rds.AuroraPostgresEngineVersion.VER_16_4
                ),
                writer=rds.ClusterInstance.provisioned('writer'),
                vpc=vpc,
                default_database_name=f'finsight_{env_name}',
                storage_encrypted=True,
                backup=rds.BackupProps(retention=Duration.days(aurora_backup_days)),
                deletion_protection=aurora_deletion_protection,
                removal_policy=removal_policy,
                **aurora_kwargs,
            )
            self.source_of_truth = self.cluster
        else:
            self.cluster = None
            self.source_of_truth = None
