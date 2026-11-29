from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin
from django.contrib.gis.forms import OSMWidget

from .models import AccessNotice, Outing, Trail


admin.site.site_header = "Basoa administration"
admin.site.site_title = "Basoa admin"
admin.site.index_title = "Basoa administration"


class IGNMapWidget(OSMWidget):
    template_name = "trails/admin/ign_map.html"


class TrailMapAdmin(GISModelAdmin):
    gis_widget = IGNMapWidget


admin.site.register(Trail, TrailMapAdmin)
admin.site.register(Outing, TrailMapAdmin)
admin.site.register(AccessNotice)
