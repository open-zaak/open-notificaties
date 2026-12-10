from __future__ import annotations

import uuid as _uuid
from collections.abc import Mapping
from datetime import datetime
from typing import TYPE_CHECKING

from django.contrib.postgres.fields import ArrayField
from django.core.serializers.json import DjangoJSONEncoder
from django.core.validators import RegexValidator, URLValidator
from django.db import models
from django.db.models import Max
from django.utils.translation import gettext_lazy as _

from django_stubs_ext.db.models.manager import RelatedManager
from djangorestframework_camel_case.util import camelize
from rest_framework.fields import DateTimeField
from simple_certmanager.models import Certificate
from zgw_consumers.constants import AuthTypes

from nrc.utils.help_text import mark_experimental


class Kanaal(models.Model):
    uuid = models.UUIDField(
        unique=True,
        default=_uuid.uuid4,
        help_text=_("Unique resource identifier (UUID4)"),
    )
    naam = models.CharField(
        _("Name"),
        max_length=50,
        unique=True,
        help_text=_(
            'Name of the KANAAL (also called "Exchange") that represents the source.'
        ),
    )
    documentatie_link = models.URLField(
        _("Documentation link"), blank=True, help_text=_("URL to documentation.")
    )
    filters = ArrayField(
        models.CharField(max_length=100),
        verbose_name=_("filters"),
        blank=True,
        default=list,
        help_text=_(
            "List of possible filter attributes for a KANAAL. These filter attributes "
            "can be used when creating an ABONNEMENT"
        ),
    )

    class Meta:
        verbose_name = _("kanaal")
        verbose_name_plural = _("kanalen")

    def __str__(self) -> str:
        return f"{self.naam}"

    def match_filter_names(self, obj_filters: list[str]) -> bool:
        set_kanaal_filters = set(self.filters)
        set_obj_filters = set(obj_filters)
        return (
            set_kanaal_filters <= set_obj_filters
            or set_kanaal_filters >= set_obj_filters
        )


class Abonnement(models.Model):
    uuid = models.UUIDField(
        unique=True,
        default=_uuid.uuid4,
        help_text=_("Unique resource identifier (UUID4)"),
    )
    callback_url = models.CharField(
        _("Callback URL"),
        validators=[URLValidator()],
        help_text=_(
            "The URL to which notifications should be sent. This URL should point to an "
            "API that is suitable to receive notifications."
        ),
    )
    auth = models.CharField(
        _("Authorisation header"),
        blank=True,
        help_text=_(
            "Content of the Authorization header when sending notifications to "
            'the "Callback URL", for example: Bearer a4daa31...'
        ),
    )
    client_id = models.CharField(
        _("Client ID"),
        max_length=100,
        blank=True,
        help_text=_("The client ID used to construct the JSON Web Token"),
    )
    # TODO (next major release):
    # from nrc.api.tasks impoort service_from_abonnement
    #
    # Refactor Abonnement to reference a Service directly instead of instantiating
    # a temporary Service from Abonnement data.

    auth_type = models.CharField(
        _("authorization type"),
        max_length=30,
        blank=True,
        choices=AuthTypes.choices,
        default=AuthTypes.api_key,
        help_text=mark_experimental(
            _(
                "Required fields per auth type: * `api_key`: `auth`, * `zgw`: `client_id`, `secret`, "
                "* `oauth2_client_credentials`: `client_id`, `secret`, `oauth2_token_url`"
            )
        ),
    )
    secret = models.CharField(
        _("Client Secret"),
        max_length=255,
        blank=True,
        help_text=mark_experimental(_("OAuth2 client secret, if applicable")),
    )
    oauth2_token_url = models.URLField(
        _("OAuth2 Token URL"),
        max_length=1000,
        blank=True,
        help_text=mark_experimental(
            _("OAuth2 token endpoint for client credentials flow. ")
        ),
    )
    oauth2_scope = models.CharField(
        _("OAuth2 Scope"),
        max_length=255,
        blank=True,
        help_text=mark_experimental(_("Optional scope for OAuth2 token requests")),
    )
    client_certificate = models.ForeignKey(
        Certificate,
        blank=True,
        null=True,
        help_text=_("The SSL/TLS certificate of the client"),
        on_delete=models.PROTECT,
        related_name="abonnement_service_client",
    )
    server_certificate = models.ForeignKey(
        Certificate,
        blank=True,
        null=True,
        help_text=_("The SSL/TLS certificate of the server"),
        on_delete=models.PROTECT,
        related_name="abonnement_service_server",
    )
    send_cloudevents = models.BooleanField(
        _("Send cloudevents"),
        help_text=mark_experimental(
            "Whether to send notifications as cloudevents to the subscribed callback (default: `false`)."
        ),
        default=False,
    )

    class Meta:
        verbose_name = _("abonnement")
        verbose_name_plural = _("abonnementen")

    def __str__(self) -> str:
        return f"{str(self.uuid)[:8]}: {self.callback_url}"

    if TYPE_CHECKING:
        id: int
        filter_groups: RelatedManager[FilterGroup]
        cloudevent_filtergroups: RelatedManager[CloudEventFilterGroup]
        scheduled_notifications: RelatedManager[ScheduledNotification]

    @property
    def kanalen(self) -> set[Kanaal]:
        return {f.kanaal for f in self.filter_groups.all()}


