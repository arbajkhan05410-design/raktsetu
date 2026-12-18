import io
import json
from datetime import timedelta

import qrcode
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models.functions import Lower
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from accounts.models import DonorStatus, UserProfile
from .models import BloodBankStock, BloodRequest, DonationResponse
from .utils import calculate_distance_km, get_compatible_groups

BLOOD_GROUPS_LIST = ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-']


@login_required
def create_request_view(request):
    if not hasattr(request.user, 'profile'):
        messages.error(request, 'Pehle normal user account se login karein.')
        return redirect('home')

    if request.method == 'POST':
        lat = request.POST.get('latitude') or request.user.profile.latitude
        lon = request.POST.get('longitude') or request.user.profile.longitude

        blood_req = BloodRequest.objects.create(
            requester=request.user.profile,
            patient_name=request.POST.get('patient_name').strip(),
            blood_group=request.POST.get('blood_group'),
            units_needed=int(request.POST.get('units_needed') or 1),
            hospital_name=request.POST.get('hospital_name').strip(),
            city=request.POST.get('city').strip(),
            latitude=float(lat) if lat else None,
            longitude=float(lon) if lon else None,
            urgency=request.POST.get('urgency', 'urgent'),
        )
        messages.success(request, 'Emergency Blood Request live ho gayi hai!')
        return redirect('matched_donors', request_id=blood_req.id)

    return render(request, 'donations/create_request.html', {
        'profile': request.user.profile
    })


@login_required
def matched_donors_view(request, request_id):
    blood_req = get_object_or_404(BloodRequest, id=request_id)
    compatible_groups = get_compatible_groups(blood_req.blood_group)

    donors = UserProfile.objects.filter(
        role='donor',
        blood_group__in=compatible_groups
    ).select_related('user', 'donor_status')

    matched_list = []
    for donor in donors:
        status = getattr(donor, 'donor_status', None)
        if status and not status.is_eligible_today:
            continue

        dist = calculate_distance_km(
            blood_req.latitude, blood_req.longitude,
            donor.latitude, donor.longitude
        )
        matched_list.append({
            'donor': donor,
            'distance': dist,
        })

    matched_list.sort(key=lambda x: x['distance'] if x['distance'] is not None else 99999)

    return render(request, 'donations/matched_donors.html', {
        'blood_req': blood_req,
        'matched_donors': matched_list,
    })


@login_required
def active_requests_view(request):
    profile = getattr(request.user, 'profile', None)
    open_requests = BloodRequest.objects.filter(status='open').order_by('-created_at')

    request_cards = []
    map_pins = []

    for req in open_requests:
        dist = None
        if profile:
            dist = calculate_distance_km(profile.latitude, profile.longitude, req.latitude, req.longitude)

        already_responded = False
        if profile:
            already_responded = DonationResponse.objects.filter(request=req, donor=profile).exists()

        request_cards.append({
            'req': req,
            'distance': dist,
            'already_responded': already_responded,
        })

        if req.latitude and req.longitude:
            map_pins.append({
                'patient': req.patient_name,
                'blood_group': req.blood_group,
                'hospital': req.hospital_name,
                'urgency': req.get_urgency_display(),
                'lat': req.latitude,
                'lon': req.longitude,
            })

    return render(request, 'donations/active_requests.html', {
        'request_cards': request_cards,
        'map_pins_json': json.dumps(map_pins),
        'profile': profile,
    })


@login_required
def accept_request_view(request, request_id):
    profile = request.user.profile
    blood_req = get_object_or_404(BloodRequest, id=request_id, status='open')

    if blood_req.requester == profile:
        messages.error(request, 'Aap apni khud ki blood request accept nahi kar sakte.')
        return redirect('active_requests')

    donor_status, _ = DonorStatus.objects.get_or_create(donor=profile)
    if not donor_status.is_eligible_today:
        messages.error(request, f'Aap abhi 90-day cooldown mein hain (Eligible: {donor_status.next_eligible_date}).')
        return redirect('active_requests')

    DonationResponse.objects.get_or_create(
        request=blood_req,
        donor=profile,
        defaults={'status': 'accepted'}
    )
    messages.success(request, 'Request accept ho gayi! Blood donate karne ke baad "Mark as Donated" click karein.')
    return redirect('dashboard')


