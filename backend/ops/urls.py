from django.urls import path

from . import views

urlpatterns = [
    path("queue", views.queue, name="ops-queue"),
    path("applications/<uuid:application_id>", views.application_detail, name="ops-application"),
    path(
        "applications/<uuid:application_id>/documents/<int:doc_id>/file",
        views.document_file,
        name="ops-document-file",
    ),
    path("applications/<uuid:application_id>/decision", views.decision, name="ops-decision"),
]
