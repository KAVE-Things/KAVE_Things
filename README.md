# KAVE Things

**Tagline:** Organize Your Tasks. Track Your Days. Capture Your Moments.

KAVE Things is a mobile-first, Django-based shared productivity and daily activity platform for exactly two authorized users. It combines task management, a shared to-do list, daily activity tracking, image posting, schedules, reminders, notifications and a shared activity feed.

## Features

- Secure two-user login with Django authentication and no public signup.
- Dashboard with welcome message, live date/time, task totals, progress, today’s activities, reminders, recent images and latest feed updates.
- Shared to-do list with create, edit, delete, assign, deadline, priority, description, search, filtering and completion states.
- Interactive task checkboxes with strikethrough completed tasks and progress updates.
- Daily activity logging with categories, durations and personal history.
- Activity image gallery supporting JPG, JPEG, PNG and WEBP with captions, descriptions, uploads, full-screen viewing and deletion.
- Shared activity feed with task, activity and image updates.
- Scheduler with monthly, weekly and daily views, recurring events, conflicts warnings and daily agenda.
- In-app reminders and overdue notifications via the `send_reminders` management command for a PythonAnywhere scheduled task.
- PWA manifest, service worker, icons, offline fallback and install support.
- Mobile-first responsive design with fixed bottom navigation and desktop sidebar.

## Quick Start Locally

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py seed_users
python manage.py runserver
```

Open <http://127.0.0.1:8000/accounts/login/>.

Initial authorised accounts:

- User 1: `varshan`
- User 2: `keerthanaa`
- User 1 password: `varshan45`
- User 2 password: `keerthu`

Both accounts have full staff/admin access (including `/admin/`).

Change both passwords and usernames through Django admin or environment-configured reset commands before production use.

## Environment Variables

| Variable | Purpose |
| --- | --- |
| `DJANGO_DEBUG` | Django debug mode, default `1`. |
| `DJANGO_SECRET_KEY` | Long secret key; required when `DJANGO_DEBUG=0`. |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hosts. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | CSRF trusted origins. |
| `KAVE_DB_PATH` | SQLite database path. |
| `KAVE_MEDIA_ROOT` | Media upload directory. |
| `KAVE_TIME_ZONE` | Application timezone. |
| `KAVE_REMINDER_LOOKBACK_HOURS` | Reminder catch-up window. |
| `DJANGO_SECURE_SSL_REDIRECT` | Enable HTTPS redirect in production. |
| `DJANGO_SESSION_COOKIE_SECURE` | Secure session cookie in production. |
| `DJANGO_CSRF_COOKIE_SECURE` | Secure CSRF cookie in production. |

## Testing

```bash
python manage.py test
python manage.py check
python manage.py makemigrations
python manage.py migrate
python manage.py seed_users
python manage.py send_reminders
```

## Production Notes

- Use Django password hashing and secure sessions.
- Use CSRF protection.
- Use environment variables for sensitive settings.
- Protect uploaded images with Pillow and size/format validation.
- Serve static files with WhiteNoise after `python manage.py collectstatic`.
- Configure media files for user uploads.

## PythonAnywhere Deployment

1. Create a PythonAnywhere virtualenv and install requirements.
2. Set environment variables in the PythonAnywhere Web app configuration:
   - `DJANGO_DEBUG=0`
   - `DJANGO_SECRET_KEY=<generated-long-key>`
   - `DJANGO_ALLOWED_HOSTS=yourusername.pythonanywhere.com,localhost,127.0.0.1
   - `DJANGO_CSRF_TRUSTED_ORIGINS=https://yourusername.pythonanywhere.com
   - `KAVE_DB_PATH=/home/yourusername/kave-things/db.sqlite3`
   - `KAVE_MEDIA_ROOT=/home/yourusername/kave-things/media`
   - `DJANGO_SECURE_SSL_REDIRECT=1`
   - `DJANGO_SESSION_COOKIE_SECURE=1`
   - `DJANGO_CSRF_COOKIE_SECURE=1`
3. Configure the PythonAnywhere WSGI file to point to your project:

```python
# /home/yourusername/kave_things/pythonanywhere_wsgi.py
import os
from django.core.wsgi import get_wsgi_application
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "kave_things.settings")
application = get_wsgi_application()
```

4. In PythonAnywhere Web app settings, set:

```text
Virtualenv path: /home/yourusername/.virtualenvs/kave-things
Wsgi file: /home/yourusername/kave_things/pythonanywhere_wsgi.py
```

5. Deploy code, run migrations, collectstatic and restart:

```bash
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py seed_users
```

6. Create a PythonAnywhere scheduled task for reminders:

```bash
/home/yourusername/.virtualenvs/kave-things/bin/python /home/yourusername/kave_things/manage.py send_reminders
```

Schedule: `*/5 * * * *`.

7. Reload web application and test both users from different devices.

## Mobile App Experience

- Mobile-first layout designed for 360px–412px screens.
- Fixed five-icon bottom navigation.
- Desktop sidebar navigation.
- Responsive cards, grids, calendar and gallery.
- PWA install prompt and service worker.
- Offline fallback.
- Safe area insets for phones.
# KAVE_Things
# KAVE_Things
# KAVE_Things
