"""Synthesis tests for the data stack (issue #104).

The stack is deploy-neutral: these tests inspect the synthesized CloudFormation
template only. They never create AWS resources.
"""

from __future__ import annotations

import copy

import aws_cdk as cdk
import pytest
from aws_cdk.assertions import Template
from stacks.data import DataStack, _resolve_cors_allowed_origins
from stacks.env_config import load_env_config
from stacks.network import NetworkStack

TABLE_NAMES = {
    'answer-cache',
    'role-cache',
    'metering',
    'job-progress',
    'sessions',
    'chat-history',
}


def _data_template(env_name: str) -> Template:
    app = cdk.App()
    network = NetworkStack(app, f'FinSight-{env_name}-Network', env_name=env_name)
    data = DataStack(app, f'FinSight-{env_name}-Data', env_name=env_name, vpc=network.vpc)
    return Template.from_stack(data)


def _tables(template: Template) -> dict[str, dict[str, object]]:
    resources = template.find_resources('AWS::DynamoDB::Table')
    return {resource['Properties']['TableName']: resource for resource in resources.values()}


def test_every_required_table_is_defined() -> None:
    tables = _tables(_data_template('dev'))

    assert set(tables) == {f'finsight-dev-{name}' for name in TABLE_NAMES}


def test_tables_are_pay_per_request_and_encrypted() -> None:
    for table in _tables(_data_template('dev')).values():
        properties = table['Properties']
        assert properties['BillingMode'] == 'PAY_PER_REQUEST'
        assert properties['SSESpecification'] == {'SSEEnabled': True}


def test_job_progress_rows_are_keyed_by_job_id() -> None:
    table = _tables(_data_template('dev'))['finsight-dev-job-progress']
    key_schema = table['Properties']['KeySchema']

    assert {'AttributeName': 'job_id', 'KeyType': 'HASH'} in key_schema
    assert {'AttributeName': 'company_id', 'KeyType': 'RANGE'} in key_schema


def test_sessions_rows_are_keyed_by_the_opaque_session_id_only() -> None:
    """The BFF resolves a session from the cookie id alone.

    Partitioning by company_id would force every GetItem/DeleteItem to know
    the tenant, which the opaque session id deliberately does not carry.
    """
    table = _tables(_data_template('dev'))['finsight-dev-sessions']
    properties = table['Properties']

    assert properties['KeySchema'] == [{'AttributeName': 'session_id', 'KeyType': 'HASH'}]
    assert properties['AttributeDefinitions'] == [
        {'AttributeName': 'session_id', 'AttributeType': 'S'}
    ]


def test_production_tables_are_retained_with_point_in_time_recovery() -> None:
    for table in _tables(_data_template('prod')).values():
        assert table['DeletionPolicy'] == 'Retain'
        recovery = table['Properties']['PointInTimeRecoverySpecification']
        assert recovery == {'PointInTimeRecoveryEnabled': True}


def test_non_production_tables_are_destroyed_without_point_in_time_recovery() -> None:
    for table in _tables(_data_template('dev')).values():
        assert table['DeletionPolicy'] == 'Delete'
        recovery = table['Properties'].get('PointInTimeRecoverySpecification', {})
        assert recovery.get('PointInTimeRecoveryEnabled') is not True


def test_aurora_cluster_is_the_source_of_truth_and_encrypted() -> None:
    # Only staging uses aurora_pgvector; dev and prod use neon_pgvector
    for env_name in ('staging',):
        template = _data_template(env_name)
        clusters = template.find_resources('AWS::RDS::DBCluster')
        assert len(clusters) == 1
        cluster = next(iter(clusters.values()))
        properties = cluster['Properties']

        assert properties['StorageEncrypted'] is True
        assert properties.get('DeletionProtection') is (env_name == 'prod')
        assert cluster['DeletionPolicy'] == ('Retain' if env_name == 'prod' else 'Delete')


def test_dev_uses_neon_no_aurora_cluster() -> None:
    """Dev environment uses neon_pgvector and should not create Aurora cluster."""
    template = _data_template('dev')
    clusters = template.find_resources('AWS::RDS::DBCluster')
    assert len(clusters) == 0


