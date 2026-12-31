"""Promise Keeper. Dates follow the owner's time zone (PK_TZ, default Asia/Kolkata), not the Sprite's UTC clock."""
import os
import time

os.environ["TZ"] = os.environ.get("PK_TZ", "Asia/Kolkata")
if hasattr(time, "tzset"):
    time.tzset()
