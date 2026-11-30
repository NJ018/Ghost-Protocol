from rest_framework import serializers

from config.serializers import StrictSerializer

from .otp import normalize_phone


class PhoneField(serializers.CharField):
    def __init__(self, **kwargs):
        super().__init__(max_length=20, **kwargs)

    def to_internal_value(self, data):
        phone = normalize_phone(super().to_internal_value(data))
        if phone is None:
            raise serializers.ValidationError("Enter a 10-digit Indian mobile number.")
        return phone


class OTPRequestSerializer(StrictSerializer):
    phone = PhoneField()


class OTPVerifySerializer(StrictSerializer):
    phone = PhoneField()
    code = serializers.RegexField(r"^\d{6}$", error_messages={"invalid": "The code is 6 digits."})


class LoginSerializer(StrictSerializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(max_length=128, trim_whitespace=False)
