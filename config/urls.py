from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from catalog.views import error_400, error_403, error_404, error_500, signup

handler400 = "catalog.views.error_400"
handler403 = "catalog.views.error_403"
handler404 = "catalog.views.error_404"
handler500 = "catalog.views.error_500"

urlpatterns = [
    path("admin/", admin.site.urls),
    path(
        "accounts/login/",
        auth_views.LoginView.as_view(
            template_name="registration/login.html",
            extra_context={"is_auth_page": True},
        ),
        name="login",
    ),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/signup/", signup, name="signup"),
    path("", include("catalog.urls")),
]
