from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

from finsight.adapters.identity.cognito_user_provisioning_adapter import (
    CognitoUserProvisioningAdapter,
)


class FakeCognitoClient:
    def __init__(self) -> None:
        self.created: list[dict[str, Any]] = []
        self.confirmed: list[dict[str, Any]] = []
        self.group_adds: list[dict[str, Any]] = []
        self.exceptions = SimpleNamespace(
            UsernameExistsException=type('UsernameExistsException', (Exception,), {}),
            NotAuthorizedException=type('NotAuthorizedException', (Exception,), {}),
        )

    def admin_create_user(self, **kwargs: Any) -> dict[str, Any]:
        self.created.append(kwargs)
        return {}

    def admin_confirm_sign_up(self, **kwargs: Any) -> dict[str, Any]:
        self.confirmed.append(kwargs)
        return {}

    def admin_add_user_to_group(self, **kwargs: Any) -> dict[str, Any]:
        self.group_adds.append(kwargs)
        return {}


def test_create_user_sets_company_role_attribute_and_group() -> None:
    client = FakeCognitoClient()
    adapter = CognitoUserProvisioningAdapter(client=client, user_pool_id='pool-1')

    asyncio.run(
        adapter.create_user(
            email='admin@example.com',
            company_id='company-1',
            temporary_password='TempPass123!',  # pragma: allowlist secret
            role='company_admin',
        )
    )

    assert client.created
    attrs = {item['Name']: item['Value'] for item in client.created[0]['UserAttributes']}
    assert attrs['custom:company_id'] == 'company-1'
    assert attrs['custom:role'] == 'company_admin'
    assert client.group_adds == [
        {
            'UserPoolId': 'pool-1',
            'Username': 'admin@example.com',
            'GroupName': 'company_admin',
        }
    ]
