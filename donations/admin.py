from django.contrib import admin
from .models import BloodRequest, DonationResponse, BloodBankStock

admin.site.register(BloodRequest)
admin.site.register(DonationResponse)
admin.site.register(BloodBankStock)