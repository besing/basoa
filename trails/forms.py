from django import forms
from django.contrib.gis.geos import Point


ORIGINS = {
    "Bilbao": (-2.935, 43.263),
    "Barcelona": (2.173, 41.385),
    "Potes": (-4.624, 43.154),
    "Capileira": (-3.359, 36.962),
    "Santa Cruz de Tenerife": (-16.251, 28.463),
}


class NearbySearchForm(forms.Form):
    origin = forms.ChoiceField(
        choices=[(name, name) for name in ORIGINS] + [("custom", "Custom coordinates")],
    )
    radius = forms.IntegerField(label="Straight-line radius (km)", min_value=1, max_value=200)
    latitude = forms.DecimalField(required=False, min_value=-90, max_value=90)
    longitude = forms.DecimalField(required=False, min_value=-180, max_value=180)

    def clean(self):
        data = super().clean()
        if data.get("origin") == "custom":
            for field in ("latitude", "longitude"):
                if data.get(field) is None and field not in self.errors:
                    self.add_error(field, "Enter a coordinate for the custom origin.")
        return data

    def origin_point(self):
        data = self.cleaned_data
        if data["origin"] == "custom":
            return Point(float(data["longitude"]), float(data["latitude"]), srid=4326)
        return Point(*ORIGINS[data["origin"]], srid=4326)
