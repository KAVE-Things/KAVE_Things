import hmac
import logging
import os

from django.core.management import call_command
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def run_reminders(request):
    expected_token = os.environ.get("GITHUB_AUTOMATION_TOKEN", "")
    auth_header = request.headers.get("Authorization", "")
    supplied_token = auth_header.removeprefix("Bearer ").strip()

    if not expected_token or not hmac.compare_digest(
        supplied_token, expected_token
    ):
        return JsonResponse({"status": "unauthorized"}, status=403)

    try:
        call_command("send_reminders")
        return JsonResponse({
            "status": "success",
            "message": "Reminder command completed."
        })
    except Exception:
        logger.exception("GitHub-triggered reminder command failed.")
        return JsonResponse({
            "status": "error",
            "message": "Reminder command failed. Check the server error log."
        }, status=500)
