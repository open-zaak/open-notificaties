from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _

from django_stubs_ext import StrOrPromise, StrPromise


def mark_experimental(text: StrOrPromise) -> StrPromise:
    return format_lazy(_("**EXPERIMENTEEL** {}"), text)
