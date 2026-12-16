from rest_framework import serializers


class DashboardSerializer(serializers.Serializer):
    active_members = serializers.IntegerField()
    today_check_ins = serializers.IntegerField()
    expiring_memberships = serializers.IntegerField()
    total_dues = serializers.DecimalField(max_digits=12, decimal_places=2)
    today_collection = serializers.DecimalField(max_digits=12, decimal_places=2)
    today_revenue = serializers.DecimalField(
        max_digits=12, decimal_places=2, allow_null=True
    )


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
