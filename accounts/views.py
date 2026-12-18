from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from .models import UserProfile, DonorStatus


def home_view(request):
    return render(request, 'home.html')


def register_view(request):
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')
        role = request.POST.get('role')
        phone = request.POST.get('phone', '').strip()
        blood_group = request.POST.get('blood_group') or None
        city = request.POST.get('city', '').strip()
        lat = request.POST.get('latitude') or None
        lon = request.POST.get('longitude') or None

        if User.objects.filter(username=username).exists():
            messages.error(request, 'Yeh username pehle se taken hai.')
            return redirect('register')

        user = User.objects.create_user(username=username, email=email, password=password)

        # Hospital account default locked rahega jab tak Admin approve na kare
        if role == 'hospital':
            user.is_active = False
            user.save()

        profile = UserProfile.objects.create(
            user=user,
            role=role,
            phone=phone,
            blood_group=blood_group,
            city=city,
            latitude=float(lat) if lat else None,
            longitude=float(lon) if lon else None,
        )

        if role == 'donor':
            DonorStatus.objects.create(donor=profile)

        if role == 'hospital':
            messages.success(
                request,
                'Hospital registration submit ho gayi hai! Admin verification ke baad aap login kar payenge.'
            )
            return redirect('/login/?type=hospital')

        login(request, user)
        messages.success(request, f'RaktSetu mein swagat hai, {username}!')
        return redirect('dashboard')

    return render(request, 'accounts/register.html')


def login_view(request):
    login_type = request.GET.get('type') or request.POST.get('login_type', '')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        user = authenticate(request, username=username, password=password)

        if user is not None:
            if login_type == 'admin' and not (user.is_superuser or user.is_staff):
                messages.error(request, 'Access Denied: Only Admin accounts can login here.')
                return redirect('/login/?type=admin')

            login(request, user)
            if user.is_superuser or user.is_staff:
                return redirect('admin_dashboard')
            return redirect('dashboard')
        else:
            messages.error(request, 'Invalid username or password.')
            if login_type:
                return redirect(f'/login/?type={login_type}')
            return redirect('login')

    return render(request, 'accounts/login.html', {'login_type': login_type})


def logout_view(request):
    logout(request)
    return redirect('home')


@login_required
def dashboard_view(request):
    if request.user.is_superuser or request.user.is_staff:
        return redirect('admin_dashboard')

    from donations.models import BloodRequest, DonationResponse, BloodBankStock

    profile = request.user.profile
    context = {
        'profile': profile,
        'my_requests': BloodRequest.objects.filter(requester=profile, status='open').prefetch_related('responses__donor__user').order_by('-created_at'),
        'completed_requests': BloodRequest.objects.filter(requester=profile).exclude(status='open').prefetch_related('responses__donor__user').order_by('-created_at'),
    }

    if profile.role == 'donor':
        donor_status, _ = DonorStatus.objects.get_or_create(donor=profile)
        context['donor_status'] = donor_status
        context['my_responses'] = DonationResponse.objects.filter(donor=profile).select_related('request').order_by('-responded_at')

    elif profile.role == 'hospital':
        context['pending_verifications'] = DonationResponse.objects.filter(status='pending').select_related('donor__user', 'request').order_by('-responded_at')
        context['verified_donations'] = DonationResponse.objects.filter(status='donated').select_related('donor__user', 'request').order_by('-responded_at')

        stock_map = {
            s.blood_group: s.units_available
            for s in BloodBankStock.objects.filter(hospital=profile)
        }
        blood_groups = ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-']
        context['hospital_stocks'] = [
            {'group': bg, 'units': stock_map.get(bg, 0)}
            for bg in blood_groups
        ]

    return render(request, 'accounts/dashboard.html', context)


@login_required
def admin_dashboard_view(request):
    if not (request.user.is_superuser or request.user.is_staff):
        messages.error(request, 'Access Denied! Sirf Admin hi yeh page dekh sakta hai.')
        return redirect('dashboard')

    from donations.models import BloodRequest, DonationResponse

    context = {
        'pending_hospitals': UserProfile.objects.filter(role='hospital', user__is_active=False).select_related('user'),
        'verified_hospitals': UserProfile.objects.filter(role='hospital', user__is_active=True).select_related('user'),
        'total_donors': UserProfile.objects.filter(role='donor').count(),
        'total_requesters': UserProfile.objects.filter(role='requester').count(),
        'verified_donations_count': DonationResponse.objects.filter(status='donated').count(),
        'emergency_requests': BloodRequest.objects.filter(urgency__in=['critical', 'urgent']),
        'normal_requests': BloodRequest.objects.filter(urgency='normal'),'pending_certificates_count': DonationResponse.objects.filter(status='admin_pending').count(),
    }
    return render(request, 'accounts/admin_dashboard.html', context)


