from django.db import models
from accounts.models import UserProfile


class BloodRequest(models.Model):
    URGENCY_CHOICES = [
        ('normal', 'Normal'),
        ('urgent', 'Urgent'),
        ('critical', 'Critical SOS'),
    ]

    STATUS_CHOICES = [
        ('open', 'Open'),
        ('fulfilled', 'Fulfilled'),
        ('cancelled', 'Cancelled'),
    ]

    requester = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='blood_requests')
    patient_name = models.CharField(max_length=100)
    blood_group = models.CharField(max_length=5, choices=UserProfile.BLOOD_GROUPS)
    units_needed = models.PositiveIntegerField(default=1)
    hospital_name = models.CharField(max_length=150)
    city = models.CharField(max_length=100)
    latitude = models.FloatField(blank=True, null=True)
    longitude = models.FloatField(blank=True, null=True)
    urgency = models.CharField(max_length=15, choices=URGENCY_CHOICES, default='urgent')
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='open')
    is_hospital_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.blood_group} ({self.units_needed} units) - {self.hospital_name} [{self.urgency}]"


class DonationResponse(models.Model):
    RESPONSE_STATUS = [
        ('accepted', 'Accepted'),
        ('pending', 'Pending Hospital Proof'),
        ('admin_pending', 'Pending Admin Approval'),
        ('donated', 'Verified & Donated'),
        ('declined', 'Declined'),
    ]

    request = models.ForeignKey(BloodRequest, on_delete=models.CASCADE, related_name='responses')
    donor = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='donation_responses')
    status = models.CharField(max_length=15, choices=RESPONSE_STATUS, default='accepted')
    proof_photo = models.ImageField(upload_to='donation_proofs/', null=True, blank=True)
    verified_by = models.ForeignKey(
        UserProfile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='hospital_verified_donations'
    )
    responded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('request', 'donor')

    def __str__(self):
        return f"{self.donor.user.username} -> {self.request.patient_name} ({self.status})"


class BloodBankStock(models.Model):
    BLOOD_GROUPS = [
        ('A+', 'A+'), ('A-', 'A-'),
        ('B+', 'B+'), ('B-', 'B-'),
        ('AB+', 'AB+'), ('AB-', 'AB-'),
        ('O+', 'O+'), ('O-', 'O-'),
    ]
    hospital = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='blood_stocks')
    blood_group = models.CharField(max_length=5, choices=BLOOD_GROUPS)
    units_available = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('hospital', 'blood_group')

    def __str__(self):
        return f"{self.hospital.user.username} | {self.blood_group}: {self.units_available} units"