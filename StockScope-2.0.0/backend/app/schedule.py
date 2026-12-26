"""External cron entry point. Run python -m app.schedule every five minutes.

Supply STOCKSCOPE_ORIGIN and STOCKSCOPE_JOB_SECRET via the scheduler's secret
store. Never put the bearer value in a crontab, URL or command line.
"""
import os
import sys

import httpx


def invoke():
    target = httpx.URL(os.environ["STOCKSCOPE_ORIGIN"])
    secret = os.environ["STOCKSCOPE_JOB_SECRET"]
    if (not target.host or target.scheme != "https" or target.userinfo or
            target.path != "/" or target.query or target.fragment or len(secret) < 32):
        raise ValueError
    # Do not forward authentication through redirects or print a remote response.
    response = httpx.post(target.join("/api/jobs/monitor"),
                          headers={"Authorization": "Bearer " + secret},
                          timeout=270, follow_redirects=False)
    response.raise_for_status()
    if response.json().get("state") not in ("Complete", "Already claimed"):
        raise ValueError


if __name__ == "__main__":
    try:
        invoke()
    except Exception:
        sys.exit("StockScope job failed. Check scheduler settings and monitoring status.")
