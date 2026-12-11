# KAVE Things

**Tagline:** Organize Your Tasks. Track Your Days. Capture Your Moments.

KAVE Things is a mobile-first, Django-based shared productivity and daily activity platform for exactly two authorized users. It combines task management, todo lists, work tracking with deadline reminders, daily activity tracking, image posting, a personal schedule with event reminders, notifications and a shared activity feed.

## Features

- Secure two-user login with Django authentication and no public signup.
- Dashboard with welcome message, live date/time, today's todos, shared todos, pending/completed works, upcoming deadlines, today's schedule, upcoming reminders and overdue works.
- **Todo Lists** with My Todo / Shared Todo / Completed tabs, checkbox toggle (completed items auto-move to Completed), add/edit/delete, creation date, due dates, priority and pending/completed counts. Shared todos are visible and completable by both members; the completer is recorded.
- **My Works** with title, description, start & due date, due time, priority (Low/Medium/High/Critical), status (Not Started/In Progress/On Hold/Completed), progress %, edit/delete, upcoming deadlines, overdue works and status/priority filters. Each work belongs to its owner only.
- **Work reminders** at 1d/6h/1h/30m/10m/at-due (user-customizable), continuing until the work is completed or the deadline passes, with snooze and automatic cancellation on completion or deletion.
- **Schedule** page with personal events (title, description, date, start/end), exact or relative reminders, Daily/Weekly/Monthly/Custom repeats, month calendar view, upcoming reminders and past events. Deleting an event cancels its reminders automatically.
- **Notification history** with type labels, delivery status, read/dismiss and snooze (10m/1h) controls.
- **Web Push** (VAPID + service worker) so reminders arrive as device notifications when the app is not in the foreground, with in-app toasts and the notification inbox as fallback.
- Scheduler (legacy task calendar) with monthly, weekly and daily views, recurring events, conflict warnings and daily agenda under `/calendar/`.
- In-app reminders and overdue notifications via the `send_reminders` management command for a PythonAnywhere scheduled task.
- Daily activity logging with categories, durations and personal history.
- Activity image gallery supporting multiple JPG, JPEG, PNG and WEBP uploads, captions, descriptions, thumbnails, full-screen viewing, editing and deletion.
- **Document Vault** with private PDF/DOC/DOCX/JPG/JPEG/PNG/TXT uploads, categories, metadata, previews, downloads, replacement, expiry status and expiry reminders.
- **Secure sharing** for documents and gallery photos with View Only or Shared permissions, revocation and a Shared With Me workspace.
- Shared activity feed with task, activity and image updates.
- PWA manifest, service worker, icons, offline fallback and install support.
- Mobile-first responsive design with fixed five-icon bottom navigation and desktop sidebar.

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
| `VAPID_PUBLIC_KEY` | Web Push public key (see `generate_vapid_keys`). |
| `VAPID_PRIVATE_KEY` | Web Push private key; keep secret. |
| `VAPID_CLAIM_EMAIL` | Contact claim in push requests, default `admin@kave.local`. |
| `KAVE_REMINDER_SEND_WINDOW` | Seconds a due reminder may still be delivered late, default `300`. |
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
python manage.py send_reminders --dry-run   # preview without sending
```

## Web Push notifications (optional)

Reminders are always recorded in the in-app notification history. To also deliver
them as device notifications (even when the app is closed):

```bash
python manage.py generate_vapid_keys --write   # prints keys and appends them to .env
```

Then set `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` (from the command output or your
secret store) in the environment and restart the server. On the **Settings** page,
open *Enable notifications* to grant permission and register the device.

Notes:

- Without VAPID keys everything still works: reminders appear in the notification
  inbox and as in-app toasts while the app is open.
- Browsers/operating systems may throttle notifications; enable them in device
  settings for reliable delivery.
- The `send_reminders` scheduled task delivers the push messages, so the browser
  does not need to be open. Delivery status (`sent` / `failed` / `in_app`) is stored
  on each notification row.

### Verify push end-to-end (after deploying)

Run the built-in health check on the server console:

```bash
python manage.py check_push
```

It reports VAPID configuration, `pywebpush` availability, every registered
device, delivery history and a bottom-line verdict with the exact fix.

Quick checklist when the phone shows nothing:

1. `check_push` says **VAPID keys: configured** — otherwise run
   `generate_vapid_keys --write` and restart.
2. The phone has **1 device registered** — open Settings on the phone and tap
   *Enable notifications* (permission must be `granted`, not `denied`).
3. Settings shows **Last reminder delivery: sent to device**. `push failed`
   means the server error log has a `Push delivery failed` entry with the reason.
4. **iPhone/iPad:** Safari only delivers Web Push to sites installed to the
   Home Screen (Share → *Add to Home Screen*). Android Chrome/Edge works in a
   normal tab.
5. Wait for the next `send_reminders` scheduled run (a few minutes).

## Production Notes

- Use Django password hashing and secure sessions.
- Use CSRF protection.
- Use environment variables for sensitive settings.
- Protect uploaded files with Pillow/signature checks, size limits and authenticated delivery.
- Serve static files with WhiteNoise after `python manage.py collectstatic`.
- Configure persistent media storage for uploads; application routes serve private files only to authorized users.

## PythonAnywhere Deployment

1. Create a PythonAnywhere virtualenv and install requirements.
2. Set environment variables in the PythonAnywhere Web app configuration:
   - `DJANGO_DEBUG=0`
   - `DJANGO_SECRET_KEY=<generated-long-key>`
   - `DJANGO_ALLOWED_HOSTS=yourusername.pythonanywhere.com,localhost,127.0.0.1
   - `DJANGO_CSRF_TRUSTED_ORIGINS=https://yourusername.pythonanywhere.com
   - `KAVE_DB_PATH=/home/yourusername/kave-things/db.sqlite3`
   - `KAVE_MEDIA_ROOT=/home/yourusername/kave-things/media`
   - `VAPID_PUBLIC_KEY=<from generate_vapid_keys>`
   - `VAPID_PRIVATE_KEY=<from generate_vapid_keys>`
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

Schedule: `*/5 * * * *`. This single task now creates **all** reminder and
overdue notifications (legacy tasks, My Works and Schedule events), deduplicates
them, honours snoozes/cancellations and delivers Web Push when VAPID keys are
configured.

7. Reload web application and test both users from different devices.

> **Security warning:** changing usernames, passwords or the `DJANGO_SECRET_KEY`
> invalidates existing sessions and (for the secret key) stored data such as
> sessions and password hashes. Update both accounts together, restart the app
> and sign in again on every device. Keep `.env` and VAPID private keys out of
> version control.

## Mobile App Experience

- Mobile-first layout designed for 360px–412px screens.
- Fixed five-icon bottom navigation.
- Desktop sidebar navigation.
- Responsive cards, grids, calendar and gallery.
- PWA install prompt and service worker.
- Offline fallback.
- Safe area insets for phones.

