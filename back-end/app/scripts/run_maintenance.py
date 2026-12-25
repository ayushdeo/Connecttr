"""Run the daily maintenance once: delete expired data and closed organizations.

    python -m app.scripts.run_maintenance            # do it
    python -m app.scripts.run_maintenance --settings # only show the periods in force
"""
import sys

from app.core import config
from app.services import maintenance

if __name__ == "__main__":
    print("Retention (days, 0 = keep):", config.RETENTION_DAYS, "| grace period:", config.ORG_DELETION_GRACE_DAYS)
    if "--settings" not in sys.argv:
        print("Deleted:", maintenance.run_daily())
