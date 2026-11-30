from django.urls import path

from . import views
from .chat import ChatView

urlpatterns = [
    path("plans", views.plans, name="plans"),
    path("applications/<uuid:pk>/chat", ChatView.as_view(), name="chat"),
]