@login_required
def mark_donated_view(request, response_id):
    """Donor 'Mark as Donated' click karega -> status 'pending' hoga aur Hospital ke paas jayega."""
    response = get_object_or_404(DonationResponse, id=response_id, donor=request.user.profile)

    if response.status == 'accepted':
        response.status = 'pending'
        response.save()
        messages.success(request, 'Verification request Hospital ko bhej di gayi hai! Approval ke baad PDF Certificate unlock hoga.')

    return redirect('dashboard')


@login_required
def verify_donation_view(request, response_id):
    if request.user.profile.role != 'hospital':
        messages.error(request, 'Only verified hospitals can upload donation proof.')
        return redirect('dashboard')

    resp = get_object_or_404(DonationResponse, id=response_id)

    if request.method != 'POST':
        messages.error(request, 'Kripya donation proof photo upload karein.')
        return redirect('dashboard')

    proof_photo = request.FILES.get('proof_photo')
    if not proof_photo:
        messages.error(request, 'Photo upload karna zaroori hai.')
        return redirect('dashboard')

    # Hospital proof photo + apna naam save karke Admin approval ke liye bhejega
    resp.proof_photo = proof_photo
    resp.verified_by = request.user.profile
    resp.status = 'admin_pending'
    resp.save()

    messages.success(request, 'Proof photo upload ho gayi hai! Admin verification ke baad donor ka certificate unlock hoga.')
    return redirect('dashboard')


@login_required
def admin_approve_donation_view(request, response_id):
    if not (request.user.is_superuser or request.user.is_staff):
        messages.error(request, 'Access Denied: Admin only.')
        return redirect('dashboard')

    resp = get_object_or_404(DonationResponse, id=response_id)

    # 1. Admin approval ke baad donation verified mark karein
    resp.status = 'donated'
    resp.save()

    # 2. Blood request ko Fulfilled/Completed mark karein
    blood_req = resp.request
    blood_req.status = 'fulfilled'
    blood_req.save()

    # 3. Donor ka 90-day cooldown aur total_donations update karein
    donor_status, _ = DonorStatus.objects.get_or_create(donor=resp.donor)
    today = timezone.now().date()
    donor_status.last_donation_date = today
    donor_status.next_eligible_date = today + timedelta(days=90)
    donor_status.total_donations += 1
    donor_status.save()

    messages.success(request, f'Certificate approved! {resp.donor.user.username} ka PDF certificate unlock ho gaya hai.')
    return redirect('admin_section', section='certificates')


@login_required
def admin_reject_donation_view(request, response_id):
    if not (request.user.is_superuser or request.user.is_staff):
        messages.error(request, 'Access Denied: Admin only.')
        return redirect('dashboard')

    resp = get_object_or_404(DonationResponse, id=response_id)
    resp.status = 'declined'
    resp.save()

    messages.error(request, f'{resp.donor.user.username} ka donation proof reject kar diya gaya hai.')
    return redirect('admin_section', section='certificates')


@login_required
def reject_donation_view(request, response_id):
    """Fake claim hone par Hospital usko reject kar sakta hai."""
    response = get_object_or_404(DonationResponse, id=response_id)
    user_profile = getattr(request.user, 'profile', None)

    if not ((user_profile and user_profile.role == 'hospital') or request.user.is_superuser):
        messages.error(request, 'Unauthorized action.')
        return redirect('dashboard')

    if response.status == 'pending':
        response.status = 'declined'
        response.save()
        messages.error(request, f'{response.donor.user.username} ka donation claim reject kar diya gaya hai.')

    return redirect('dashboard')


def _draw_raktsetu_logo(pdf, cx, cy):
    """Top-center par RaktSetu ka crisp Shield + Blood Drop + Cross logo draw karta hai."""
    shield = pdf.beginPath()
    shield.moveTo(cx, cy + 22)
    shield.lineTo(cx + 18, cy + 14)
    shield.lineTo(cx + 16, cy - 4)
    shield.curveTo(cx + 14, cy - 15, cx + 6, cy - 20, cx, cy - 24)
    shield.curveTo(cx - 6, cy - 20, cx - 14, cy - 15, cx - 16, cy - 4)
    shield.lineTo(cx - 18, cy + 14)
    shield.close()
    pdf.setFillColor(colors.HexColor('#DC2626'))
    pdf.setStrokeColor(colors.HexColor('#991B1B'))
    pdf.setLineWidth(1.2)
    pdf.drawPath(shield, stroke=1, fill=1)

    drop = pdf.beginPath()
    drop.moveTo(cx, cy + 12)
    drop.curveTo(cx + 8, cy + 2, cx + 9, cy - 4, cx + 8, cy - 7)
    drop.curveTo(cx + 7, cy - 12, cx + 4, cy - 14, cx, cy - 14)
    drop.curveTo(cx - 4, cy - 14, cx - 7, cy - 12, cx - 8, cy - 7)
    drop.curveTo(cx - 9, cy - 4, cx - 8, cy + 2, cx, cy + 12)
    drop.close()
    pdf.setFillColor(colors.white)
    pdf.drawPath(drop, stroke=0, fill=1)

    pdf.setFillColor(colors.HexColor('#DC2626'))
    pdf.rect(cx - 1.3, cy - 10, 2.6, 8.5, stroke=0, fill=1)
    pdf.rect(cx - 4.25, cy - 7.05, 8.5, 2.6, stroke=0, fill=1)


