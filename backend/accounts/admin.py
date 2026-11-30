from django.contrib import admin

from .models import AuditEvent, Customer, PhoneOTP


@admin.register(PhoneOTP)
class PhoneOTPAdmin(admin.ModelAdmin):
    list_display = ["phone", "created_at", "expires_at", "attempts", "used"]
    list_filter = ["used"]
    search_fields = ["phone"]
    exclude = ["code_hash"]  # nothing to learn from it, so keep it off the screen
    readonly_fields = ["created_at"]


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ["phone", "name", "city", "zone", "created_at"]
    list_filter = ["zone"]
    search_fields = ["phone", "name", "email"]
    readonly_fields = ["created_at"]


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ["created_at", "action", "user", "application", "ip_address"]
    list_filter = ["action"]
    readonly_fields = ["created_at"]