class FilterGroup(models.Model):
    """
    link between filters, kanalen and abonnementen
    """

    abonnement = models.ForeignKey(
        Abonnement, on_delete=models.CASCADE, related_name="filter_groups"
    )
    kanaal = models.ForeignKey(
        Kanaal, on_delete=models.CASCADE, related_name="filter_groups"
    )

    if TYPE_CHECKING:
        filters: RelatedManager[Filter]

    class Meta:
        verbose_name = _("filter")
        verbose_name_plural = _("filters")

    def match_pattern(self, msg_filters: object) -> bool:
        # .all() so _get_subs' prefetch_related("filters") is used
        return match_pattern({f.key: f.value for f in self.filters.all()}, msg_filters)


class Filter(models.Model):
    key = models.CharField(_("Sleutel"), max_length=100)
    value = models.CharField(_("Waarde"), max_length=1000)
    filter_group = models.ForeignKey(
        FilterGroup, on_delete=models.CASCADE, related_name="filters"
    )

    def __str__(self) -> str:
        return f"{self.key}: {self.value}"

    class Meta:
        ordering = ("id",)
        verbose_name = _("filter-onderdeel")
        verbose_name_plural = _("filter-onderdelen")
        unique_together = ["filter_group", "key"]


class Notificatie(models.Model):
    forwarded_msg = models.JSONField(encoder=DjangoJSONEncoder)
    kanaal = models.ForeignKey(Kanaal, on_delete=models.CASCADE)

    if TYPE_CHECKING:
        id: int
        scheduled_notifications: RelatedManager[ScheduledNotification]
        notificatieresponse_set: RelatedManager[NotificatieResponse]

    @property
    def last_attempt(self) -> int:
        return (
            self.notificatieresponse_set.aggregate(Max("attempt"))["attempt__max"] or 0
        )

    @property
    def created_date(self) -> datetime | None:
        aanmaakdatum = self.forwarded_msg.get("aanmaakdatum")
        if not aanmaakdatum:
            return None

        return DateTimeField().to_internal_value(aanmaakdatum)

    def __str__(self) -> str:
        return f"Notificatie ({self.kanaal})"


class NotificatieResponse(models.Model):
    notificatie = models.ForeignKey(Notificatie, on_delete=models.CASCADE)
    abonnement = models.ForeignKey(Abonnement, on_delete=models.CASCADE)
    attempt = models.PositiveSmallIntegerField(
        default=1,
        verbose_name=_("attempt"),
        help_text=_("Indicates to which delivery attempt this response belongs."),
    )
    exception = models.CharField(max_length=1000, blank=True)
    response_status = models.IntegerField(null=True)

    def __str__(self) -> str:
        return f"{self.abonnement} {self.response_status or self.exception}"


class CloudEvent(models.Model):
    int_id = models.BigAutoField(
        primary_key=True, serialize=False, verbose_name="ID", help_text=_("internal id")
    )

    id = models.CharField(_("id"), max_length=255, help_text=_("event id"))
    source = models.CharField(_("source"), max_length=255, help_text=_("event source"))
    specversion = models.CharField(
        _("specversion"),
        max_length=50,
        validators=[RegexValidator(regex=r"^(\d+)\.(\d+)")],
        help_text=_("cloudevent spec version used by the event"),
    )
    type = models.CharField(
        _("type"),
        max_length=255,
        help_text=_(
            "event type on which can be subscribed. Example: nl.overheid.zaken.zaak.created"
        ),
    )

    datacontenttype = models.CharField(
        _("data content type"),
        max_length=255,
        blank=True,
        help_text=_(
            "content type of the (optional) cloudevent data. Example: application/json"
        ),
    )
    dataschema = models.CharField(
        _("dataschema"),
        max_length=255,
        blank=True,
        help_text=_("A schema that the data must follow"),
    )
    subject = models.CharField(
        _("subject"),
        max_length=255,
        blank=True,
        help_text=_("the events subject. Example: an uuid of a zaak"),
    )
    time = models.DateTimeField(
        _("time"),
        blank=True,
        null=True,
        help_text=_("the timestamp of when the event happened"),
    )
    data = models.TextField(
        _("data"),
        blank=True,
        null=True,
        help_text=_("extra data using the format defined in datacontentype"),
    )

    if TYPE_CHECKING:
        cloudeventresponse_set: RelatedManager[CloudEventResponse]

    @property
    def last_attempt(self) -> int:
        return (
            self.cloudeventresponse_set.aggregate(Max("attempt"))["attempt__max"] or 0
        )

    def __str__(self) -> str:
        return f"{self.id}:{self.source}:{self.type}:{self.subject}"

    class Meta:
        unique_together = ["id", "source"]


