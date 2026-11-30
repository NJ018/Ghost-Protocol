"""Customer login with phone and OTP (docs/auth.md, "Customers: phone and OTP")."""

from django.contrib.auth.models import Group, User
from django.db import transaction

from .models import Customer, PhoneOTP

CUSTOMER_GROUP = "customer"


class OTPBackend:
    def authenticate(self, request, phone=None, code=None, **kwargs):
        if not phone or not code:
            return None  # a username/password login: not ours
        otp = PhoneOTP.objects.filter(phone=phone, used=False).order_by("-created_at").first()
        if otp is None or not otp.verify(code) or not otp.mark_used():
            return None
        user = customer_user(phone)
        return user if user.is_active else None

    def get_user(self, user_id):
        return User.objects.filter(pk=user_id).first()


@transaction.atomic
def customer_user(phone):
    """The user for this phone, created in the `customer` group on first login."""
    user, created = User.objects.get_or_create(username=f"cust_{phone}")
    if created:
        user.set_unusable_password()
        user.save()
        group, _ = Group.objects.get_or_create(name=CUSTOMER_GROUP)
        user.groups.add(group)
        Customer.objects.create(user=user, phone=phone)
    return user
