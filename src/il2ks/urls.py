from django.conf import settings
from django.contrib import admin
from django.urls import URLPattern, URLResolver, include, path

from il2ks.web import media
from il2ks.web.views import mapdata

urlpatterns: list[URLPattern | URLResolver] = [
    path("admin/", admin.site.urls),
    path(f"{settings.MEDIA_URL.strip('/')}/<path:path>", media.serve_media, name="media"),
    path("map-data/<str:slug>/<path:path>", mapdata.serve_map_data, name="map-data"),  # the installed map pack (TD-29)
    path("", include("il2ks.web.urls")),
]