def _get_certificate_hospital_display(response_obj):
    """Verified hospital ka full name + city cleanly return karta hai (bina duplicate ke)."""
    city = (response_obj.request.city or '').strip().title()

    if getattr(response_obj, 'verified_by', None):
        hosp_name = (
            response_obj.verified_by.user.get_full_name()
            or response_obj.verified_by.user.username
        ).strip().title()
        if response_obj.verified_by.city:
            city = response_obj.verified_by.city.strip().title()
    else:
        hosp_name = (response_obj.request.hospital_name or '').strip().title()
        if hosp_name.lower() == city.lower():
            city_hospital = UserProfile.objects.filter(
                role='hospital', city__iexact=city, user__is_active=True
            ).select_related('user').first()
            if city_hospital:
                hosp_name = (
                    city_hospital.user.get_full_name() or city_hospital.user.username
                ).strip().title()

    if city and city.lower() not in hosp_name.lower():
        return f'{hosp_name}, {city}'
    return hosp_name


@login_required
def download_certificate_view(request, response_id):
    response_obj = get_object_or_404(DonationResponse, id=response_id, status='donated')
    user_profile = getattr(request.user, 'profile', None)

    if not (user_profile in [response_obj.donor, response_obj.request.requester] or (user_profile and user_profile.role == 'hospital') or request.user.is_superuser):
        messages.error(request, 'Aap kisi aur ka certificate download nahi kar sakte.')
        return redirect('dashboard')

    cert_id = f'RS-CERT-{response_obj.id:04d}'
    donor_name = (response_obj.donor.user.get_full_name() or response_obj.donor.user.username).upper()
    blood_group = response_obj.donor.blood_group or response_obj.request.blood_group
    hospital_display = _get_certificate_hospital_display(response_obj)
    donation_date = response_obj.responded_at.strftime('%d %B %Y')

    # Generate Scannable QR Code
    verify_url = request.build_absolute_uri(
        reverse('verify_certificate', args=[response_obj.id])
    )
    qr = qrcode.QRCode(version=1, box_size=8, border=2)
    qr.add_data(verify_url)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color='#0F172A', back_color='white')
    qr_buffer = io.BytesIO()
    qr_img.save(qr_buffer, format='PNG')
    qr_buffer.seek(0)

    # Create Landscape A4 PDF
    buffer = io.BytesIO()
    width, height = landscape(A4)
    pdf = canvas.Canvas(buffer, pagesize=landscape(A4))

    # Double Classic Border
    pdf.setStrokeColor(colors.HexColor('#DC2626'))
    pdf.setLineWidth(6)
    pdf.rect(30, 30, width - 60, height - 60)

    pdf.setStrokeColor(colors.HexColor('#94A3B8'))
    pdf.setLineWidth(1.5)
    pdf.rect(42, 42, width - 84, height - 84)

    # Top Center RaktSetu Vector Logo
    _draw_raktsetu_logo(pdf, width / 2, height - 86)

    # Brand Header
    pdf.setFillColor(colors.HexColor('#DC2626'))
    pdf.setFont('Helvetica-Bold', 26)
    pdf.drawCentredString(width / 2, height - 134, 'RAKTSETU')

    pdf.setFillColor(colors.HexColor('#334155'))
    pdf.setFont('Helvetica', 10)
    pdf.drawCentredString(width / 2, height - 150, 'HYPERLOCAL EMERGENCY BLOOD RESPONSE NETWORK')

    # Title
    pdf.setFillColor(colors.HexColor('#0F172A'))
    pdf.setFont('Helvetica-Bold', 24)
    pdf.drawCentredString(width / 2, height - 196, 'CERTIFICATE OF APPRECIATION')

    pdf.setFillColor(colors.HexColor('#475569'))
    pdf.setFont('Helvetica', 13)
    pdf.drawCentredString(width / 2, height - 232, 'This certificate is proudly presented to')

    # Donor Name
    pdf.setFillColor(colors.HexColor('#DC2626'))
    pdf.setFont('Helvetica-Bold', 30)
    pdf.drawCentredString(width / 2, height - 274, donor_name)

    pdf.setStrokeColor(colors.HexColor('#CBD5E1'))
    pdf.setLineWidth(1)
    pdf.line(width / 2 - 190, height - 286, width / 2 + 190, height - 286)

    # Description
    pdf.setFillColor(colors.HexColor('#1E293B'))
    pdf.setFont('Helvetica', 13)
    pdf.drawCentredString(
        width / 2,
        height - 320,
        f'for their life-saving Blood Donation ({blood_group}) at {hospital_display}.'
    )
    pdf.drawCentredString(
        width / 2,
        height - 342,
        'Your selfless contribution helped save a precious human life.'
    )

    # Bottom Left: Details & Authority
    pdf.setFillColor(colors.HexColor('#0F172A'))
    pdf.setFont('Helvetica-Bold', 11)
    pdf.drawString(75, 140, f'Certificate ID: {cert_id}')

    pdf.setFillColor(colors.HexColor('#334155'))
    pdf.setFont('Helvetica', 10)
    pdf.drawString(75, 122, f'Date: {donation_date}')
    pdf.drawString(75, 106, f'Hospital: {hospital_display}')

    pdf.setStrokeColor(colors.HexColor('#0F172A'))
    pdf.setLineWidth(1)
    pdf.line(75, 88, 290, 88)
    pdf.setFillColor(colors.HexColor('#0F172A'))
    pdf.setFont('Helvetica-Bold', 10)
    pdf.drawString(75, 73, 'Verified by Hospital & RaktSetu Admin')

    # Bottom Right: QR Code
    pdf.drawImage(ImageReader(qr_buffer), width - 175, 74, width=96, height=96)
    pdf.setFillColor(colors.HexColor('#0F172A'))
    pdf.setFont('Helvetica-Bold', 9)
    pdf.drawCentredString(width - 127, 62, 'SCAN TO VERIFY')

    pdf.showPage()
    pdf.save()
    buffer.seek(0)

    http_response = HttpResponse(buffer, content_type='application/pdf')
    http_response['Content-Disposition'] = f'attachment; filename="RaktSetu_Certificate_{cert_id}.pdf"'
    return http_response


