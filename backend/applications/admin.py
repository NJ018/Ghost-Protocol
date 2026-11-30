from django.contrib import admin

from .models import AILog, Application, ChatMessage, Document, Plan, Preferences, PriceListEntry, Quote, Vehicle


class DocumentInline(admin.TabularInline):
    model = Document
    extra = 0
    fields = ["doc_type", "status", "file_path", "created_at"]
    readonly_fields = ["created_at"]


class VehicleInline(admin.StackedInline):
    model = Vehicle
    extra = 0


class PreferencesInline(admin.StackedInline):
    model = Preferences
    extra = 0


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ["id", "customer", "status", "flags", "created_at", "updated_at"]
    list_filter = ["status"]
    search_fields = ["id", "customer__phone", "customer__name"]
    readonly_fields = ["id", "created_at", "updated_at"]
    inlines = [VehicleInline, PreferencesInline, DocumentInline]


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ["id", "application", "doc_type", "status", "created_at"]
    list_filter = ["doc_type", "status"]
    readonly_fields = ["created_at"]


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ["application", "make", "model", "variant", "engine_cc", "ex_showroom_price", "confirmed_by_customer"]
    search_fields = ["chassis_no", "make", "model"]


@admin.register(Preferences)
class PreferencesAdmin(admin.ModelAdmin):
    list_display = ["application", "source", "updated_at"]


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "own_damage", "addons", "deductible", "tags", "position"]


@admin.register(Quote)
class QuoteAdmin(admin.ModelAdmin):
    list_display = ["id", "application", "plan_code", "idv", "total", "created_at"]
    list_filter = ["plan"]
    readonly_fields = ["created_at"]


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ["created_at", "application", "role", "text"]
    list_filter = ["role"]
    readonly_fields = ["created_at"]


@admin.register(AILog)
class AILogAdmin(admin.ModelAdmin):
    list_display = ["created_at", "pipeline", "model", "prompt_version", "latency_ms", "ok", "application"]
    list_filter = ["pipeline", "ok"]
    readonly_fields = ["created_at"]


@admin.register(PriceListEntry)
class PriceListEntryAdmin(admin.ModelAdmin):
    list_display = ["make", "model", "variant", "fuel", "engine_cc", "ex_showroom_price"]
    list_filter = ["make", "fuel"]
