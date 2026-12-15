from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from core.tests import factories as f
from gym_settings.models import GymSettings

PASSWORD = f.PASSWORD


def login_client(username, password=PASSWORD):
    client = APIClient()
    response = client.post(
        '/api/accounts/auth/login/',
        {'username': username, 'password': password},
        format='json',
    )
    assert response.status_code == 200, response.data
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {response.data["token"]}')
    return client


@pytest.fixture
def gym(db):
    tenant = f.TenantFactory()
    GymSettings.objects.create(tenant=tenant, gym_name=tenant.name)
    admin = f.AdminFactory(tenant=tenant)
    staff = f.StaffFactory(tenant=tenant)
    plan = f.PlanFactory(tenant=tenant, created_by=admin)
    members = [
        f.MemberFactory(tenant=tenant, created_by=admin) for _ in range(3)
    ]
    memberships = [
        f.MembershipFactory(
            tenant=tenant, member=member, plan=plan, created_by=admin
        )
        for member in members
    ]
    invoices = [
        f.InvoiceFactory(
            tenant=tenant,
            member=member,
            membership=membership,
            created_by=admin,
        )
        for member, membership in zip(members, memberships, strict=True)
    ]
    for invoice in invoices:
        f.PaymentFactory(tenant=tenant, invoice=invoice, received_by=staff)
    for member in members:
        f.AttendanceFactory(tenant=tenant, member=member, recorded_by=staff)
        f.AuditLogFactory(tenant=tenant, actor=admin)
    for _ in range(2):
        f.ExpenseFactory(tenant=tenant, recorded_by=admin)
    return SimpleNamespace(
        tenant=tenant,
        admin=admin,
        staff=staff,
        plan=plan,
        member=members[0],
        admin_client=login_client(admin.username),
        staff_client=login_client(staff.username),
    )


@pytest.mark.django_db
def test_list_endpoints_use_a_fixed_number_of_queries(gym, django_assert_num_queries):
    endpoints = [
        (gym.staff_client, '/api/members/', 4),
        (gym.staff_client, '/api/plans/', 4),
        (gym.staff_client, '/api/memberships/', 5),
        (gym.staff_client, '/api/memberships/expiring/', 4),
        (gym.staff_client, '/api/invoices/', 4),
        (gym.staff_client, '/api/payments/', 4),
        (gym.staff_client, '/api/attendance/', 4),
        (gym.admin_client, '/api/expenses/', 4),
        (gym.admin_client, '/api/accounts/staff/', 4),
        (gym.admin_client, '/api/audit-logs/', 4),
    ]
    for client, url, expected in endpoints:
        with django_assert_num_queries(expected, exact=True):
            response = client.get(url)
        assert response.status_code == 200, (url, response.data)


@pytest.mark.django_db
def test_platform_lists_have_no_n_plus_one(gym, django_assert_num_queries):
    owner = f.OwnerFactory()
    gym_two = f.TenantFactory()
    f.AdminFactory(tenant=gym_two)
    f.AdminFactory(tenant=gym_two)
    owner_client = login_client(owner.username)

    with django_assert_num_queries(3):
        users = owner_client.get('/api/platform/users/')
    with django_assert_num_queries(4):
        admins = owner_client.get(f'/api/platform/gyms/{gym_two.id}/admins/')
    with django_assert_num_queries(3):
        gyms = owner_client.get('/api/platform/gyms/')

    assert users.data['count'] == 5
    assert admins.data['count'] == 2
    assert gyms.data['count'] == 2


@pytest.mark.django_db
def test_member_profile_query_count_is_fixed(gym, django_assert_num_queries):
    with django_assert_num_queries(12):
        response = gym.staff_client.get(
            f'/api/members/{gym.member.id}/profile/'
        )

    assert response.status_code == 200, response.data
    assert response.data['dues'] == '2000.00'


@pytest.mark.django_db
def test_dashboard_and_report_query_counts_are_fixed(gym, django_assert_num_queries):
    with django_assert_num_queries(10):
        dashboard = gym.admin_client.get('/api/dashboard/')
    with django_assert_num_queries(8):
        staff_dashboard = gym.staff_client.get('/api/dashboard/')
    with django_assert_num_queries(11):
        report = gym.admin_client.get('/api/reports/summary/')

    assert dashboard.status_code == 200, dashboard.data
    assert staff_dashboard.status_code == 200, staff_dashboard.data
    assert report.status_code == 200, report.data
    assert dashboard.data['active_members'] == 3
    assert dashboard.data['today_check_ins'] == 3
    assert dashboard.data['total_dues'] == '6000.00'
    assert report.data['revenue'] == '1500.00'
    assert report.data['expenses'] == '1400.00'
