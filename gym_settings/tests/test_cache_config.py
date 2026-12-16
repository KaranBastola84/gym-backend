import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import override_settings
from rest_framework.test import APIClient

from core.cache_config import validate_cache_backend
from core.models import Tenant
from core.tests import factories as f
from gym_settings import services

LOCMEM_CACHE = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'gym-settings-test',
    }
}


def test_development_allows_locmem_cache():
    validate_cache_backend(
        debug=True, backend='django.core.cache.backends.locmem.LocMemCache'
    )


def test_production_requires_redis_cache():
    with pytest.raises(ImproperlyConfigured, match='CACHE_BACKEND must be Redis'):
        validate_cache_backend(
            debug=False, backend='django.core.cache.backends.locmem.LocMemCache'
        )


def test_production_accepts_redis_cache():
    validate_cache_backend(
        debug=False, backend='django.core.cache.backends.redis.RedisCache'
    )


@pytest.mark.django_db(transaction=True)
@override_settings(CACHES=LOCMEM_CACHE)
def test_update_is_visible_on_next_read():
    tenant = Tenant.objects.create(name='Gym A', slug='gym-a')
    admin = f.AdminFactory(tenant=tenant)
    client = APIClient()
    login = client.post(
        '/api/accounts/auth/login/',
        {'username': admin.username, 'password': f.PASSWORD},
        format='json',
    )
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {login.data["token"]}')
    before = services.get_settings(tenant=tenant)
    assert before.grace_days == 0

    response = client.patch('/api/settings/', {'grace_days': 5}, format='json')
    assert response.status_code == 200
    after = services.get_settings(tenant=tenant)
    assert after.grace_days == 5
    assert client.get('/api/settings/').data['grace_days'] == 5
