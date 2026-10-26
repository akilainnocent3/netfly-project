from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.billing import admin_views as bv
from apps.extraction import admin_views as xv

from . import catalog_views as cv
from . import config_views as cfg
from . import media_views as mv
from . import people_views as pv

router = DefaultRouter(trailing_slash=False)
router.include_root_view = False
router.register("titles", cv.TitleViewSet, basename="admin-titles")
router.register("seasons", cv.SeasonViewSet, basename="admin-seasons")
router.register("episodes", cv.EpisodeViewSet, basename="admin-episodes")
router.register("related", cv.RelatedLinkViewSet, basename="admin-related")
router.register("genres", cv.GenreViewSet, basename="admin-genres")
router.register("collections", cv.CollectionViewSet, basename="admin-collections")
router.register("home-rows", cv.HomeRowViewSet, basename="admin-home-rows")
router.register("billboards", cv.BillboardViewSet, basename="admin-billboards")
router.register("images", cv.ImageViewSet, basename="admin-images")
router.register("uploads", mv.UploadViewSet, basename="admin-uploads")
router.register("videos", mv.VideoViewSet, basename="admin-videos")
router.register("users", pv.UserViewSet, basename="admin-users")
router.register("staff", pv.StaffViewSet, basename="admin-staff")
router.register("audit", pv.AuditLogViewSet, basename="admin-audit")
router.register("plans", bv.PlanViewSet, basename="admin-plans")
router.register("subscribers", bv.SubscriberViewSet, basename="admin-subscribers")
router.register("extraction/jobs", xv.JobViewSet, basename="admin-extraction-jobs")
router.register("extraction/links", xv.LinkViewSet, basename="admin-extraction-links")
router.register("extraction/embeds", xv.EmbedViewSet, basename="admin-extraction-embeds")

urlpatterns = [
    path("title-picker", cv.TitlePickerView.as_view(), name="admin-title-picker"),
    path("genres/<int:pk>/titles", cv.GenreTitlesView.as_view(), name="admin-genre-titles"),
    path("dashboard", pv.DashboardView.as_view(), name="admin-dashboard"),
    path("dashboard/live", pv.LiveViewersView.as_view(), name="admin-live-viewers"),
    path("billing/stats", bv.BillingStatsView.as_view(), name="admin-billing-stats"),
    path(
        "billing/failed-payments",
        bv.FailedPaymentsView.as_view(),
        name="admin-failed-payments",
    ),
    path(
        "testing/payments/<uuid:payment_id>/simulate",
        bv.SimulatePaymentView.as_view(),
        name="admin-simulate-payment",
    ),
    path("payments/test", cfg.PaymentsTestView.as_view(), name="admin-payments-test"),
    path("testing/run-renewals", bv.RunRenewalsView.as_view(), name="admin-run-renewals"),
    path("config", cfg.ConfigListView.as_view(), name="admin-config"),
    path("config/<str:key>", cfg.ConfigEntryView.as_view(), name="admin-config-entry"),
    path("config/<str:key>/history", cfg.ConfigHistoryView.as_view(), name="admin-config-history"),
    path("storage/test", cfg.StorageTestView.as_view(), name="admin-storage-test"),
    path("storage/apply-cors", cfg.StorageCorsView.as_view(), name="admin-storage-cors"),
    path("brand/intro", cfg.IntroUploadView.as_view(), name="admin-intro-upload"),
    path("cdn/test", cfg.CdnTestView.as_view(), name="admin-cdn-test"),
    path("email/test", cfg.EmailTestView.as_view(), name="admin-email-test"),
    path("sms/test", cfg.SmsTestView.as_view(), name="admin-sms-test"),
    path("sms/balance", cfg.SmsBalanceView.as_view(), name="admin-sms-balance"),
    path("testing/outbox", cfg.OutboxView.as_view(), name="admin-outbox"),
    path("legal", cfg.LegalPagesView.as_view(), name="admin-legal"),
    path("legal/<slug:slug>", cfg.LegalPageView.as_view(), name="admin-legal-page"),
    path("extraction/preview", xv.PreviewView.as_view(), name="admin-extraction-preview"),
    path(
        "extraction/capabilities",
        xv.CapabilitiesView.as_view(),
        name="admin-extraction-capabilities",
    ),
    *router.urls,
]
