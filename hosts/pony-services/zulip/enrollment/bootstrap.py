import re
import secrets
import sys

from django.db import transaction

from zerver.actions.create_user import do_create_user
from zerver.lib.users import check_can_create_bot
from zerver.models import Realm, UserProfile

email = "agent-enrollment@pony-services.invalid"
key = sys.stdin.readline().strip()
if not re.fullmatch("[a-f0-9]{32}", key):
    raise SystemExit("Invalid enrollment credential.")
with transaction.atomic():
    realm = Realm.objects.select_for_update().get(string_id="")
    if realm.host != "zulip.elephant-moth.ts.net" or realm.get_bot_domain() != realm.host:
        raise SystemExit("Unexpected organization host or bot domain.")
    user = UserProfile.objects.filter(realm=realm, delivery_email__iexact=email).first()
    if user is None:
        user = do_create_user(email, None, realm, "Agent Enrollment",
                              role=UserProfile.ROLE_MEMBER, acting_user=None,
                              enable_marketing_emails=False)
        user.api_key = key
        user.save(update_fields=["api_key"])
    if (user.is_bot or not user.is_active or user.role != UserProfile.ROLE_MEMBER
            or user.has_usable_password() or not secrets.compare_digest(user.api_key, key)):
        raise SystemExit("Existing enrollment member does not match the configured identity.")
    check_can_create_bot(user, UserProfile.DEFAULT_BOT)
print("Enrollment member is ready.")
