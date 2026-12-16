from django.core.exceptions import ImproperlyConfigured


def validate_cache_backend(*, debug, backend):
    """Fail at startup when production would use a per-process cache."""
    if not debug and 'redis' not in (backend or '').lower():
        raise ImproperlyConfigured(
            'CACHE_BACKEND must be Redis when DJANGO_DEBUG is off. '
            'Set CACHE_BACKEND=django.core.cache.backends.redis.RedisCache and '
            'CACHE_LOCATION=redis://host:6379/1.'
        )
