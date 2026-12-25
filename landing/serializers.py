
from rest_framework import serializers

from members.serializers import validate_photo_file

from .models import LandingPage, LandingPhoto, LandingReview, LandingSection


class LandingPageSerializer(serializers.ModelSerializer):
    class Meta:
        model = LandingPage
        fields = [
            "headline",
            "subheadline",
            "about",
            "opening_hours",
            "location",
            "address",
            "contact_phone",
            "contact_email",
            "show_stats",
            "is_published",
            "updated_at",
        ]
        read_only_fields = ["updated_at"]


class LandingSectionSerializer(serializers.ModelSerializer):
    class Meta:
        model = LandingSection
        fields = ["id", "title", "body", "sort_order", "is_visible", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_title(self, value):
        title = value.strip()
        if len(title) < 2:
            raise serializers.ValidationError("Enter a section title.")
        return title


class LandingPhotoSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    def get_image_url(self, obj):
        tenant = obj.tenant
        return f"/api/public/landing/{tenant.slug}/photos/{obj.id}/"

    class Meta:
        model = LandingPhoto
        fields = [
            "id",
            "image",
            "image_url",
            "caption",
            "sort_order",
            "is_visible",
            "created_at",
        ]
        read_only_fields = ["id", "image_url", "created_at"]

    def validate_image(self, value):
        return validate_photo_file(value)


class LandingPhotoWriteSerializer(serializers.Serializer):
    image = serializers.FileField(required=False)
    caption = serializers.CharField(max_length=255, required=False, allow_blank=True)
    sort_order = serializers.IntegerField(min_value=0, required=False)
    is_visible = serializers.BooleanField(required=False, default=True)

    def validate_image(self, value):
        return validate_photo_file(value)


class LandingReviewSerializer(serializers.ModelSerializer):
    class Meta:
        model = LandingReview
        fields = [
            "id",
            "reviewer_name",
            "reviewer_role",
            "rating",
            "review_text",
            "consent_given",
            "is_published",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_reviewer_name(self, value):
        name = value.strip()
        if len(name) < 2:
            raise serializers.ValidationError("Enter the reviewer's name.")
        return name

    def validate_review_text(self, value):
        text = value.strip()
        if len(text) < 2:
            raise serializers.ValidationError("Enter the review text.")
        return text

    def validate(self, attrs):
        instance = self.instance
        consent = attrs.get("consent_given", getattr(instance, "consent_given", False))
        published = attrs.get("is_published", getattr(instance, "is_published", False))
        if published and not consent:
            raise serializers.ValidationError(
                {"is_published": "Record the reviewer's permission before publishing."}
            )
        return attrs


class LandingPlanSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    duration_days = serializers.IntegerField()
    price = serializers.DecimalField(max_digits=10, decimal_places=2)
    admission_fee = serializers.DecimalField(max_digits=10, decimal_places=2)
    included_services = serializers.CharField()
    offer_name = serializers.CharField()
    offer_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, allow_null=True, required=False
    )


class LandingTrainerSerializer(serializers.Serializer):
    full_name = serializers.CharField()
    specialty = serializers.CharField()
    working_hours = serializers.CharField()
    bio = serializers.CharField()


class LandingPublicSectionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    body = serializers.CharField()
    sort_order = serializers.IntegerField()


class LandingPublicPhotoSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    caption = serializers.CharField()
    sort_order = serializers.IntegerField()
    image_url = serializers.CharField()


class LandingPublicReviewSerializer(serializers.Serializer):
    reviewer_name = serializers.CharField()
    reviewer_role = serializers.CharField()
    rating = serializers.IntegerField()
    review_text = serializers.CharField()
    created_at = serializers.DateTimeField()


class LandingStatsSerializer(serializers.Serializer):
    active_members = serializers.IntegerField()
    active_trainers = serializers.IntegerField()
    active_plans = serializers.IntegerField()
    equipment_count = serializers.IntegerField()
    groups_count = serializers.IntegerField()


class LandingGymSerializer(serializers.Serializer):
    name = serializers.CharField()
    headline = serializers.CharField()
    subheadline = serializers.CharField()
    about = serializers.CharField()
    opening_hours = serializers.CharField()
    location = serializers.CharField()
    address = serializers.CharField()
    contact_phone = serializers.CharField()
    contact_email = serializers.CharField()


class PublicLandingSerializer(serializers.Serializer):
    gym = LandingGymSerializer()
    plans = LandingPlanSerializer(many=True)
    trainers = LandingTrainerSerializer(many=True)
    sections = LandingPublicSectionSerializer(many=True)
    photos = LandingPublicPhotoSerializer(many=True)
    reviews = LandingPublicReviewSerializer(many=True)
    stats = LandingStatsSerializer(allow_null=True)


class PublicEnquirySerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    phone = serializers.CharField(max_length=20)
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    message = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")
    website = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")

    def validate_name(self, value):
        if len(value.strip()) < 2:
            raise serializers.ValidationError("Enter your name.")
        return value.strip()

    def validate_phone(self, value):
        phone = value.strip()
        if len(phone) < 7:
            raise serializers.ValidationError("Enter a valid phone number.")
        return phone
