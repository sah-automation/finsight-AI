"""Identity directory adapters (issue #409)."""

from __future__ import annotations

from .cognito_identity_directory import CognitoIdentityDirectory
from .cognito_user_provisioning_adapter import CognitoUserProvisioningAdapter
from .development_identity_directory import DevelopmentIdentityDirectory
from .development_user_provisioning_recorder import DevelopmentUserProvisioningRecorder
from .development_verification_code_sender import DevelopmentVerificationCodeSender
from .ses_verification_code_sender import SesVerificationCodeSender

__all__ = [
    'CognitoIdentityDirectory',
    'CognitoUserProvisioningAdapter',
    'DevelopmentIdentityDirectory',
    'DevelopmentUserProvisioningRecorder',
    'DevelopmentVerificationCodeSender',
    'SesVerificationCodeSender',
]
