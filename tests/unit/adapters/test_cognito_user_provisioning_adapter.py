from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from finsight.adapters.identity.cognito_user_provisioning_adapter import (
    CognitoUserProvisioningAdapter,
)
from finsight.core.errors import (
    CognitoError,
    InvitationNotResendableError,
    InvitationRecipientNotFoundError,
)


class FakeCognitoClient:
    def __init__(
        self,
        *,
        create_response: dict[str, Any] | None = None,
        create_exception: Exception | None = None,
        confirm_exception: Exception | None = None,
        get_user_response: dict[str, Any] | None = None,
        get_user_exception: Exception | None = None,
        resend_exception: Exception | None = None,
        delete_exception: Exception | None = None,
    ) -> None:
        self.created: list[dict[str, Any]] = []
        self.resent: list[dict[str, Any]] = []
        self.confirmed: list[dict[str, Any]] = []
        self.group_adds: list[dict[str, Any]] = []
        self.get_user_calls: list[dict[str, Any]] = []
        self.deleted: list[dict[str, Any]] = []
        self._create_response = create_response or {}
        self._create_exception = create_exception
        self._confirm_exception = confirm_exception
        self._get_user_response = get_user_response or {}
        self._get_user_exception = get_user_exception
        self._resend_exception = resend_exception
        self._delete_exception = delete_exception
        self.exceptions = SimpleNamespace(
            UsernameExistsException=type('UsernameExistsException', (Exception,), {}),
            NotAuthorizedException=type('NotAuthorizedException', (Exception,), {}),
            UserNotFoundException=type('UserNotFoundException', (Exception,), {}),
            UnsupportedUserStateException=type('UnsupportedUserStateException', (Exception,), {}),
        )

    def admin_create_user(self, **kwargs: Any) -> dict[str, Any]:
        if kwargs.get('MessageAction') == 'RESEND':
            self.resent.append(kwargs)
            if self._resend_exception is not None:
                raise self._resend_exception
            return self._create_response
        self.created.append(kwargs)
        if self._create_exception is not None:
            raise self._create_exception
        return self._create_response

    def admin_confirm_sign_up(self, **kwargs: Any) -> dict[str, Any]:
        self.confirmed.append(kwargs)
        if self._confirm_exception is not None:
            raise self._confirm_exception
        return {}

    def admin_add_user_to_group(self, **kwargs: Any) -> dict[str, Any]:
        self.group_adds.append(kwargs)
        return {}

    def admin_get_user(self, **kwargs: Any) -> dict[str, Any]:
        self.get_user_calls.append(kwargs)
        if self._get_user_exception is not None:
            raise self._get_user_exception
        return self._get_user_response

    def admin_delete_user(self, **kwargs: Any) -> dict[str, Any]:
        self.deleted.append(kwargs)
        if self._delete_exception is not None:
            raise self._delete_exception
        return {}


def _created_user_response(username: str, sub: str) -> dict[str, Any]:
    return {
        'User': {
            'Username': username,
            'Attributes': [
                {'Name': 'sub', 'Value': sub},
                {'Name': 'email', 'Value': username},
            ],
        }
    }


def test_create_user_sets_company_role_attribute_and_group() -> None:
    client = FakeCognitoClient(create_response=_created_user_response('admin@example.com', 'sub-1'))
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


def test_create_user_returns_subject_from_attributes_not_email_username() -> None:
    client = FakeCognitoClient(create_response=_created_user_response('admin@example.com', 'sub-1'))
    adapter = CognitoUserProvisioningAdapter(client=client, user_pool_id='pool-1')

    identity = asyncio.run(
        adapter.create_user(
            email='admin@example.com',
            company_id='company-1',
            temporary_password='TempPass123!',  # pragma: allowlist secret
            role='company_admin',
        )
    )

    assert identity == 'sub-1'


def test_forced_password_change_still_returns_the_subject_from_create() -> None:
    client = FakeCognitoClient(create_response=_created_user_response('admin@example.com', 'sub-1'))
    force_change = client.exceptions.NotAuthorizedException(
        'User is in FORCE_CHANGE_PASSWORD state'
    )
    client._confirm_exception = force_change
    adapter = CognitoUserProvisioningAdapter(client=client, user_pool_id='pool-1')

    identity = asyncio.run(
        adapter.create_user(
            email='admin@example.com',
            company_id='company-1',
            temporary_password='TempPass123!',  # pragma: allowlist secret
            role='company_admin',
        )
    )

    assert identity == 'sub-1'
    assert client.group_adds == [
        {
            'UserPoolId': 'pool-1',
            'Username': 'admin@example.com',
            'GroupName': 'company_admin',
        }
    ]


def test_existing_user_returns_no_identity_and_still_aligns_group() -> None:
    client = FakeCognitoClient()
    client._create_exception = client.exceptions.UsernameExistsException('exists')
    adapter = CognitoUserProvisioningAdapter(client=client, user_pool_id='pool-1')

    identity = asyncio.run(
        adapter.create_user(
            email='admin@example.com',
            company_id='company-1',
            temporary_password='TempPass123!',  # pragma: allowlist secret
            role='company_admin',
        )
    )

    assert identity is None
    assert client.confirmed == [
        {'UserPoolId': 'pool-1', 'Username': 'admin@example.com'},
    ]
    assert client.group_adds == [
        {
            'UserPoolId': 'pool-1',
            'Username': 'admin@example.com',
            'GroupName': 'company_admin',
        }
    ]


