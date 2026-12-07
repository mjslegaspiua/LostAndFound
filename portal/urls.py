from django.urls import path

from . import api_views, views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('items/', views.item_list, name='item_list'),
    path('items/create/', views.item_create, name='item_create'),
    path('items/<int:pk>/', views.item_detail, name='item_detail'),
    path('items/<int:pk>/edit/', views.item_update, name='item_update'),
    path('items/<int:pk>/delete/', views.item_delete, name='item_delete'),
    path('showcase/', views.public_showcase, name='public_showcase'),
    path('showcase/<int:pk>/', views.public_item_detail, name='public_item_detail'),
    path('account/password/', views.password_change_view, name='password_change'),
    path('claims/<int:pk>/status/', views.claim_update_status, name='claim_update_status'),
    path('admin-panel/', views.admin_panel, name='admin_panel'),
    path('admin-panel/receive/', views.admin_receive_item, name='admin_receive_item'),
    path('admin-panel/items/<int:pk>/receive/', views.admin_receive_existing_item, name='admin_receive_existing_item'),
    path('admin-panel/items/<int:pk>/release/', views.admin_release_item, name='admin_release_item'),
    path('admin-panel/items/<int:pk>/status/', views.admin_item_status, name='admin_item_status'),
    path('admin-panel/categories/create/', views.admin_category_create, name='admin_category_create'),
    path('admin-panel/categories/<int:pk>/delete/', views.admin_category_delete, name='admin_category_delete'),
    path('admin-panel/users/<int:pk>/toggle-staff/', views.admin_user_toggle_staff, name='admin_user_toggle_staff'),
    path('admin-panel/users/<int:pk>/set-role/', views.admin_user_set_role, name='admin_user_set_role'),
    path('admin-panel/users/<int:pk>/toggle-active/', views.admin_user_toggle_active, name='admin_user_toggle_active'),
    path('api/items/', api_views.api_items, name='api_items'),
    path('api/items/<int:pk>/', api_views.api_item_detail, name='api_item_detail'),
    path('login/', views.login_view, name='login'),
    path('register/', views.register_view, name='register'),
    path('logout/', views.logout_view, name='logout'),
]
