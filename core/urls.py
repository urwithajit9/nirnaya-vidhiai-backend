from django.urls import path, include


urlpatterns = [
    path("api/", include("api.urls")),
    path("api/v1/hs/", include("hs.urls")),
]
