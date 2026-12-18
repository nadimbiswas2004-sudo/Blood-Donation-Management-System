from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login as auth_login
from django.contrib.auth import update_session_auth_hash
from django.contrib import messages
from django.views.decorators.cache import never_cache
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.db import transaction
from django.views.decorators.http import require_POST
from .forms import ImportedDonorForm
from BloodDMS.models import (
    Register,
    BloodRequest,
    BloodNotification,
    ImportedDonor,
    UploadedDonorFile,
    BLOOD_GROUP_CHOICES,
)
from datetime import date
from dateutil.relativedelta import relativedelta
import os

def font_page(request):
    return render(request, "font_page.html")

@never_cache
def home(request):
    return render(request, "home.html")


# Register view
def register_user(request):
    if request.method == "POST":
        first_name = request.POST.get("first_name")
        last_name = request.POST.get("last_name")
        username = request.POST.get("username")
        email = request.POST.get("email")

        password = request.POST.get("password")
        confirm_password = request.POST.get("confirm_password")

        whatsapp_number = request.POST.get("whatsapp_number")
        other_number = request.POST.get("other_number")
        address = request.POST.get("address")

        blood_group = request.POST.get("blood_group")
        last_donation_date = request.POST.get("last_donation_date")

        # -------------------------
        # Check password
        # -------------------------
        if password != confirm_password:
            return render(
                request,
                "register_user.html",
                {"error": "Passwords do not match."},
            )

        # -------------------------
        # Check username
        # -------------------------
        if Register.objects.filter(username=username).exists():
            return render(
                request,
                "register_user.html",
                {"error": "Username already exists."},
            )

        # -------------------------
        # Create user
        # -------------------------
        user = Register(
            first_name=first_name,
            last_name=last_name,
            username=username,
            email=email,
            whatsapp_number=whatsapp_number,
            other_number=other_number,
            address=address,
            blood_group=blood_group,
            last_donation_date=last_donation_date or None,
        )

        # Hash password
        user.set_password(password)
        user.save()

        # -------------------------
        # Registration successful
        # Go to login page
        # -------------------------
        return redirect("login")

    return render(request, "register_user.html")


# Login view
def login(request):
    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")

        # Check whether username exists
        if not Register.objects.filter(username=username).exists():
            return render(
                request,
                "login.html",
                {
                    "error": "No account found with this username.",
                    "no_account": True,
                },
            )

        # Authenticate username and password
        user = authenticate(request, username=username, password=password)


        # Wrong password
        if user is None:
            return render(
                request,
                "login.html",
                {"error": "Incorrect password. Please try again."},
            )

        # Login successful
        auth_login(request, user)
        return redirect("home")

    return render(request, "login.html")


def donor_registration(request):
    if request.method == "POST":
        # Get form data
        is_donor = request.POST.get("is_donor")
        blood_group = request.POST.get("blood_group")
        age = request.POST.get("age")
        weight = request.POST.get("weight")
        last_donation_date = request.POST.get("last_donation_date")
        university_batch = request.POST.get("university_batch")

        # Update logged-in user's information
        user = request.user

        user.is_donor = True if is_donor == "yes" else False
        user.blood_group = blood_group
        user.age = age
        user.weight = weight
        user.last_donation_date = last_donation_date or None
        user.university_batch = university_batch

        # Save to database
        user.save()

        # After successful registration
        return redirect("home")

    return render(request, "donor_registration.html")


def blood_search(request):
    blood_group = request.GET.get("blood_group", "")

    # Only show users who are registered as donors
    donors = Register.objects.filter(is_donor=True)

    # Filter by blood group if selected
    if blood_group:
        donors = donors.filter(blood_group=blood_group)

    context = {
        "donors": donors,
        "blood_group": blood_group,
    }

    return render(request, "blood_search.html", context)


@login_required
@require_POST
def delete_registered_donor(request, donor_id):
    if not request.user.is_superuser:
        messages.error(request, "Only admins can delete registered donors.")
        return redirect("home")

    donor = get_object_or_404(Register, pk=donor_id, is_donor=True)
    donor.delete()
    messages.success(request, "Registered donor was deleted.")
    return redirect("blood_search")


def all_blood_donors(request):
    blood_group = request.GET.get("blood_group", "")
    q = request.GET.get("q", "").strip()
    donors = ImportedDonor.objects.select_related("source_file").order_by("name", "id")

    if blood_group:
        donors = donors.filter(blood_group=blood_group)
    if q:
        donors = donors.filter(
            Q(name__icontains=q) | Q(phone__icontains=q) | Q(address__icontains=q)
        )

    return render(
        request,
        "all_blood_donor.html",
        {
            "donors": donors,
            "blood_group": blood_group,
            "q": q,
            "blood_groups": BLOOD_GROUP_CHOICES,
        },
    )