def test_aurora_backup_retention_comes_from_environment_config() -> None:
    expected = {'staging': 1}
    for env_name, days in expected.items():
        template = _data_template(env_name)
        cluster = next(iter(template.find_resources('AWS::RDS::DBCluster').values()))
        assert cluster['Properties']['BackupRetentionPeriod'] == days


def test_cache_tables_have_ttl_and_tenant_sort_keys() -> None:
    tables = _tables(_data_template('dev'))

    for name in ('answer-cache', 'role-cache'):
        table = tables[f'finsight-dev-{name}']
        assert table['Properties']['TimeToLiveSpecification'] == {
            'AttributeName': 'ttl',
            'Enabled': True,
        }
        assert {'AttributeName': 'sk', 'KeyType': 'RANGE'} in table['Properties']['KeySchema']
        assert {'AttributeName': 'pk', 'KeyType': 'HASH'} in table['Properties']['KeySchema']

    metering = tables['finsight-dev-metering']
    assert {'AttributeName': 'sk', 'KeyType': 'RANGE'} in metering['Properties']['KeySchema']


def test_customer_managed_key_mode_uses_one_kms_key_for_data() -> None:
    env_config = copy.deepcopy(load_env_config('prod'))
    env_config['key_mode'] = 'kms_customer'
    env_config['vector_store'] = 'aurora_pgvector'

    app = cdk.App()
    network = NetworkStack(app, 'FinSight-prod-Network', env_name='prod', env_config=env_config)
    data = DataStack(
        app,
        'FinSight-prod-Data',
        env_name='prod',
        vpc=network.vpc,
        env_config=env_config,
    )
    template = Template.from_stack(data)

    assert len(template.find_resources('AWS::KMS::Key')) == 1
    for table in _tables(template).values():
        specification = table['Properties']['SSESpecification']
        assert specification['SSEEnabled'] is True
        assert specification['SSEType'] == 'KMS'
        assert 'KMSMasterKeyId' in specification

    cluster = next(iter(template.find_resources('AWS::RDS::DBCluster').values()))
    assert cluster['Properties']['StorageEncrypted'] is True
    assert 'KmsKeyId' in cluster['Properties']


def _s3_buckets(template: Template) -> dict[str, dict[str, object]]:
    return template.find_resources('AWS::S3::Bucket')


def test_upload_buckets_have_cors_rule() -> None:
    template = _data_template('dev')
    buckets = _s3_buckets(template)
    assert buckets
    for bucket in buckets.values():
        cors = bucket['Properties'].get('CorsConfiguration')
        assert cors is not None, 'upload bucket is missing CORS configuration'
        rules = cors['CorsRules']
        assert len(rules) == 1
        rule = rules[0]
        assert set(rule['AllowedMethods']) == {'GET', 'PUT', 'HEAD'}
        assert 'ETag' in rule['ExposedHeaders']
        allowed_headers = [str(header).lower() for header in rule['AllowedHeaders']]
        assert '*' in allowed_headers or 'content-type' in allowed_headers


def test_production_upload_buckets_do_not_allow_wildcard_origin() -> None:
    template = _data_template('prod')
    for bucket in _s3_buckets(template).values():
        rule = bucket['Properties']['CorsConfiguration']['CorsRules'][0]
        assert '*' not in rule['AllowedOrigins']


def test_production_upload_buckets_allow_the_deployed_web_origin() -> None:
    """Browsers upload photos directly to S3 with a presigned PUT.

    The preflight is rejected unless the deployed dashboard origin is on the
    bucket CORS rule, which surfaced as "Profile service is unavailable".
    """
    template = _data_template('prod')
    for bucket in _s3_buckets(template).values():
        rule = bucket['Properties']['CorsConfiguration']['CorsRules'][0]
        assert 'https://finsight.sahcreatives.com' in rule['AllowedOrigins']
        assert 'https://app.example.com' not in rule['AllowedOrigins']


def test_production_cors_origins_are_required_not_placeholders() -> None:
    """A missing prod origin must fail synthesis instead of shipping a stub."""
    with pytest.raises(ValueError, match='cors_allowed_origins'):
        _resolve_cors_allowed_origins({'data': {}}, 'prod')
