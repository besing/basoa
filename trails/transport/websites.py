"""Optional passenger-facing resources supplied by transport feeds."""
from urllib.parse import urlsplit


def safe_url(value):
    if not isinstance(value, str):
        return ''
    value = value.strip()
    try:
        parsed = urlsplit(value)
        if (parsed.scheme.lower() in ('https', 'http') and parsed.hostname
                and not parsed.username and not parsed.password
                and not any(ord(c) < 32 for c in value)):
            return value
    except ValueError:
        pass
    return ''


def stop_websites(stop, services):
    """Prefer a stop page, then a route page, then its operator's website."""
    stop_url = safe_url(stop.get('website_url'))
    links = {}
    for service in services:
        url = stop_url or safe_url(service.get('website_url')) or safe_url(service.get('operator_url'))
        if url:
            links.setdefault(url, dict(url=url, operator=service['operator'],
                                       operator_url=safe_url(service.get('operator_url'))))
    if stop_url and not links:
        links[stop_url] = dict(url=stop_url, operator='', operator_url='')
    return list(links.values())


def overview_websites(stops):
    """Keep cards compact: use an operator page when several stop/line pages exist."""
    operators = {}
    for stop in stops:
        for link in stop.get('websites', []):
            operators.setdefault(link['operator'], []).append(link)
    result = {}
    for operator, links in operators.items():
        urls = {link['url'] for link in links}
        url = next(iter(urls)) if len(urls) == 1 else next((link['operator_url'] for link in links if link['operator_url']), '')
        if not url:
            # No general operator page supplied: retain specific resources.
            for link in links:
                result.setdefault(link['url'], dict(url=link['url'], operator=operator))
        else:
            result.setdefault(url, dict(url=url, operator=operator))
    return list(result.values())