def donor_profile(request):
    user = request.user

    if request.method == "POST":
        form_type = request.POST.get("form_type")

        if form_type == "profile":
            user.first_name = request.POST.get("first_name", "").strip()
            user.last_name = request.POST.get("last_name", "").strip()
            user.email = request.POST.get("email", "").strip()
            user.whatsapp_number = request.POST.get("whatsapp_number", "").strip()
            user.other_number = request.POST.get("other_number", "").strip()
            user.address = request.POST.get("address", "").strip()
            user.blood_group = request.POST.get("blood_group")
            user.age = request.POST.get("age") or None
            user.weight = request.POST.get("weight") or None
            user.university_batch = request.POST.get("university_batch", "").strip()
            user.last_donation_date = request.POST.get("last_donation_date") or None
            user.is_donor = request.POST.get("is_donor") == "yes"
            user.save()
            messages.success(request, "Your profile has been updated successfully.")
            return redirect("donor_profile")

        elif form_type == "password":
            current_password = request.POST.get("current_password")
            new_password = request.POST.get("new_password")
            confirm_password = request.POST.get("confirm_password")

            # Check current password
            if not user.check_password(current_password):
                messages.error(request, "Your current password is incorrect.")
                return redirect("donor_profile")

            # Check new password
            if len(new_password) < 8:
                messages.error(request, "New password must contain at least 8 characters.")
                return redirect("donor_profile")

            # Check confirmation
            if new_password != confirm_password:
                messages.error(request, "New passwords do not match.")
                return redirect("donor_profile")

            # Change password
            user.set_password(new_password)
            user.save()

            # Keep user logged in
            update_session_auth_hash(request, user)

            messages.success(request, "Your password has been changed successfully.")
            return redirect("donor_profile")

    return render(request, "donor_profile.html", {"user": user})


@login_required
def request_blood(request):

    if request.method == "POST":

        patient_problem = request.POST.get("patient_problem")
        blood_amount = request.POST.get("blood_amount")
        blood_group = request.POST.get("blood_group")
        required_date = request.POST.get("required_date")
        required_time = request.POST.get("required_time")
        phone_number = request.POST.get("phone_number")
        hospital_name = request.POST.get("hospital_name")

        # ==========================================
        # CREATE BLOOD REQUEST
        # ==========================================

        blood_request = BloodRequest.objects.create(
            patient_problem=patient_problem,
            blood_amount=blood_amount,
            blood_group=blood_group,
            required_date=required_date,
            required_time=required_time,
            phone_number=phone_number,
            hospital_name=hospital_name,
            requested_by=request.user,
        )

        # ==========================================
        # NOTIFICATION MESSAGE
        # ==========================================

        message = (
            f"Blood needed: {blood_group}\n"
            f"Patient problem: {patient_problem}\n"
            f"Amount: {blood_amount} bag(s)\n"
            f"Hospital: {hospital_name}\n"
            f"Date: {required_date}\n"
            f"Time: {required_time}\n"
            f"Contact: {phone_number}"
        )

        # ==========================================
        # 1. ADMIN GETS ALL BLOOD GROUP REQUESTS
        # ==========================================

        admins = Register.objects.filter(
            is_staff=True
        )

        for admin in admins:

            BloodNotification.objects.create(
                donor=admin,
                blood_request=blood_request,
                message=message
            )

        # ==========================================
        # 2. FIND ONLY SAME BLOOD GROUP DONORS
        # ==========================================

        today = date.today()

        three_months_ago = (
            today - relativedelta(months=3)
        )

        donors = Register.objects.filter(
            is_donor=True,
            blood_group=blood_group
        ).exclude(
            is_staff=True
        )

        # ==========================================
        # 3. CHECK DONOR ELIGIBILITY
        # ==========================================

        for donor in donors:

            # Never donated before
            if donor.last_donation_date is None:

                eligible = True

            # Last donation was at least 3 months ago
            elif donor.last_donation_date <= three_months_ago:

                eligible = True

            # Donated within the last 3 months
            else:

                eligible = False

            # ======================================
            # SEND NOTIFICATION
            # ======================================

            if eligible:

                BloodNotification.objects.create(
                    donor=donor,
                    blood_request=blood_request,
                    message=message
                )

        messages.success(
            request,
            "Blood request submitted successfully. "
            "Matching donors and admin have been notified."
        )

        return redirect("notifications")

    return render(
        request,
        "request_blood.html"
    )

