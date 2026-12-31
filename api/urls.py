from django.urls import path
from api.views.clerk_webhook import ClerkWebhookView
from api.views.rag_views import AskView
from api.views.document_views import DocumentDetailView, DocumentListView
from api.views.history_views import HistoryDetailView, HistoryListView
from api.views.system_views import SystemStatusView, HealthCheckView

urlpatterns = [
    path("v1/ask", AskView.as_view()),
    path("v1/history", HistoryListView.as_view()),
    path("v1/history/<uuid:entry_id>", HistoryDetailView.as_view()),
    path("v1/documents", DocumentListView.as_view()),
    path("v1/documents/<uuid:document_id>", DocumentDetailView.as_view()),
    path("v1/webhooks/clerk", ClerkWebhookView.as_view()),
    path("v1/system/status", SystemStatusView.as_view()),
    path("v1/system/health-check", HealthCheckView.as_view()),
]


app_name = "api"
