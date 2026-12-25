from rest_framework import serializers

from .models import Enquiry, EnquiryFollowUp


class EnquirySerializer(serializers.ModelSerializer):
    follow_up_count = serializers.SerializerMethodField()
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)
    followups = serializers.SerializerMethodField()

    def get_follow_up_count(self, obj):
        return len(list(obj.followups.all()))

    def get_followups(self, obj):
        rows = sorted(obj.followups.all(), key=lambda row: (-row.created_at.timestamp(), -row.id))
        return EnquiryFollowUpSerializer(rows, many=True).data

    class Meta:
        model = Enquiry
        fields = [
            "id",
            "name",
            "phone",
            "email",
            "source",
            "interest",
            "notes",
            "status",
            "follow_up_date",
            "follow_up_count",
            "followups",
            "created_by",
            "created_by_username",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "follow_up_count",
            "followups",
            "created_by",
            "created_by_username",
            "created_at",
            "updated_at",
        ]


class EnquiryWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Enquiry
        fields = [
            "name",
            "phone",
            "email",
            "source",
            "interest",
            "notes",
            "status",
            "follow_up_date",
        ]

    def validate_name(self, value):
        name = value.strip()
        if len(name) < 2:
            raise serializers.ValidationError("Enter the name.")
        return name

    def validate_phone(self, value):
        phone = value.strip()
        if len(phone.replace(" ", "")) < 7:
            raise serializers.ValidationError("Enter a valid phone number.")
        return phone


class EnquiryFollowUpSerializer(serializers.ModelSerializer):
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)

    class Meta:
        model = EnquiryFollowUp
        fields = [
            "id",
            "enquiry",
            "note",
            "next_follow_up_date",
            "created_by",
            "created_by_username",
            "created_at",
        ]
        read_only_fields = fields


class EnquiryFollowUpCreateSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=1000)
    next_follow_up_date = serializers.DateField(required=False, allow_null=True)
    status = serializers.ChoiceField(choices=Enquiry.Status.choices, required=False)

    def validate_note(self, value):
        note = value.strip()
        if len(note) < 2:
            raise serializers.ValidationError("Enter a follow-up note.")
        return note
