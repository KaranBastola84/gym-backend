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


class DueRowSerializer(serializers.Serializer):
    member = serializers.IntegerField()
    member_code = serializers.CharField()
    member_name = serializers.CharField()
    phone = serializers.CharField()
    balance = serializers.DecimalField(max_digits=12, decimal_places=2)


class ActionMembershipRowSerializer(serializers.Serializer):
    membership = serializers.IntegerField()
    member = serializers.IntegerField()
    member_code = serializers.CharField()
    member_name = serializers.CharField()
    phone = serializers.CharField()
    plan_name = serializers.CharField()
    expiry_date = serializers.DateField()
    days_left = serializers.IntegerField(required=False)
    grace_days_left = serializers.IntegerField(required=False)


class ActionListSerializer(serializers.Serializer):
    date = serializers.DateField()
    dues = DueRowSerializer(many=True)
    expiring = ActionMembershipRowSerializer(many=True)
    in_grace = ActionMembershipRowSerializer(many=True)


class InactiveMemberRowSerializer(serializers.Serializer):
    member = serializers.IntegerField()
    member_code = serializers.CharField()
    member_name = serializers.CharField()
    phone = serializers.CharField()
    last_visit = serializers.DateField(allow_null=True)
    days_since = serializers.IntegerField(allow_null=True)


class InactiveMembersSerializer(serializers.Serializer):
    days = serializers.IntegerField()
    date = serializers.DateField()
    members = InactiveMemberRowSerializer(many=True)


class UnusualActivityAlertSerializer(serializers.Serializer):
    type = serializers.CharField()
    severity = serializers.CharField()
    identifier = serializers.CharField()
    count = serializers.IntegerField()
    message = serializers.CharField()


class UnusualActivitySerializer(serializers.Serializer):
    generated_at = serializers.DateTimeField()
    alerts = UnusualActivityAlertSerializer(many=True)


class ReminderLogSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    member = serializers.IntegerField()
    member_name = serializers.CharField()
    kind = serializers.CharField()
    channel = serializers.CharField()
    recipient = serializers.CharField()
    message = serializers.CharField()
    status = serializers.CharField()
    provider = serializers.CharField()
    created_at = serializers.DateTimeField()


class ReminderPreviewSerializer(serializers.Serializer):
    kind = serializers.CharField()
    member = serializers.IntegerField()
    member_code = serializers.CharField()
    member_name = serializers.CharField()
    phone = serializers.CharField()
    message = serializers.CharField()


class ReminderPreviewResponseSerializer(serializers.Serializer):
    provider = serializers.CharField()
    is_mock = serializers.BooleanField()
    targets = ReminderPreviewSerializer(many=True)


class ReminderSendSerializer(serializers.Serializer):
    channel = serializers.ChoiceField(choices=["sms", "email"], default="sms")
    kind = serializers.ChoiceField(choices=["expiry", "due"], required=False)


class DailySummarySerializer(serializers.Serializer):
    date = serializers.DateField()
    collections = serializers.DecimalField(max_digits=12, decimal_places=2)
    refunds = serializers.DecimalField(max_digits=12, decimal_places=2)
    expenses = serializers.DecimalField(max_digits=12, decimal_places=2)
    net = serializers.DecimalField(max_digits=12, decimal_places=2)
    check_ins = serializers.IntegerField()
    new_members = serializers.IntegerField()


class BSDateSerializer(serializers.Serializer):
    ad = serializers.DateField()
    bs = serializers.CharField(allow_null=True)
    bs_year = serializers.IntegerField(allow_null=True)
    bs_month = serializers.IntegerField(allow_null=True)
    bs_day = serializers.IntegerField(allow_null=True)
