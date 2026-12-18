from datetime import timedelta
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone


class UserProfile(models.Model):
    ROLE_CHOICES = [
        ('donor', 'Donor'),
        ('requester', 'Patient / Requester'),
        ('hospital', 'Hospital / Blood Bank'),
        ('admin', 'Super Admin'),
    ]

    BLOOD_GROUPS = [
        ('A+', 'A+'), ('A-', 'A-'),
        ('B+', 'B+'), ('B-', 'B-'),
        ('AB+', 'AB+'), ('AB-', 'AB-'),
        ('O+', 'O+'), ('O-', 'O-'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='donor')
    phone = models.CharField(max_length=15)
    blood_group = models.CharField(max_length=5, choices=BLOOD_GROUPS, blank=True, null=True)
    city = models.CharField(max_length=100)
    latitude = models.FloatField(blank=True, null=True)
    longitude = models.FloatField(blank=True, null=True)
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.username} ({self.role} - {self.blood_group or 'N/A'})"


class DonorStatus(models.Model):
    donor = models.OneToOneField(UserProfile, on_delete=models.CASCADE, related_name='donor_status')
    is_available = models.BooleanField(default=True)
    last_donation_date = models.DateField(blank=True, null=True)
    next_eligible_date = models.DateField(blank=True, null=True)
    total_donations = models.PositiveIntegerField(default=0)

    def record_donation(self):
        """Donation complete hone par 90 din ka automatic cooldown set karega."""
        today = timezone.now().date()
        self.last_donation_date = today
        self.next_eligible_date = today + timedelta(days=90)
        self.is_available = False
        self.total_donations += 1
        self.save()

    @property
    def is_eligible_today(self):
        if not self.is_available:
            if self.next_eligible_date and timezone.now().date() >= self.next_eligible_date:
                return True
            return False
        return True

    def __str__(self):
        status = "Available" if self.is_eligible_today else f"Cooldown till {self.next_eligible_date}"
        return f"{self.donor.user.username} - {status}"