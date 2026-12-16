"""CMS bulk actions for registrations: confirm, move to the waiting list, cancel – each e-mails the teams."""

from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext
from wagtail.snippets.bulk_actions.snippet_bulk_action import SnippetBulkAction

from .models import Registration
from .services import change_status


class RegistrationStatusAction(SnippetBulkAction):
    models = [Registration]
    template_name = "tournaments/admin/confirm_registration_status.html"
    status = None
    question = ""

    def check_perm(self, obj):
        return self.permission_policy.user_has_permission_for_instance(self.request.user, "change", obj)

    @classmethod
    def execute_action(cls, objects, **kwargs):
        changed, promoted = change_status(objects, cls.status)
        kwargs["self"].promoted = promoted
        return len(changed), len(promoted)

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), "action": self}

    def get_success_message(self, num_parent_objects, num_child_objects):
        message = ngettext(
            "%(count)d registration changed, e-mail sent.",
            "%(count)d registrations changed, e-mails sent.",
            num_parent_objects,
        ) % {"count": num_parent_objects}
        if num_child_objects:
            message += " " + ngettext(
                "%(count)d team moved up from the waiting list.",
                "%(count)d teams moved up from the waiting list.",
                num_child_objects,
            ) % {"count": num_child_objects}
        return message


class ConfirmAction(RegistrationStatusAction):
    display_name = _("Confirm")
    action_type = "confirm_registration"
    aria_label = _("Confirm the selected registrations")
    action_priority = 10
    status = Registration.Status.CONFIRMED
    question = _("Confirm these registrations? The teams get an e-mail.")


class WaitlistAction(RegistrationStatusAction):
    display_name = _("Waiting list")
    action_type = "waitlist_registration"
    aria_label = _("Move the selected registrations to the waiting list")
    action_priority = 20
    status = Registration.Status.WAITLIST
    question = _("Move these registrations to the waiting list? The teams get an e-mail.")


class CancelAction(RegistrationStatusAction):
    display_name = _("Cancel registration")
    action_type = "cancel_registration"
    aria_label = _("Cancel the selected registrations")
    action_priority = 25
    classes = {"serious"}
    status = Registration.Status.CANCELLED
    question = _(
        "Cancel these registrations? The teams get an e-mail, and teams from the waiting list move up to the free places."
    )
