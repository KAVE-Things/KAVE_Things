from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    # Tasks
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
    path("gallery/<int:pk>/delete/", views.image_delete, name="image_delete"),
    # Feed
    path("feed/", views.activity_feed, name="activity_feed"),
    # Scheduler
    path("schedule/", views.calendar_view, name="calendar"),
    path("schedule/add/", views.schedule_create, name="schedule_create"),
    path("schedule/<int:pk>/edit/", views.schedule_edit, name="schedule_edit"),
    path("schedule/occurrence/toggle/", views.occurrence_toggle, name="occurrence_toggle"),
    path("agenda/", views.agenda, name="agenda"),
    # Notifications
    path("notifications/", views.notifications, name="notifications"),
    path("notifications/<int:pk>/read/", views.notification_read, name="notification_read"),
    path("notifications/read-all/", views.notification_read_all, name="notification_read_all"),
    path("notifications/<int:pk>/dismiss/", views.notification_dismiss, name="notification_dismiss"),
    # Profile & PWA
    path("profile/", views.profile, name="profile"),
    path("offline/", views.offline, name="offline"),
    path("sw.js", views.service_worker, name="service_worker"),
]
