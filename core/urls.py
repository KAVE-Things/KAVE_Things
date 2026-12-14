from django.urls import path

from . import (
    automation_views,
    document_views,
    event_views,
    settings_views,
    sharing_views,
    todo_views,
    views,
    work_views,
)

urlpatterns = [
    path("automation/run-reminders/", automation_views.run_reminders, name="run_reminders"),
    path("", views.dashboard, name="dashboard"),
    # Tasks (legacy shared to-do list, kept for compatibility)
    path("tasks/", views.task_list, name="task_list"),
    path("my-tasks/", views.task_list, {"mode": "mine"}, name="my_tasks"),
    path("tasks/add/", views.task_create, name="task_create"),
    path("tasks/<int:pk>/edit/", views.task_edit, name="task_edit"),
    path("tasks/<int:pk>/delete/", views.task_delete, name="task_delete"),
    path("tasks/<int:pk>/toggle/", views.task_toggle, name="task_toggle"),
    # Daily activities
    path("activities/", views.activity_list, name="activity_list"),
    path("activities/add/", views.activity_create, name="activity_create"),
    path("activities/<int:pk>/edit/", views.activity_edit, name="activity_edit"),
    path("activities/<int:pk>/delete/", views.activity_delete, name="activity_delete"),
    # Gallery
    path("gallery/", views.gallery, name="gallery"),
    path("gallery/upload/", views.image_upload, name="image_upload"),
    path("gallery/<int:pk>/", views.image_detail, name="image_detail"),
    path("gallery/<int:pk>/edit/", views.image_edit, name="image_edit"),
    path("gallery/<int:pk>/delete/", views.image_delete, name="image_delete"),
    path("gallery/<int:pk>/preview/", views.image_preview, name="image_preview"),
    path("gallery/<int:pk>/thumbnail/", views.image_thumbnail, name="image_thumbnail"),
    path("gallery/<int:pk>/download/", views.image_download, name="image_download"),
    path("gallery/<int:pk>/share/", sharing_views.image_share, name="image_share"),
    # Documents
    path("documents/", document_views.document_list, name="document_list"),
    path("documents/picker/", document_views.document_picker, name="document_picker"),
    path("documents/upload/", document_views.document_upload, name="document_upload"),
    path("documents/<int:pk>/", document_views.document_detail, name="document_detail"),
    path("documents/<int:pk>/edit/", document_views.document_edit, name="document_edit"),
    path("documents/<int:pk>/delete/", document_views.document_delete, name="document_delete"),
    path("documents/<int:pk>/preview/", document_views.document_preview, name="document_preview"),
    path("documents/<int:pk>/download/", document_views.document_download, name="document_download"),
    path("documents/<int:pk>/share/", sharing_views.document_share, name="document_share"),
    # Shared access
    path("shared/", sharing_views.shared_with_me, name="shared_with_me"),
    path("shared/<int:pk>/revoke/", sharing_views.shared_access_revoke, name="shared_access_revoke"),
    # Feed
    path("feed/", views.activity_feed, name="activity_feed"),
    # ---------------------------------------------------------------------------
    # Todo Lists module
    # ---------------------------------------------------------------------------
    path("todo/", todo_views.todo_list, name="todo_list"),
    path("todo/add/", todo_views.todo_create, name="todo_create"),
    path("todo/<int:pk>/edit/", todo_views.todo_edit, name="todo_edit"),
    path("todo/<int:pk>/delete/", todo_views.todo_delete, name="todo_delete"),
    path("todo/<int:pk>/toggle/", todo_views.todo_toggle, name="todo_toggle"),
    # ---------------------------------------------------------------------------
    # My Works module
    # ---------------------------------------------------------------------------
    path("works/", work_views.work_list, name="work_list"),
    path("works/add/", work_views.work_create, name="work_create"),
    path("works/<int:pk>/edit/", work_views.work_edit, name="work_edit"),
    path("works/<int:pk>/delete/", work_views.work_delete, name="work_delete"),
    path("works/<int:pk>/status/", work_views.work_status, name="work_status"),
    # ---------------------------------------------------------------------------
    # Schedule module (events + reminders)
    # ---------------------------------------------------------------------------
    path("schedule/", event_views.schedule_home, name="schedule"),
    path("schedule/add/", event_views.event_create, name="event_create"),
    path("schedule/<int:pk>/edit/", event_views.event_edit, name="event_edit"),
    path("schedule/<int:pk>/delete/", event_views.event_delete, name="event_delete"),
    # Legacy task calendar (moved off /schedule/)
    path("calendar/", views.calendar_view, name="calendar"),
    path("calendar/add/", views.schedule_create, name="schedule_create"),
    path("calendar/<int:pk>/edit/", views.schedule_edit, name="schedule_edit"),
    path("calendar/occurrence/toggle/", views.occurrence_toggle, name="occurrence_toggle"),
    path("agenda/", views.agenda, name="agenda"),
    # Notifications
    path("notifications/", views.notifications, name="notifications"),
    path("notifications/<int:pk>/read/", views.notification_read, name="notification_read"),
    path("notifications/read-all/", views.notification_read_all, name="notification_read_all"),
    path("notifications/<int:pk>/dismiss/", views.notification_dismiss, name="notification_dismiss"),
    path("notifications/<int:pk>/snooze/", settings_views.notification_snooze, name="notification_snooze"),
    path("notifications/poll/", settings_views.notification_poll, name="notification_poll"),
    # Settings & Web Push
    path("settings/", settings_views.settings_page, name="settings"),
    path("api/push/subscribe/", settings_views.push_subscribe, name="push_subscribe"),
    path("api/push/unsubscribe/", settings_views.push_unsubscribe, name="push_unsubscribe"),
    # Profile & PWA
    path("profile/", views.profile, name="profile"),
    path("profile/<int:pk>/avatar/", views.profile_avatar, name="profile_avatar"),
    path("offline/", views.offline, name="offline"),
    path("sw.js", views.service_worker, name="service_worker"),
]
