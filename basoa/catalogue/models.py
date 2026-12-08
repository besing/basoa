from django.db import models


class CatalogueRelease(models.Model):
    version = models.CharField(max_length=64, unique=True)
    applied_at = models.DateTimeField(auto_now_add=True)
