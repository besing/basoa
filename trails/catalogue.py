import re

# FEDME file identifiers keep the stage and variant distinct from the route number.
FEDME_ID = re.compile(r"^(GR|PR|SL)([A-Z]{2})(\d{4})_(\d[\dA-Z])E\d{3}_[A-Z0-9]+$")


def route_code(source_id):
    match = FEDME_ID.fullmatch(source_id)
    if not match:
        return ""
    category, territory, number, variant = match.groups()
    prefix = "GR" if category == "GR" else f"{category}-{territory.removeprefix('X')}"
    suffix = variant.lstrip("0")
    return f"{prefix} {int(number)}" + (f".{suffix}" if suffix else "")


def display_name(name):
    # FEDME repeats this bilingual municipality, once with a misspelling.
    # Keep the source record untouched and correct only the displayed title.
    return name.replace('Turzioz/Trucios Turtzioz/Trucios', 'Turtzioz/Trucios')
