from attendance.models import Group
from equipment.models import Equipment
from memberships.models import Membership
from plans.models import Plan
from trainers.models import Trainer

from .models import LandingPage, LandingPhoto, LandingReview, LandingSection


def get_page(*, tenant):
    return LandingPage.objects.filter(tenant=tenant).first()


def list_sections(*, tenant):
    return LandingSection.all_objects.filter(tenant=tenant).order_by("sort_order", "id")


def list_photos(*, tenant):
    return LandingPhoto.all_objects.filter(tenant=tenant).order_by("sort_order", "id")


def list_reviews(*, tenant):
    return LandingReview.all_objects.filter(tenant=tenant).order_by("-created_at", "-id")


def build_public_content(*, tenant, page):
    """Published content only, with real summary statistics and no personal data (FR-81, FR-82)."""
    from django.utils import timezone as tz

    from plans import selectors as plan_selectors

    today = tz.localdate()
    plans = []
    for plan in Plan.all_objects.filter(tenant=tenant, is_active=True).order_by("name", "id"):
        offer = plan_selectors.get_active_offer(tenant=tenant, plan=plan, today=today)
        plans.append(
            {
                "id": plan.id,
                "name": plan.name,
                "duration_days": plan.duration_days,
                "price": plan.price,
                "admission_fee": plan.admission_fee,
                "included_services": plan.included_services,
                "offer_name": offer.occasion_name if offer else "",
                "offer_price": plan_selectors.offer_public_price(plan=plan, offer=offer)[
                    "offer_price"
                ]
                if offer
                else None,
            }
        )
    stats = None
    if page.show_stats:
        stats = {
            "active_members": Membership.all_objects.filter(
                tenant=tenant,
                status=Membership.Status.ACTIVE,
                expiry_date__gte=today,
            )
            .values("member_id")
            .distinct()
            .count(),
            "active_trainers": Trainer.all_objects.filter(tenant=tenant, is_active=True).count(),
            "active_plans": len(plans),
            "equipment_count": Equipment.all_objects.filter(
                tenant=tenant, is_active=True
            ).count(),
            "groups_count": Group.all_objects.filter(tenant=tenant, is_active=True).count(),
        }
    return {
        "gym": {
            "name": page.tenant.name,
            "headline": page.headline,
            "subheadline": page.subheadline,
            "about": page.about,
            "opening_hours": page.opening_hours,
            "location": page.location,
            "address": page.address,
            "contact_phone": page.contact_phone,
            "contact_email": page.contact_email,
        },
        "plans": plans,
        "trainers": list(
            Trainer.all_objects.filter(tenant=tenant, is_active=True)
            .order_by("full_name", "id")
            .values("full_name", "specialty", "working_hours", "bio")
        ),
        "sections": list(
            LandingSection.all_objects.filter(tenant=tenant, is_visible=True)
            .order_by("sort_order", "id")
            .values("id", "title", "body", "sort_order")
        ),
        "photos": [
            {
                "id": photo.id,
                "caption": photo.caption,
                "sort_order": photo.sort_order,
                "image_url": f"/api/public/landing/{tenant.slug}/photos/{photo.id}/",
            }
            for photo in LandingPhoto.all_objects.filter(tenant=tenant, is_visible=True).order_by(
                "sort_order", "id"
            )
        ],
        "reviews": list(
            LandingReview.all_objects.filter(
                tenant=tenant, is_published=True, consent_given=True
            )
            .order_by("-created_at", "-id")
            .values("reviewer_name", "reviewer_role", "rating", "review_text", "created_at")
        ),
        "stats": stats,
    }
