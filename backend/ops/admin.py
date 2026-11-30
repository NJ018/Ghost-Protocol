from django.contrib import admin

from .models import ReviewTask


@admin.register(ReviewTask)
class ReviewTaskAdmin(admin.ModelAdmin):
    list_display = ["application", "reasons", "decision", "reviewer", "created_at", "decided_at"]
    list_filter = ["decision"]
    readonly_fields = ["created_at"]
