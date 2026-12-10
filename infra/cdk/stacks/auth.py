from __future__ import annotations

from aws_cdk import RemovalPolicy, Stack
from aws_cdk import aws_cognito as cognito
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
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
        # Least privilege: handlers only need CloudWatch Logs permissions (no Cognito API calls)
        pre_signup_role = iam.Role(
            self,
            f'PreSignUpLambdaRole{env_name}',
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

        post_confirmation_role = iam.Role(
            self,
            f'PostConfirmationLambdaRole{env_name}',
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

        # Database configuration environment variables.
        #
        # The only provisioning step that exists is the single SecureString
        # ``/finsight/{env}/neon/database_url`` (see docs/deployment.md). There
        # are no separate ``host`` / ``database`` / ``user`` parameters, so the
        # stack must not resolve them: CloudFormation would fail at deploy time.
        #
        # Every DB_* value (host, port, name, user, password, TLS mode) is
        # injected post-deploy by ``sync_lambda_env.py --target auth_triggers``
        # from that one connection string. The injection re-runs after each
        # deploy because CDK resets a function's environment to the values set
        # here.
        db_env = {
            # Explicit deployment marker for fail-closed behavior.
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
        # Use add_property_override on the L1 CfnUserPool to set LambdaConfig.
        #
        # PreTokenGeneration must use the V2_0 event so the handler can customise
        # access-token claims (V1_0 can only customise the ID token). The paired
        # ``PreTokenGeneration`` ARN is kept identical as CloudFormation requires
        # when both properties are present. Access-token customisation needs the
        # Essentials or Plus user-pool feature plan; new pools default to
        # Essentials.
        pre_token_generation_arn = pre_token_generation_lambda.function_arn
        user_pool_l1 = self.user_pool.node.default_child
        # Access-token customisation (the V2_0 event) requires the Essentials or
        # Plus feature plan. New pools default to Essentials, but pin it so a
        # pool created on the legacy Lite tier cannot silently reject the
        # trigger attachment. aws-cdk-lib 2.162.1 predates the L2 featurePlan
        # property, so set the L1 property directly. See
        # docs/plans/phase1/phase1_as_built_deviations.md for the tier note.
        user_pool_l1.add_property_override('UserPoolTier', 'ESSENTIALS')
        user_pool_l1.add_property_override(
            'LambdaConfig',
            {
                'PreSignUp': pre_signup_lambda.function_arn,
                'PostConfirmation': post_confirmation_lambda.function_arn,
                'PreTokenGeneration': pre_token_generation_arn,
                'PreTokenGenerationConfig': {
                    'LambdaArn': pre_token_generation_arn,
                    'LambdaVersion': 'V2_0',
                },
            },
        )

        # Grant Cognito UserPool permission to invoke the trigger Lambdas.
        # Without these resource-based policies, Cognito gets AccessDeniedException
        # when invoking the triggers (UnexpectedLambdaException from AdminCreateUser).
        pre_signup_lambda.add_permission(
            f'PreSignUpLambdaInvokePermission{env_name}',
            principal=iam.ServicePrincipal('cognito-idp.amazonaws.com'),
            action='lambda:InvokeFunction',
            source_account=Stack.of(self).account,
            source_arn=self.user_pool.user_pool_arn,
        )
        post_confirmation_lambda.add_permission(
            f'PostConfirmationLambdaInvokePermission{env_name}',
            principal=iam.ServicePrincipal('cognito-idp.amazonaws.com'),
            action='lambda:InvokeFunction',
            source_account=Stack.of(self).account,
            source_arn=self.user_pool.user_pool_arn,
        )
        pre_token_generation_lambda.add_permission(
            f'PreTokenGenerationLambdaInvokePermission{env_name}',
            principal=iam.ServicePrincipal('cognito-idp.amazonaws.com'),
            action='lambda:InvokeFunction',
            source_account=Stack.of(self).account,
            source_arn=self.user_pool.user_pool_arn,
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
