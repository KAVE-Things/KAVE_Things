import mimetypes
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import DocumentCategoryForm, DocumentForm
from .models import Document, DocumentCategory, SharedAccess


def _document_file_response(document, *, download):
    try:
        file_handle = document.file.open("rb")
    except (OSError, ValueError):
        raise Http404("Document file not found.")
    content_type = mimetypes.guess_type(document.file.name)[0] or "application/octet-stream"
    return FileResponse(
        file_handle,
        as_attachment=download,
        filename=document.original_filename or Path(document.file.name).name,
        content_type=content_type,
    )


def _category_choices(user):
    return DocumentCategory.objects.filter(
        Q(owner__isnull=True) | Q(owner=user)
    ).order_by("owner_id", "name")


@login_required
def document_list(request):
    query = request.GET.get("q", "").strip()
    category_id = request.GET.get("category", "")
    sort = request.GET.get("sort", "newest")

    documents = Document.objects.filter(owner=request.user).select_related("category")
    if query:
        documents = documents.filter(
            Q(title__icontains=query)
            | Q(description__icontains=query)
            | Q(original_filename__icontains=query)
        )
    if category_id.isdigit():
        documents = documents.filter(category_id=int(category_id))
    if sort == "oldest":
        documents = documents.order_by("created_at")
    elif sort == "name":
        documents = documents.order_by("title")
    else:
        documents = documents.order_by("-created_at")

    context = {
        "documents": list(documents),
        "categories": _category_choices(request.user),
        "category_id": category_id,
        "q": query,
        "sort": sort,
        "today": timezone.localdate(),
        "page_title": "Document Vault",
        "active_page": "documents",
    }
    return render(request, "documents/document_list.html", context)


@login_required
def document_picker(request):
    """JSON list of documents the current user may open in the in-app viewer.

    Powers the "Documents" picker on My Works, Schedule and Shared To-Do.
    """
    document_ct = ContentType.objects.get_for_model(Document)
    shared_ids = SharedAccess.objects.filter(
        recipient=request.user,
        is_active=True,
        content_type=document_ct,
    ).values_list("object_id", flat=True)

    documents = (
        Document.objects.filter(Q(owner=request.user) | Q(pk__in=list(shared_ids)))
        .distinct()
        .select_related("category", "owner__profile")
        .order_by("-created_at")
    )

    items = []
    for doc in documents:
        if not doc.user_can_view(request.user):
            continue
        items.append(
            {
                "id": doc.pk,
                "title": doc.title,
                "category": doc.category.name,
                "extension": doc.file_extension,
                "size_label": doc.file_size_label,
                "is_owner": doc.owner_id == request.user.id,
                "preview_url": reverse("document_preview", args=[doc.pk]),
                "download_url": reverse("document_download", args=[doc.pk]),
            }
        )
    return JsonResponse({"documents": items})


@login_required
def document_upload(request):
    form = DocumentForm(request.POST or None, request.FILES or None, user=request.user)
    category_form = DocumentCategoryForm(request.POST or None if request.POST.get("category_name") else None)

    if request.method == "POST" and request.headers.get("X-Requested-With") == "XMLHttpRequest":
        uploads = request.FILES.getlist("files")
        titles = request.POST.getlist("titles")
        created = []
        errors = []
        for index, upload in enumerate(uploads):
            title = titles[index].strip() if index < len(titles) else ""
            if not title:
                title = Path(upload.name).stem
            data = {
                "title": title,
                "category": request.POST.get("category"),
                "description": request.POST.get("description", ""),
                "expiry_date": request.POST.get("expiry_date", ""),
                "expiry_reminder_enabled": request.POST.get("expiry_reminder_enabled", "on"),
                "expiry_reminder_days": request.POST.get("expiry_reminder_days", "30"),
            }
            upload_form = DocumentForm(data, {"file": upload}, user=request.user)
            if not upload_form.is_valid():
                errors.append({"filename": upload.name, "errors": upload_form.errors.get_json_data()})
                continue
            document = upload_form.save(commit=False)
            document.owner = request.user
            document.save()
            created.append({"id": document.pk, "title": document.title})
        status = 207 if created and errors else 201 if created else 400
        return JsonResponse({"created": created, "errors": errors}, status=status)

    if request.method == "POST" and request.POST.get("category_name"):
        category_form = DocumentCategoryForm(request.POST)
        if category_form.is_valid():
            category = category_form.save(commit=False)
            category.owner = request.user
            category.save()
            messages.success(request, "Custom category added.")
            return redirect("document_upload")
        messages.error(request, "The category could not be added.")

    if request.method == "POST" and form.is_valid():
        document = form.save(commit=False)
        document.owner = request.user
        document.save()
        messages.success(request, "Document uploaded.")
        return redirect("document_list")

    return render(
        request,
        "documents/document_upload.html",
        {
            "form": form,
            "category_form": category_form,
            "page_title": "Upload Documents",
            "active_page": "documents",
        },
    )


@login_required
def document_detail(request, pk):
    document = get_object_or_404(
        Document.objects.select_related("owner", "owner__profile", "category"),
        pk=pk,
    )
    if not document.user_can_view(request.user):
        raise Http404("Document not found.")
    return render(
        request,
        "documents/document_detail.html",
        {
            "document": document,
            "page_title": document.title,
            "active_page": "documents",
            "is_owner": document.owner_id == request.user.id,
            "can_download": document.user_can_download(request.user),
        },
    )


@login_required
def document_preview(request, pk):
    document = get_object_or_404(Document, pk=pk)
    if not document.user_can_view(request.user):
        raise Http404("Document not found.")
    return _document_file_response(document, download=False)


@login_required
def document_download(request, pk):
    document = get_object_or_404(Document, pk=pk)
    if not document.user_can_download(request.user):
        raise Http404("Document not found.")
    return _document_file_response(document, download=True)


@login_required
def document_edit(request, pk):
    document = get_object_or_404(Document, pk=pk, owner=request.user)
    old_file_name = document.file.name
    form = DocumentForm(request.POST or None, request.FILES or None, instance=document, user=request.user)
    if request.method == "POST" and form.is_valid():
        updated = form.save(commit=False)
        replacement = "file" in form.cleaned_data and form.cleaned_data["file"] is not None
        if replacement:
            updated.original_filename = updated.file.name.rsplit("/", 1)[-1]
        updated.save()
        if replacement and old_file_name and old_file_name != updated.file.name:
            document.file.storage.delete(old_file_name)
        messages.success(request, "Document updated.")
        return redirect("document_detail", pk=document.pk)
    return render(
        request,
        "documents/document_edit.html",
        {
            "form": form,
            "document": document,
            "page_title": f"Edit {document.title}",
            "active_page": "documents",
        },
    )


@require_POST
@login_required
def document_delete(request, pk):
    document = get_object_or_404(Document, pk=pk, owner=request.user)
    document.delete()
    messages.success(request, "Document deleted.")
    return redirect("document_list")
