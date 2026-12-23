from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.dispatch import receiver

from .models import AuditAction
from .services import record


@receiver(user_logged_in)
def log_login(sender, request, user, **kwargs):
    record(AuditAction.USER_LOGIN, actor=user, target=user, request=request)


@receiver(user_login_failed)
def log_failed_login(sender, credentials, request=None, **kwargs):
    # The typed username is NOT stored: people sometimes paste a password into that box.
    # We only note whether it matched a real account.
    User = get_user_model()
    typed = (credentials or {}).get("username") or ""
    user = User.objects.filter(username=typed).first() if typed else None
    record(
        AuditAction.USER_LOGIN_FAILED,
        actor=user,
        target=user,
        metadata={"known_account": user is not None},
        request=request,
    )