def test_create_user_wraps_unexpected_cognito_failures() -> None:
    client = FakeCognitoClient(create_exception=RuntimeError('boom'))
    adapter = CognitoUserProvisioningAdapter(client=client, user_pool_id='pool-1')

    with pytest.raises(CognitoError):
        asyncio.run(
            adapter.create_user(
                email='admin@example.com',
                company_id='company-1',
                temporary_password='TempPass123!',  # pragma: allowlist secret
            )
        )


def test_lookup_subject_reads_sub_attribute_of_existing_user() -> None:
    client = FakeCognitoClient(
        get_user_response={'UserAttributes': [{'Name': 'sub', 'Value': 'sub-9'}]}
    )
    adapter = CognitoUserProvisioningAdapter(client=client, user_pool_id='pool-1')

    assert asyncio.run(adapter.lookup_subject('admin@example.com')) == 'sub-9'
    assert client.get_user_calls == [
        {'UserPoolId': 'pool-1', 'Username': 'admin@example.com'},
    ]


def test_lookup_subject_returns_none_when_the_user_has_no_sub_attribute() -> None:
    client = FakeCognitoClient(get_user_response={'UserAttributes': []})
    adapter = CognitoUserProvisioningAdapter(client=client, user_pool_id='pool-1')

    assert asyncio.run(adapter.lookup_subject('admin@example.com')) is None


def test_lookup_subject_wraps_lookup_failures() -> None:
    client = FakeCognitoClient(get_user_exception=RuntimeError('unreachable'))
    adapter = CognitoUserProvisioningAdapter(client=client, user_pool_id='pool-1')

    with pytest.raises(CognitoError):
        asyncio.run(adapter.lookup_subject('admin@example.com'))


def test_delete_user_removes_the_provider_account() -> None:
    client = FakeCognitoClient()
    adapter = CognitoUserProvisioningAdapter(client=client, user_pool_id='pool-1')

    removed = asyncio.run(adapter.delete_user('gone@example.com', 'company-1'))

    assert removed is True
    assert client.deleted == [
        {'UserPoolId': 'pool-1', 'Username': 'gone@example.com'},
    ]


def test_delete_user_is_idempotent_when_the_account_is_already_gone() -> None:
    client = FakeCognitoClient()
    client._delete_exception = client.exceptions.UserNotFoundException('provider detail')
    adapter = CognitoUserProvisioningAdapter(client=client, user_pool_id='pool-1')

    removed = asyncio.run(adapter.delete_user('gone@example.com', 'company-1'))

    assert removed is False


def test_delete_user_wraps_failures_without_provider_text() -> None:
    client = FakeCognitoClient()
    client._delete_exception = RuntimeError('provider detail')
    adapter = CognitoUserProvisioningAdapter(client=client, user_pool_id='pool-1')

    with pytest.raises(CognitoError) as exc_info:
        asyncio.run(adapter.delete_user('gone@example.com', 'company-1'))

    assert 'provider detail' not in str(exc_info.value)


def test_resend_invitation_asks_the_provider_to_reissue_the_message() -> None:
    client = FakeCognitoClient(create_response=_created_user_response('admin@example.com', 'sub-1'))
    adapter = CognitoUserProvisioningAdapter(client=client, user_pool_id='pool-1')

    subject = asyncio.run(adapter.resend_invitation('admin@example.com'))

    assert subject == 'sub-1'
    assert client.resent == [
        {
            'UserPoolId': 'pool-1',
            'Username': 'admin@example.com',
            'MessageAction': 'RESEND',
        }
    ]
    assert client.created == []


def test_resend_invitation_maps_unknown_account_without_provider_text() -> None:
    client = FakeCognitoClient()
    client._resend_exception = client.exceptions.UserNotFoundException('provider detail')
    adapter = CognitoUserProvisioningAdapter(client=client, user_pool_id='pool-1')

    with pytest.raises(InvitationRecipientNotFoundError) as exc_info:
        asyncio.run(adapter.resend_invitation('missing@example.com'))

    assert 'provider detail' not in str(exc_info.value)


def test_resend_invitation_maps_already_confirmed_account_without_provider_text() -> None:
    client = FakeCognitoClient()
    client._resend_exception = client.exceptions.UnsupportedUserStateException(
        'User is already confirmed.'
    )
    adapter = CognitoUserProvisioningAdapter(client=client, user_pool_id='pool-1')

    with pytest.raises(InvitationNotResendableError) as exc_info:
        asyncio.run(adapter.resend_invitation('active@example.com'))

    assert 'already confirmed' not in str(exc_info.value)


def test_resend_invitation_wraps_unexpected_provider_failures_without_provider_text() -> None:
    client = FakeCognitoClient()
    client._resend_exception = RuntimeError('provider detail')
    adapter = CognitoUserProvisioningAdapter(client=client, user_pool_id='pool-1')

    with pytest.raises(CognitoError) as exc_info:
        asyncio.run(adapter.resend_invitation('admin@example.com'))

    assert 'provider detail' not in str(exc_info.value)
