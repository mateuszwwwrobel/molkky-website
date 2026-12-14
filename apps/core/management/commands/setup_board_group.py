from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from django.db.models import Q
from wagtail.models import Collection, GroupCollectionPermission, GroupPagePermission, Page

from apps.core.db import FEDERATION_APPS

BOARD_GROUP = "Zarząd PFM"
PAGE_PERMISSIONS = ["add_page", "change_page", "publish_page", "delete_page", "lock_page", "unlock_page"]
COLLECTION_PERMISSIONS = {
    "wagtailimages": ["add_image", "change_image", "choose_image", "delete_image"],
    "wagtaildocs": ["add_document", "change_document", "choose_document", "delete_document"],
}


class Command(BaseCommand):
    help = f'Create or update the "{BOARD_GROUP}" group: full access to pages, media and federation data.'

    def handle(self, *args, **options):
        group, created = Group.objects.get_or_create(name=BOARD_GROUP)

        model_permissions = Permission.objects.filter(
            Q(content_type__app_label__in=FEDERATION_APPS)
            | Q(content_type__app_label="core", codename="change_sitesettings")
            | Q(content_type__app_label="wagtailadmin", codename="access_admin")
            | Q(content_type__app_label="wagtailredirects")
            | Q(content_type__app_label="wagtailforms")
        )
        group.permissions.add(*model_permissions)

        root_page = Page.get_first_root_node()
        for codename in PAGE_PERMISSIONS:
            GroupPagePermission.objects.get_or_create(
                group=group, page=root_page, permission=Permission.objects.get(content_type__app_label="wagtailcore", codename=codename)
            )

        root_collection = Collection.get_first_root_node()
        for app_label, codenames in COLLECTION_PERMISSIONS.items():
            for codename in codenames:
                GroupCollectionPermission.objects.get_or_create(
                    group=group,
                    collection=root_collection,
                    permission=Permission.objects.get(content_type__app_label=app_label, codename=codename),
                )

        if options["verbosity"]:
            verb = "Created" if created else "Updated"
            self.stdout.write(self.style.SUCCESS(f'{verb} group "{BOARD_GROUP}" ({group.permissions.count()} permissions).'))