class CloudEventFilterGroup(models.Model):
    abonnement = models.ForeignKey(
        Abonnement, on_delete=models.CASCADE, related_name="cloudevent_filtergroups"
    )

    type_substring = models.CharField(
        _("type substring"),
        max_length=255,
        help_text=_(
            "a substring of an event type that the subscription will watch for"
        ),
    )

    if TYPE_CHECKING:
        filters: RelatedManager[CloudEventFilter]

    def __str__(self) -> str:
        return self.type_substring

    def match_pattern(self, msg_filters: object) -> bool:
        # .all() so _get_subs' prefetch_related("filters") is used
        return match_pattern({f.key: f.value for f in self.filters.all()}, msg_filters)


class CloudEventFilter(models.Model):
    key = models.CharField(_("Sleutel"), max_length=100)
    value = models.CharField(_("Waarde"), max_length=1000)
    cloud_event_filter_group = models.ForeignKey(
        CloudEventFilterGroup, on_delete=models.CASCADE, related_name="filters"
    )

    def __str__(self) -> str:
        return f"{self.key}: {self.value}"

    class Meta:
        ordering = ("id",)
        verbose_name = _("filter-onderdeel")
        verbose_name_plural = _("filter-onderdelen")
        unique_together = ["cloud_event_filter_group", "key"]


class CloudEventResponse(models.Model):
    cloudevent = models.ForeignKey(CloudEvent, on_delete=models.CASCADE)
    abonnement = models.ForeignKey(Abonnement, on_delete=models.CASCADE)
    attempt = models.PositiveSmallIntegerField(
        default=1,
        verbose_name=_("attempt"),
        help_text=_("Indicates to which delivery attempt this response belongs."),
    )
    exception = models.CharField(max_length=1000, blank=True)
    response_status = models.IntegerField(null=True)

    def __str__(self) -> str:
        return f"{self.abonnement} {self.response_status or self.exception}"


class NotificationTypes(models.TextChoices):
    notification = "notification", _("notification")
    cloudevent = "cloudevent", _("cloudevent")


class ScheduledNotification(models.Model):
    id = models.BigAutoField(
        primary_key=True,
        serialize=False,
        verbose_name="ID",
    )
    type = models.CharField(
        _("type"),
        max_length=255,
        choices=NotificationTypes,
        help_text=_("type of notification"),
    )
    task_args = models.JSONField(
        _("task args"),
        encoder=DjangoJSONEncoder,
        help_text=_("the contents of the notification"),
    )
    execute_after = models.DateTimeField(
        _("execute_after"),
        help_text=_("the datetime after which the notification should be executed"),
    )
    attempt = models.PositiveSmallIntegerField(
        _("attempt"),
        help_text=_("the amount of times the scheduled notification as been tried"),
        default=0,
        editable=False,
    )
    task_attempt = models.PositiveSmallIntegerField(
        _("task attempt"),
        help_text=_(
            "the amount of times the underlying notification/cloudevent has been scheduled"
        ),
        default=0,
        editable=False,
    )
    sub = models.ForeignKey(
        Abonnement,
        on_delete=models.CASCADE,
        related_name="scheduled_notifications",
        help_text=_("the subscription that should receive the notification"),
    )
    in_progress = models.BooleanField(
        _("in progress"),
        default=False,
        help_text=_("indicates whether the notification is currently in progress"),
    )
    notificatie = models.ForeignKey(
        Notificatie,
        on_delete=models.CASCADE,
        related_name="scheduled_notifications",
        null=True,
        blank=True,
        help_text=_("the related notification"),
    )
    cloudevent = models.ForeignKey(
        CloudEvent,
        on_delete=models.CASCADE,
        related_name="scheduled_notifications",
        null=True,
        blank=True,
        help_text=_("the related cloudevent"),
    )


def match_pattern(abon_filters: Mapping[str, str], msg_filters: object) -> bool:
    """
    Every abonnement filter key that is in ``msg_filters`` must match its value
    (or be ``"*"``). Data that isn't a mapping has no keys, so it matches like ``{}``.
    """
    if not isinstance(msg_filters, Mapping):
        return True
    # to ignore case during matching let's camelize abon filter keys
    # msg filters are already camelized in MessageSerializer.validate
    camelized = camelize(abon_filters)
    assert isinstance(camelized, dict)
    for abon_filter_key, abon_filter_value in camelized.items():
        if abon_filter_key in msg_filters:
            if not (
                abon_filter_value == "*"
                or abon_filter_value == msg_filters[abon_filter_key]
            ):
                return False
    return True
