import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from core.models import Tenant
from core.tests import factories as f
from gym_settings import services
from gym_settings.models import GymSettings

LOCMEM_CACHE = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'gym-settings-test',
    }
}


@pytest.mark.django_db
@override_settings(CACHES=LOCMEM_CACHE)
def test_settings_are_read_from_cache(django_assert_num_queries):
    tenant = Tenant.objects.create(name='Gym A', slug='gym-a')
    with django_assert_num_queries(4):  # select, savepoint, insert, release on first use
        first = services.get_settings(tenant=tenant)
    with django_assert_num_queries(0):
        second = services.get_settings(tenant=tenant)

    assert first.pk == second.pk
    assert GymSettings.objects.count() == 1


@pytest.mark.django_db(transaction=True)
@override_settings(CACHES=LOCMEM_CACHE)
def test_updating_settings_clears_the_cache(django_assert_num_queries):
    tenant = Tenant.objects.create(name='Gym A', slug='gym-a')
    admin = f.AdminFactory(tenant=tenant)
    client = APIClient()
    login = client.post(
        '/api/accounts/auth/login/',
        {'username': admin.username, 'password': f.PASSWORD},
        format='json',
    )
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {login.data["token"]}')
    services.get_settings(tenant=tenant)

    with django_assert_num_queries(0):  # served from cache
        cached = services.get_settings(tenant=tenant)
    assert cached.grace_days == 0

    response = client.patch('/api/settings/', {'grace_days': 5}, format='json')

    assert response.status_code == 200
    with django_assert_num_queries(1):  # one query to load the fresh row
        fresh = services.get_settings(tenant=tenant)
    assert fresh.grace_days == 5
