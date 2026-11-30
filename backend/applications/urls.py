from django.urls import path

from . import views
from .chat import ChatView

app = "applications/<uuid:application_id>"

urlpatterns = [
    path("plans", views.plans, name="plans"),
    path("applications", views.create_application, name="application-create"),
    path(app, views.application_detail, name="application-detail"),
    path(f"{app}/documents", views.upload_document, name="application-documents"),
    path(f"{app}/documents/<int:document_id>/file", views.document_file, name="application-document-file"),
    path(f"{app}/vehicle", views.confirm_vehicle, name="application-vehicle"),
    path(f"{app}/preferences", views.save_preferences, name="application-preferences"),
    path(f"{app}/recommendations", views.recommendations, name="application-recommendations"),
    path(f"{app}/quotes", views.create_quote, name="application-quotes"),
    path(f"{app}/submit", views.submit, name="application-submit"),
    path(f"{app}/chat", ChatView.as_view(), name="application-chat"),
]
