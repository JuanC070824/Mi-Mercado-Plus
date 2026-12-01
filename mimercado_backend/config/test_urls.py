from django.contrib import admin
from django.urls import include, path


# Las pruebas del panel usan una URLConf aislada; producción conserva /admin oculto.
urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include('mvp_back.urls')),
]
