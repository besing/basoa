from django.conf import settings
from django.contrib.admin import AdminSite
from django.contrib.admin.apps import AdminConfig


def admin_site():
    if settings.DEBUG:
        return AdminSite(name="admin")

    from django_otp.admin import OTPAdminSite

    return OTPAdminSite(name="admin")


class BasoaAdminConfig(AdminConfig):
    default_site = "basoa.admin.admin_site"