@login_required
def notifications(request):

    notifications = BloodNotification.objects.filter(
        donor=request.user
    ).select_related(
        "blood_request",
        "blood_request__requested_by"
    ).order_by(
        "-created_at"
    )


    # Mark notifications as read
    BloodNotification.objects.filter(
        donor=request.user,
        is_read=False
    ).update(
        is_read=True
    )


    return render(
        request,
        "notifications.html",
        {
            "notifications": notifications
        }
    )

@login_required
@require_POST
def delete_notification(request, notification_id):
    notification = get_object_or_404(
        BloodNotification,
        pk=notification_id,
        donor=request.user,
    )
    notification.delete()
    messages.success(request, "Notification was deleted.")
    return redirect("notifications")


@login_required
@require_POST
def delete_all_notifications(request):
    BloodNotification.objects.filter(donor=request.user).delete()
    messages.success(request, "All notifications were deleted.")
    return redirect("notifications")


def donation_benefits(request):
    return render(request, "donation_benefits.html")

# =========================================================
# ADMIN DASHBOARD
# =========================================================

@login_required
def admin_dashboard(request):
    if not request.user.is_superuser and not request.user.is_staff:
        messages.error(
            request,
            "You do not have permission to access the Admin Dashboard.",
        )
        return redirect("home")

    if request.method == "POST" and not request.user.is_superuser:
        messages.error(request, "Only admins can manage user roles.")
        return redirect("admin_dashboard")

    # -----------------------------------------------------
    # HANDLE ROLE CHANGE
    # -----------------------------------------------------

    if request.method == "POST":

        # Get selected user ID
        user_id = request.POST.get("user_id")

        # Get selected role
        role = request.POST.get("role")


        # Find user
        user = get_object_or_404(
            Register,
            id=user_id
        )


        # -------------------------------------------------
        # NORMAL USER
        # -------------------------------------------------

        if role == "user":

            user.is_staff = False
            user.is_superuser = False

            user.save()

            messages.success(
                request,
                f"{user.username} is now a normal User."
            )


        # -------------------------------------------------
        # MODERATOR
        # -------------------------------------------------

        elif role == "moderator":

            user.is_staff = True
            user.is_superuser = False

            user.save()

            messages.success(
                request,
                f"{user.username} has been appointed as Moderator."
            )


        # -------------------------------------------------
        # ADMIN
        # -------------------------------------------------

        elif role == "admin":

            user.is_staff = True
            user.is_superuser = True

            user.save()

            messages.success(
                request,
                f"{user.username} has been appointed as Admin."
            )


        # -------------------------------------------------
        # INVALID ROLE
        # -------------------------------------------------

        else:

            messages.error(
                request,
                "Invalid role selected."
            )


        # After saving, reload dashboard
        return redirect("admin_dashboard")


    # =====================================================
    # GET REQUEST
    # =====================================================

    # Get ALL registered members
    users = (
        Register.objects.all().order_by("username")
        if request.user.is_superuser
        else Register.objects.none()
    )


    # =====================================================
    # CONTEXT
    # =====================================================

    context = {
        "users": users,
    }


    # =====================================================
    # SHOW ADMIN DASHBOARD
    # =====================================================

    return render(
        request,
        "admin_dashboard.html",
        context
    )

# ---------------- Upload donor file ----------------
VALID_GROUPS = {g for g, _ in BLOOD_GROUP_CHOICES}


COLUMN_ALIASES = {
    "name": ["name", "full name", "donor name", "student name"],
    "blood_group": ["blood group", "blood", "group", "bg", "blood_group"],
    "phone": ["phone", "mobile", "contact", "number", "phone number", "whatsapp"],
    "address": ["address", "location", "area", "district"],
}


def _clean_group(value):
    """'a +ve' -> 'A+', 'O neg' -> 'O-'"""
    v = str(value or "").upper().replace(" ", "")
    v = v.replace("POSITIVE", "+").replace("POS", "+").replace("+VE", "+")
    v = v.replace("NEGATIVE", "-").replace("NEG", "-").replace("-VE", "-")
    v = v.replace("(", "").replace(")", "")
    return v if v in VALID_GROUPS else None


def _map_headers(header_row):
    """Return {field: column_index} from the header row."""
    mapping = {}
    for idx, cell in enumerate(header_row):
        text = str(cell or "").strip().lower()
        for field, aliases in COLUMN_ALIASES.items():
            if field not in mapping and text in aliases:
                mapping[field] = idx
    return mapping


def _read_excel(file):
    from openpyxl import load_workbook
    wb = load_workbook(file, read_only=True, data_only=True)
    return [list(r) for r in wb.active.iter_rows(values_only=True)]


def _read_pdf(file):
    import pdfplumber
    rows = []
    with pdfplumber.open(file) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                rows.extend(table)
    return rows


