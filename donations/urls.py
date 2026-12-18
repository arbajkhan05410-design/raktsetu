from django.urls import path
from . import views

urlpatterns = [
    path('request/new/', views.create_request_view, name='create_request'),
    path('request/<int:request_id>/matches/', views.matched_donors_view, name='matched_donors'),
    path('active/', views.active_requests_view, name='active_requests'),
    path('accept/<int:request_id>/', views.accept_request_view, name='accept_request'),
    path('complete/<int:response_id>/', views.mark_donated_view, name='mark_donated'),
    path('verify/<int:response_id>/', views.verify_donation_view, name='verify_donation'),
    path('reject/<int:response_id>/', views.reject_donation_view, name='reject_donation'),
    path('certificate/<int:response_id>/', views.download_certificate_view, name='download_certificate'),
    path('blood-stock/', views.blood_stock_list_view, name='blood_stock_list'),
    path('blood-stock/update/', views.update_blood_stock_view, name='update_blood_stock'),
    path('admin-approve-donation/<int:response_id>/', views.admin_approve_donation_view, name='admin_approve_donation'),
    path('admin-reject-donation/<int:response_id>/', views.admin_reject_donation_view, name='admin_reject_donation'),
    path('verify-certificate/<int:response_id>/', views.verify_certificate_view, name='verify_certificate'),
]