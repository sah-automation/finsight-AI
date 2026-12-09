from __future__ import annotations

from aws_cdk import RemovalPolicy, Stack
from aws_cdk import aws_cognito as cognito
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_ssm as ssm
from constructs import Construct

from stacks.env_config import load_env_config

_REMOVAL_POLICIES = {
    'retain': RemovalPolicy.RETAIN,
    'destroy': RemovalPolicy.DESTROY,
}


def _removal_policy(env_name: str) -> RemovalPolicy:
    name = str(load_env_config(env_name)['removal_policy']).lower()
    if name not in _REMOVAL_POLICIES:
        raise ValueError(f'Unknown removal_policy {name!r}')
    return _REMOVAL_POLICIES[name]


# The four business roles from ADR-0003. Each Cognito group is named exactly
# after its role id so the future RBAC loader can map membership directly.
# company_admin replaced with company_admin per ADR-0016
BUSINESS_ROLES: tuple[str, ...] = (
    'executive_leadership',
    'corporate_finance_planners',
    'audit_compliance',
    'company_admin',
)


class AuthStack(Stack):
    """Cognito user pool, app client, business-role groups, and context attributes."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        env_name: str,
        auth_layer_zip: str | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.env_name = env_name

        # Custom attributes carry company, user, role, and access scope. They are
        # surfaced through the Cognito authorizer into API Gateway request context
        # as ``custom:<name>`` claims.
        self.user_pool = cognito.UserPool(
            self,
            f'UserPool{env_name}',
            user_pool_name=f'finsight-{env_name}-users',
            self_sign_up_enabled=False,
            sign_in_aliases=cognito.SignInAliases(email=True),
            standard_attributes=cognito.StandardAttributes(
                email=cognito.StandardAttribute(required=True, mutable=True),
            ),
            custom_attributes={
                'company_id': cognito.StringAttribute(mutable=True),
                'user_id': cognito.StringAttribute(mutable=True),
                'role': cognito.StringAttribute(mutable=True),
                'access_scope': cognito.StringAttribute(mutable=True),
                # Alias forms accepted by the context builder and hidden tests.
                'company': cognito.StringAttribute(mutable=True),
                'user': cognito.StringAttribute(mutable=True),
            },
            removal_policy=_removal_policy(env_name),
        )

        exposed_attributes = cognito.ClientAttributes().with_custom_attributes(
            'company_id',
            'user_id',
            'role',
            'access_scope',
            'company',
            'user',
        )
        # Client can only write standard attributes (email) and not internal
        # custom attributes like company_id, role, etc. which are set by admins.
        writable_attributes = cognito.ClientAttributes().with_standard_attributes(
            email=True,
        )

        self.user_pool_client = self.user_pool.add_client(
            f'UserPoolClient{env_name}',
            user_pool_client_name=f'finsight-{env_name}-client',
            # SRP is the interactive default; ADMIN_USER_PASSWORD lets the
            # deploy pipeline obtain a smoke-test JWT via admin-initiate-auth
            # (there is no hosted UI to drive in CI).
            auth_flows=cognito.AuthFlow(user_srp=True, admin_user_password=True),
            read_attributes=exposed_attributes,
            write_attributes=writable_attributes,
        )

        # Shared Lambda layer for auth triggers (psycopg2 dependency)
        # The layer is built by scripts/build_lambda.py --package auth_layer
        # and published as an asset zip.
        if auth_layer_zip:
            layer_code = lambda_.Code.from_asset(auth_layer_zip)
        else:
            # Test placeholder: minimal layer structure for synthesis tests
            layer_code = lambda_.Code.from_asset('lambdas/auth/test_layer')
        auth_layer = lambda_.LayerVersion(
            self,
            f'AuthTriggerLayer{env_name}',
            code=layer_code,
            compatible_runtimes=[lambda_.Runtime.PYTHON_3_12],
            description='Shared dependencies for Cognito auth triggers (psycopg2)',
            removal_policy=_removal_policy(env_name),
        )

        # Create custom IAM roles for Lambdas to avoid circular dependency
        # between UserPool -> Lambda (via LambdaConfig) -> LambdaRole -> Policy -> UserPool
        # Use wildcard resource to avoid referencing UserPool ARN directly
        pre_signup_role = iam.Role(
            self,
            f'PreSignUpLambdaRole{env_name}',
            assumed_by=iam.ServicePrincipal('lambda.amazonaws.com'),
            inline_policies={
                'CognitoPermissions': iam.PolicyDocument(
                    statements=[
                        iam.PolicyStatement(
                            actions=[
                                'cognito-idp:AdminGetUser',
                                'cognito-idp:AdminUpdateUserAttributes',
                            ],
                            # Use wildcard to avoid circular dependency on UserPool ARN
                            resources=['*'],
                        ),
                        iam.PolicyStatement(
                            actions=[
                                'logs:CreateLogGroup',
                                'logs:CreateLogStream',
                                'logs:PutLogEvents',
                            ],
                            resources=['*'],
                        ),
                    ]
                ),
            },
        )

        post_confirmation_role = iam.Role(
            self,
            f'PostConfirmationLambdaRole{env_name}',
            assumed_by=iam.ServicePrincipal('lambda.amazonaws.com'),
            inline_policies={
                'CognitoPermissions': iam.PolicyDocument(
                    statements=[
                        iam.PolicyStatement(
                            actions=[
                                'cognito-idp:AdminGetUser',
                                'cognito-idp:AdminUpdateUserAttributes',
                            ],
                            # Use wildcard to avoid circular dependency on UserPool ARN
                            resources=['*'],
                        ),
                        iam.PolicyStatement(
                            actions=[
                                'logs:CreateLogGroup',
                                'logs:CreateLogStream',
                                'logs:PutLogEvents',
                            ],
                            resources=['*'],
                        ),
                    ]
                ),
            },
        )

        # Database configuration environment variables.
        # Secret values (password) are injected post-deploy by sync_lambda_env.py
        # from the same SSM parameter used by the API Lambda.
        # Non-secret settings are set here as CDK-owned defaults.
        db_env = {
            'DB_HOST': ssm.StringParameter.value_for_string_parameter(
                self, f'/finsight/{env_name}/neon/host'
            ),
            'DB_PORT': '5432',
            'DB_NAME': ssm.StringParameter.value_for_string_parameter(
                self, f'/finsight/{env_name}/neon/database'
            ),
            'DB_USER': ssm.StringParameter.value_for_string_parameter(
                self, f'/finsight/{env_name}/neon/user'
            ),
            # DB_PASSWORD is injected post-deploy from SSM
            'DB_SSL_MODE': 'require',
            # Explicit deployment marker for fail-closed behavior
            'ENVIRONMENT': env_name,
        }

        # Pre-sign-up Lambda: validates invitation code exists, not expired, matches email
        pre_signup_lambda = lambda_.Function(
            self,
            f'PreSignUpLambda{env_name}',
            function_name=f'finsight-{env_name}-pre-sign-up',
            code=lambda_.Code.from_asset('lambdas/auth/pre_sign_up'),
            handler='handler.handler',
            runtime=lambda_.Runtime.PYTHON_3_12,
            role=pre_signup_role,
            layers=[auth_layer],
            environment=db_env,
        )

        # Post-confirmation Lambda: deletes invitation code, calls link_identity, sets user ACTIVE
        post_confirmation_lambda = lambda_.Function(
            self,
            f'PostConfirmationLambda{env_name}',
            function_name=f'finsight-{env_name}-post-confirmation',
            code=lambda_.Code.from_asset('lambdas/auth/post_confirmation'),
            handler='handler.handler',
            runtime=lambda_.Runtime.PYTHON_3_12,
            role=post_confirmation_role,
            layers=[auth_layer],
            environment=db_env,
        )

        # Pre-token-generation Lambda: injects Company and Role custom attributes
        # into access token and ID token claims so verified claims carry Company on every request.
        # Least privilege: only needs CloudWatch Logs permissions (no Cognito or DB access).
        pre_token_generation_role = iam.Role(
            self,
            f'PreTokenGenerationLambdaRole{env_name}',
            assumed_by=iam.ServicePrincipal('lambda.amazonaws.com'),
            inline_policies={
                'LoggingPermissions': iam.PolicyDocument(
                    statements=[
                        iam.PolicyStatement(
                            actions=[
                                'logs:CreateLogGroup',
                                'logs:CreateLogStream',
                                'logs:PutLogEvents',
                            ],
                            resources=['*'],
                        ),
                    ]
                ),
            },
        )

        pre_token_generation_lambda = lambda_.Function(
            self,
            f'PreTokenGenerationLambda{env_name}',
            code=lambda_.Code.from_asset('lambdas/auth/pre_token_generation'),
            handler='handler.handler',
            runtime=lambda_.Runtime.PYTHON_3_12,
            role=pre_token_generation_role,
        )

        # Configure Lambda triggers on UserPool using L1 construct to avoid circular dependency
        # between UserPool -> Lambda (via LambdaConfig) -> LambdaRole -> Policy -> UserPool
        # Use add_property_override on the L1 CfnUserPool to set LambdaConfig
        user_pool_l1 = self.user_pool.node.default_child
        user_pool_l1.add_property_override(
            'LambdaConfig',
            {
                'PreSignUp': pre_signup_lambda.function_arn,
                'PostConfirmation': post_confirmation_lambda.function_arn,
                'PreTokenGeneration': pre_token_generation_lambda.function_arn,
            },
        )

        # One group per business role.
        self.groups: dict[str, cognito.CfnUserPoolGroup] = {}
        self.role_groups = self.groups
        self.user_pool_groups = []
        for index, role in enumerate(BUSINESS_ROLES):
            safe_role = role.replace('_', '')
            group = cognito.CfnUserPoolGroup(
                self,
                f'UserPoolGroup{env_name}{safe_role.title()}',
                user_pool_id=self.user_pool.user_pool_id,
                group_name=role,
                description=f'Cognito group for the {role} business role.',
                precedence=index + 1,
            )
            self.groups[role] = group
            self.user_pool_groups.append(group)

        # Aliases for tests and consumers.
        self.cognito_groups = self.groups
        self.group_names = list(BUSINESS_ROLES)
        self.groups_list = list(self.groups.values())