@login_required
def admin_section_view(request, section):
    if not (request.user.is_superuser or request.user.is_staff):
        messages.error(request, 'Access Denied: Admin only.')
        return redirect('dashboard')

    from donations.models import BloodRequest, DonationResponse

    sections_meta = {
        'pending': {'title': 'Pending Hospital Verifications', 'subtitle': 'Approve or reject newly registered hospitals'},
        'verified': {'title': 'Verified Hospitals', 'subtitle': 'Active hospitals approved on RaktSetu'},
        'donors': {'title': 'Registered Donors Directory', 'subtitle': 'All registered blood donors and cooldown status'},
        'requesters': {'title': 'Registered Requesters List', 'subtitle': 'Patients and requesters registered on the platform'},
        'completed': {'title': 'Completed & Verified Donations', 'subtitle': 'Hospital-verified donations with PDF certificates'},
        'emergency': {'title': 'Emergency Blood Requests', 'subtitle': 'Critical & urgent SOS requests'},
        'normal': {'title': 'Normal Blood Requests', 'subtitle': 'Standard blood requests'},
        'certificates': {'title': 'Pending Certificate Verifications', 'subtitle': 'Review hospital-uploaded donation proof photos before unlocking PDF certificates'},
    }

    if section not in sections_meta:
        return redirect('admin_dashboard')

    context = {
        'section': section,
        'page_title': sections_meta[section]['title'],
        'page_subtitle': sections_meta[section]['subtitle'],
    }

    if section == 'pending':
        context['items'] = UserProfile.objects.filter(role='hospital', user__is_active=False).select_related('user')
    elif section == 'verified':
        context['items'] = UserProfile.objects.filter(role='hospital', user__is_active=True).select_related('user')
    elif section == 'donors':
        context['items'] = UserProfile.objects.filter(role='donor').select_related('user', 'donor_status')
    elif section == 'requesters':
        context['items'] = UserProfile.objects.filter(role='requester').select_related('user').prefetch_related('blood_requests')
    elif section == 'completed':
        context['items'] = DonationResponse.objects.filter(status='donated').select_related('donor__user', 'request').order_by('-responded_at')
    elif section == 'emergency':
        context['items'] = BloodRequest.objects.filter(urgency__in=['critical', 'urgent']).order_by('-created_at')
    elif section == 'normal':
        context['items'] = BloodRequest.objects.filter(urgency='normal').order_by('-created_at')
    elif section == 'certificates':
     context['items'] = DonationResponse.objects.filter(status='admin_pending').select_related('donor__user', 'request').order_by('-responded_at')
    return render(request, 'accounts/admin_section.html', context)


@login_required
def approve_hospital_view(request, user_id):
    if not (request.user.is_superuser or request.user.is_staff):
        return redirect('dashboard')

    hosp_user = get_object_or_404(User, id=user_id)
    hosp_user.is_active = True
    hosp_user.save()
    messages.success(request, f'Hospital "{hosp_user.username}" verify aur approve ho gaya hai!')
    return redirect('admin_section', section='pending')


@login_required
def reject_hospital_view(request, user_id):
    if not (request.user.is_superuser or request.user.is_staff):
        return redirect('dashboard')

    hosp_user = get_object_or_404(User, id=user_id)
    username = hosp_user.username
    hosp_user.delete()
    messages.error(request, f'Hospital "{username}" ki registration reject aur delete kar di gayi hai.')
    return redirect('admin_section', section='pending')


@login_required
def block_hospital_view(request, user_id):
    if not (request.user.is_superuser or request.user.is_staff):
        return redirect('dashboard')

    hosp_user = get_object_or_404(User, id=user_id)
    hosp_user.is_active = False
    hosp_user.save()
    messages.error(request, f'Hospital "{hosp_user.username}" ko block kar diya gaya hai.')
    return redirect('admin_section', section='verified')