def _rows_to_donors(rows, uploaded):
    if not rows:
        return 0, 0
    headers = _map_headers(rows[0])
    if "name" not in headers or "blood_group" not in headers:
        raise ValueError("Header row must contain 'Name' and 'Blood Group' columns.")

    def get(row, field):
        i = headers.get(field)
        return str(row[i]).strip() if i is not None and i < len(row) and row[i] else ""

    donors, skipped = [], 0
    for row in rows[1:]:
        # skip repeated header rows (common in multi-page PDFs)
        if _map_headers(row).get("name") is not None:
            continue
        name, group = get(row, "name"), _clean_group(get(row, "blood_group"))
        if not name or not group:
            skipped += 1
            continue
        donors.append(ImportedDonor(
            name=name, blood_group=group,
            phone=get(row, "phone"), address=get(row, "address"),
            source_file=uploaded,
        ))
    ImportedDonor.objects.bulk_create(donors)
    return len(donors), skipped


@login_required
def edit_imported_donor(request, donor_id):
    if not request.user.is_superuser and not request.user.is_staff:
        messages.error(request, "Only admins and moderators can edit imported donors.")
        return redirect("home")

    donor = get_object_or_404(ImportedDonor, pk=donor_id)
    form = ImportedDonorForm(
        request.POST if request.method == "POST" else None,
        instance=donor,
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"{donor.name} was updated.")
        return redirect("upload_donors")

    return render(
        request,
        "edit_imported_donor.html",
        {"form": form, "donor": donor},
    )


@login_required
def upload_donors(request):
    if not request.user.is_superuser and not request.user.is_staff:
        messages.error(request, "Only admins and moderators can access donor uploads.")
        return redirect("home")

    # ---------- Upload ----------
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "delete_donor":
            donor = get_object_or_404(ImportedDonor, pk=request.POST.get("donor_id"))
            donor.delete()
            messages.success(request, f"{donor.name} was deleted.")
            return redirect("upload_donors")

        if action == "delete_all":
            ImportedDonor.objects.all().delete()
            messages.success(request, "All imported donor records were deleted.")
            return redirect("upload_donors")

        if action == "remove_duplicates":
            seen = set()
            duplicate_ids = []
            with transaction.atomic():
                for donor_id, name, blood_group in ImportedDonor.objects.order_by(
                    "id"
                ).values_list("id", "name", "blood_group"):
                    key = (" ".join(name.casefold().split()), blood_group)
                    if key in seen:
                        duplicate_ids.append(donor_id)
                    else:
                        seen.add(key)

                removed, _ = ImportedDonor.objects.filter(
                    id__in=duplicate_ids
                ).delete()

            messages.success(request, f"{removed} duplicate donor records were removed.")
            return redirect("upload_donors")

        f = request.FILES.get("donor_file")
        if not f:
            messages.error(request, "Please choose a file.")
            return redirect("upload_donors")

        ext = os.path.splitext(f.name)[1].lower().lstrip(".")
        if ext not in ("pdf", "xlsx"):
            messages.error(request, "Only .pdf and .xlsx files are allowed.")
            return redirect("upload_donors")

        uploaded = UploadedDonorFile.objects.create(
            file=f, original_name=f.name, file_type=ext
        )
        try:
            uploaded.file.open("rb")
            rows = _read_pdf(uploaded.file) if ext == "pdf" else _read_excel(uploaded.file)
            uploaded.file.close()
            saved, skipped = _rows_to_donors(rows, uploaded)
        except Exception as e:
            uploaded.delete()
            messages.error(request, f"Could not read the file: {e}")
            return redirect("upload_donors")

        uploaded.rows_imported = saved
        uploaded.save()
        msg = f"{saved} donors saved from {f.name}."
        if skipped:
            msg += f" {skipped} rows skipped (missing name or invalid blood group)."
        messages.success(request, msg)
        return redirect("upload_donors")

    # ---------- Search ----------
    blood_group = request.GET.get("blood_group", "")
    q = request.GET.get("q", "").strip()

    donors = ImportedDonor.objects.select_related("source_file").order_by("name")
    if blood_group:
        donors = donors.filter(blood_group=blood_group)
    if q:
        donors = donors.filter(
            Q(name__icontains=q) | Q(phone__icontains=q) | Q(address__icontains=q)
        )

    context = {
        "donors": donors,
        "blood_group": blood_group,
        "q": q,
        "blood_groups": BLOOD_GROUP_CHOICES,
        "group_counts": ImportedDonor.objects.values("blood_group")
                         .annotate(total=Count("id")).order_by("blood_group"),
        "recent_files": UploadedDonorFile.objects.order_by("-uploaded_at")[:5],
    }
    return render(request, "upload_donors.html", context)
