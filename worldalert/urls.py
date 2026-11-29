from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path

from alerts import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/login/", auth_views.LoginView.as_view(), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("alerts/", views.alert_list, name="alert-list"),
    path("alerts/<int:pk>/toggle/", views.alert_toggle, name="alert-toggle"),
]
