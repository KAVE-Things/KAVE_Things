"""
WSGI entry point. On PythonAnywhere point the web app's WSGI file at this
module (more details in README.md).
"""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "kave_things.settings")

application = get_wsgi_application()
