"""drf-spectacular preprocessing hooks."""


def exclude_api_root(endpoints):
    """Drop DRF router APIRootView entries — they'd otherwise show under a
    stray top-level tag with no real request/response shape."""
    return [
        (path, path_regex, method, callback)
        for path, path_regex, method, callback in endpoints
        if not path.endswith("/api/v1/")
    ]
