from rest_framework import serializers


class DashboardSerializer(serializers.Serializer):
    active_members = serializers.IntegerField()
    today_check_ins = serializers.IntegerField()
    expiring_memberships = serializers.IntegerField()
    total_dues = serializers.DecimalField(max_digits=12, decimal_places=2)
    today_collection = serializers.DecimalField(max_digits=12, decimal_places=2)
    today_revenue = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True)


class MethodTotalSerializer(serializers.Serializer):
    method = serializers.CharField()
    total = serializers.DecimalField(max_digits=12, decimal_places=2)


class CategoryTotalSerializer(serializers.Serializer):
    category = serializers.CharField()
    total = serializers.DecimalField(max_digits=12, decimal_places=2)


class ReportSummarySerializer(serializers.Serializer):
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    revenue = serializers.DecimalField(max_digits=12, decimal_places=2)
    refunds = serializers.DecimalField(max_digits=12, decimal_places=2)
    net_revenue = serializers.DecimalField(max_digits=12, decimal_places=2)
    outstanding_dues = serializers.DecimalField(max_digits=12, decimal_places=2)
    new_members = serializers.IntegerField()
    renewals = serializers.IntegerField()
    attendance = serializers.IntegerField()
    expenses = serializers.DecimalField(max_digits=12, decimal_places=2)
    payments_by_method = MethodTotalSerializer(many=True)
    expenses_by_category = CategoryTotalSerializer(many=True)


class StaffActivityRowSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    username = serializers.CharField()
    name = serializers.CharField()
    collections = serializers.DecimalField(max_digits=12, decimal_places=2)
    payments_count = serializers.IntegerField()
    voids_count = serializers.IntegerField()
    refunds = serializers.DecimalField(max_digits=12, decimal_places=2)
    refunds_count = serializers.IntegerField()
    check_ins = serializers.IntegerField()
    check_in_overrides = serializers.IntegerField()


class StaffActivitySerializer(serializers.Serializer):
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    staff = StaffActivityRowSerializer(many=True)


class DailyClosingStaffSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    username = serializers.CharField()
    total = serializers.DecimalField(max_digits=12, decimal_places=2)
    by_method = MethodTotalSerializer(many=True)


class DailyClosingSerializer(serializers.Serializer):
    date = serializers.DateField()
    staff = DailyClosingStaffSerializer(many=True)
    by_method = MethodTotalSerializer(many=True)
    recorded_cash = serializers.DecimalField(max_digits=12, decimal_places=2)
    counted_cash = serializers.DecimalField(
        max_digits=12, decimal_places=2, allow_null=True, required=False
    )
    difference = serializers.DecimalField(
        max_digits=12, decimal_places=2, allow_null=True, required=False
    )