def verify_certificate_view(request, response_id):
    resp = DonationResponse.objects.filter(
        id=response_id, status='donated'
    ).select_related('donor__user', 'request', 'verified_by__user').first()

    context = {
        'is_valid': resp is not None,
        'cert_id': f'RS-CERT-{response_id:04d}',
        'donation': resp,
        'hospital_display': _get_certificate_hospital_display(resp) if resp else '',
    }
    return render(request, 'donations/verify_certificate.html', context)


@login_required
def update_blood_stock_view(request):
    profile = request.user.profile
    if profile.role != 'hospital':
        messages.error(request, 'Sirf verified Hospitals hi Blood Bank stock update kar sakte hain.')
        return redirect('dashboard')

    if request.method == 'POST':
        for bg in BLOOD_GROUPS_LIST:
            raw_val = request.POST.get(f'units_{bg}', '0').strip()
            try:
                units = max(0, int(raw_val))
            except ValueError:
                units = 0

            BloodBankStock.objects.update_or_create(
                hospital=profile,
                blood_group=bg,
                defaults={'units_available': units},
            )
        messages.success(request, 'Blood Bank stock successfully update ho gaya hai!')

    return redirect('dashboard')


def blood_stock_list_view(request):
    selected_group = request.GET.get('blood_group', '').strip()
    city_query = request.GET.get('city', '').strip().lower()

    stocks = BloodBankStock.objects.filter(
        hospital__user__is_active=True,
        units_available__gt=0,
    ).select_related('hospital__user').annotate(
        city_lower=Lower('hospital__city')
    ).order_by('hospital__city', 'blood_group')

    if selected_group:
        stocks = stocks.filter(blood_group=selected_group)
    if city_query:
        stocks = stocks.filter(city_lower__contains=city_query)

    context = {
        'stocks': stocks,
        'blood_groups': BLOOD_GROUPS_LIST,
        'selected_group': selected_group,
        'city_query': request.GET.get('city', '').strip(),
    }
    return render(request, 'donations/blood_stock.html', context)