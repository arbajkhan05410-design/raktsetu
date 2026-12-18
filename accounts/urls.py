from django.urls import path
from . import views

urlpatterns = [
    path('', views.home_view, name='home'),
    path('register/', views.register_view, name='register'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('admin-panel/', views.admin_dashboard_view, name='admin_dashboard'),
    path('admin-panel/approve/<int:user_id>/', views.approve_hospital_view, name='approve_hospital'),
    path('admin-panel/reject/<int:user_id>/', views.reject_hospital_view, name='reject_hospital'),
    path('admin-panel/block/<int:user_id>/', views.block_hospital_view, name='block_hospital'),
    path('admin-panel/<str:section>/', views.admin_section_view, name='admin_section'),
]