from django.contrib import admin
from .models import UserProfile, DonorStatus


@admin.action(description='Approve selected Hospital accounts')
def approve_hospitals(modeladmin, request, queryset):
    for profile in queryset:
        profile.user.is_active = True
        profile.user.save()


@admin.action(description='Block / Deactivate selected accounts')
def block_accounts(modeladmin, request, queryset):
    for profile in queryset:
        profile.user.is_active = False
        profile.user.save()


class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'city', 'phone', 'is_approved')
    list_filter = ('role', 'city')
    search_fields = ('user__username', 'city', 'phone')
    actions = [approve_hospitals, block_accounts]

    @admin.display(boolean=True, description='Admin Verified')
    def is_approved(self, obj):
        return obj.user.is_active


admin.site.register(UserProfile, UserProfileAdmin)
admin.site.register(DonorStatus)