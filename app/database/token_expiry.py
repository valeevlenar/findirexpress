import base64
import json
from datetime import datetime, timedelta, timezone


def expiry_date(token, created_at):
    """Read the WB expiry for reminders only. WB determines authorization."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "==="))
        return datetime.fromtimestamp(int(claims["exp"]), timezone.utc)
    except (AttributeError, IndexError, ValueError, TypeError, KeyError, OverflowError, OSError):
        if created_at is None:
            return None
        return (created_at + timedelta(days=180)).astimezone(timezone.utc)
