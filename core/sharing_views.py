from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import ShareAccessForm
from .models import ActivityImage, Document, SharedAccess


def _share_content(request, content):
    form = ShareAccessForm(request.POST or None, user=request.user)
    accesses = SharedAccess.objects.filter(
        owner=request.user,
        content_type=ContentType.objects.get_for_model(content),
        object_id=content.pk,
        is_active=True,
    ).select_related("recipient", "recipient__profile")

    if request.method == "POST" and form.is_valid():
        recipient_value = form.cleaned_data["recipient"]
        if recipient_value == "both":
            recipients = User.objects.filter(is_active=True).exclude(pk=request.user.pk)
        else:
            recipients = User.objects.filter(pk=int(recipient_value), is_active=True).exclude(
                pk=request.user.pk
            )
        if not recipients.exists():
            messages.error(request, "No eligible recipient was found.")
        else:
            for recipient in recipients:
                SharedAccess.objects.update_or_create(
                    owner=request.user,
                    recipient=recipient,
                    content_type=ContentType.objects.get_for_model(content),
                    object_id=content.pk,
                    defaults={
                        "permission_level": form.cleaned_data["permission_level"],
                        "is_active": True,
                    },
                )
            messages.success(request, "Sharing access updated.")
            return redirect(request.path)

    return render(
        request,
        "sharing/share_manage.html",
        {
            "form": form,
            "content": content,
            "accesses": accesses,
            "content_label": content.title if isinstance(content, Document) else content.caption,
            "back_url": (
                "document_detail" if isinstance(content, Document) else "image_detail"
            ),
            "content_pk": content.pk,
            "page_title": "Manage Sharing",
            "active_page": "shared",
        },
    )


@login_required
def document_share(request, pk):
    document = get_object_or_404(Document, pk=pk, owner=request.user)
    return _share_content(request, document)


@login_required
def image_share(request, pk):
    image = get_object_or_404(ActivityImage, pk=pk, user=request.user)
    return _share_content(request, image)


@require_POST
@login_required
def shared_access_revoke(request, pk):
    access = get_object_or_404(SharedAccess, pk=pk, owner=request.user, is_active=True)
    access.delete()
    messages.success(request, "Sharing access revoked.")
    return redirect(request.POST.get("next") or "shared_with_me")


@login_required
def shared_with_me(request):
    tab = request.GET.get("tab", "documents")
    if tab not in {"documents", "images"}:
        tab = "documents"

    accesses = (
        SharedAccess.objects.filter(recipient=request.user, is_active=True)
        .select_related("owner", "owner__profile", "content_type")
        .order_by("-shared_at")
    )
    documents = []
    images = []
    for access in accesses:
        content = access.content_object
        if isinstance(content, Document):
            documents.append({"access": access, "content": content})
        elif isinstance(content, ActivityImage):
            images.append({"access": access, "content": content})

    return render(
        request,
        "sharing/shared_with_me.html",
        {
            "tab": tab,
            "documents": documents,
            "images": images,
            "page_title": "Shared With Me",
            "active_page": "shared",
        },
    )
