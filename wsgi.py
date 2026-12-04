"""Production entry point for ShuttleTrack (used by gunicorn on Render).

    gunicorn --preload wsgi:app

On first start the database is created with the sample data, so the hosted demo
always has the sample accounts listed in the README. On Render's free plan the
disk is temporary: the demo data resets whenever the service restarts or redeploys.
"""
from pathlib import Path

from werkzeug.middleware.proxy_fix import ProxyFix

from shuttletrack import create_app
from shuttletrack.config import Config
from shuttletrack.db import Database
from shuttletrack.seed import seed

if not Path(Config.DATABASE).exists():
    Path(Config.DATABASE).parent.mkdir(parents=True, exist_ok=True)
    seed(Database(Config.DATABASE))

app = create_app()
# Render terminates HTTPS in front of the app; trust its X-Forwarded-* headers.
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
