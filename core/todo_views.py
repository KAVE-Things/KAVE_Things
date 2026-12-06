"""Todo Lists module: individual / shared / completed tabs."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import TodoForm
from .models import Notification, Todo


def _wants_json(request):
    return (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or "application/json" in request.headers.get("accept", "")
    )


def _todo_stats(user):
    visible = Todo.visible_to(user)
    my_pending = visible.filter(user=user, is_completed=False).count()
    my_completed = visible.filter(user=user, is_completed=True).count()
    shared_pending = visible.filter(todo_type="shared", is_completed=False).count()
    shared_completed = visible.filter(todo_type="shared", is_completed=True).count()
    completed_total = visible.filter(is_completed=True).count()
    total = visible.count()
    return {
        "my_pending": my_pending,
        "my_completed": my_completed,
        "shared_pending": shared_pending,
        "shared_completed": shared_completed,
        "completed_total": completed_total,
        "pending_total": total - completed_total,
        "total": total,
        "progress": round((completed_total / total) * 100) if total else 0,
    }


@login_required
def todo_list(request):
    tab = request.GET.get("tab", "my")
    if tab not in {"my", "shared", "completed"}:
        tab = "my"

    visible = Todo.visible_to(request.user).select_related(
        "user", "user__profile", "completed_by", "completed_by__profile"
    )
    query = request.GET.get("q", "").strip()
    if query:
        visible = visible.filter(Q(title__icontains=query) | Q(description__icontains=query))

    if tab == "my":
        items = visible.filter(user=request.user, is_completed=False)
        heading = "My Todo"
    elif tab == "shared":
        items = visible.filter(todo_type="shared", is_completed=False)
        heading = "Shared Todo"
    else:
        items = visible.filter(is_completed=True)
        heading = "Completed"

    items = list(items.order_by("due_date", "-created_at"))
    stats = _todo_stats(request.user)
    context = {
        "todos": items,
        "tab": tab,
        "heading": heading,
        "q": query,
        "stats": stats,
        "page_title": "Todo Lists",
        "active_page": "todo",
        "today": timezone.localdate(),
        "form": TodoForm(),
    }
    return render(request, "todo/todo_list.html", context)


@login_required
def todo_create(request):
    if request.method == "POST":
        form = TodoForm(request.POST)
        if form.is_valid():
            todo = form.save(commit=False)
            todo.user = request.user
            todo.save()
            messages.success(request, "Todo added.")
            return redirect(f"/todo/?tab={'shared' if todo.is_shared else 'my'}")
    else:
        form = TodoForm(initial={"todo_type": request.GET.get("type", "individual")})
    return render(
        request,
        "todo/todo_form.html",
        {"form": form, "page_title": "Add Todo", "active_page": "todo"},
    )


@login_required
def todo_edit(request, pk):
    todo = get_object_or_404(Todo, pk=pk, user=request.user)
    if request.method == "POST":
        form = TodoForm(request.POST, instance=todo)
        if form.is_valid():
            form.save()
            messages.success(request, "Todo updated.")
            return redirect("/todo/?tab=my")
    else:
        form = TodoForm(instance=todo)
    return render(
        request,
        "todo/todo_form.html",
        {"form": form, "todo": todo, "page_title": "Edit Todo", "active_page": "todo"},
    )


@require_POST
@login_required
def todo_delete(request, pk):
    todo = get_object_or_404(Todo, pk=pk)
    if not todo.can_edit(request.user):
        messages.error(request, "Only the creator can delete this todo.")
        return redirect("/todo/?tab=my")
    title = todo.title
    todo.delete()
    Notification.objects.filter(
        notification_type="todo", related_object_id=pk, is_dismissed=False
    ).update(is_read=True)
    messages.success(request, f"“{title}” deleted.")
    if _wants_json(request):
        return JsonResponse({"ok": True})
    return redirect(request.POST.get("next") or "/todo/")


@require_POST
@login_required
def todo_toggle(request, pk):
    todo = get_object_or_404(Todo, pk=pk)
    if not todo.can_complete(request.user):
        message = "You cannot complete this todo."
        if _wants_json(request):
            return JsonResponse({"ok": False, "error": message}, status=403)
        messages.error(request, message)
        return redirect("/todo/")

    if todo.is_completed:
        todo.reopen()
        completed = False
        # The todo is pending again: bring its open reminders back to unread.
        Notification.objects.filter(
            notification_type="todo", related_object_id=todo.id, is_read=True, is_dismissed=False
        ).update(is_read=False)
    else:
        todo.mark_completed(request.user)
        completed = True
        # Completing a todo retires any open reminders for it.
        Notification.objects.filter(
            notification_type="todo", related_object_id=todo.id, is_dismissed=False
        ).update(is_read=True)

    if _wants_json(request):
        return JsonResponse(
            {
                "ok": True,
                "completed": completed,
                "todo_id": todo.id,
                "completed_by": todo.completed_by.profile.name if completed and todo.completed_by else "",
                "completed_at": todo.completed_at.isoformat() if completed and todo.completed_at else "",
                "stats": _todo_stats(request.user),
            }
        )
    return redirect(request.POST.get("next") or "/todo/")
