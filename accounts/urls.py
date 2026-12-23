from django.urls import path
from django.urls import reverse_lazy
from django.contrib.auth import views as auth_views
from . import friends, membership, president_members, presidency, views

urlpatterns = [
    path(
        "login/",
        views.KoreanLoginView.as_view(template_name="registration/login.html"),
        name="login",
    ),
    path(
        "logout/",
        auth_views.LogoutView.as_view(),
        name="logout",
    ),
    path(
        "password_reset/",
        views.UserPasswordResetView.as_view(),
        name="password_reset",
    ),
    path(
        "password_reset/done/",
        auth_views.PasswordResetDoneView.as_view(template_name="registration/password_reset_done.html"),
        name="password_reset_done",
    ),
    path(
        "reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="registration/password_reset_confirm.html",
            success_url=reverse_lazy("password_reset_complete"),
        ),
        name="password_reset_confirm",
    ),
    path(
        "reset/done/",
        auth_views.PasswordResetCompleteView.as_view(template_name="registration/password_reset_complete.html"),
        name="password_reset_complete",
    ),
    path("register/", views.register, name="register"),
    path('profile/update/api/', views.update_profile_api, name='update_profile_api'),
    path('profile/picture/update/', views.update_profile_picture, name='update_profile_picture'),
    path('profile/redeem-code/', views.redeem_code_api, name='redeem_code_api'),
    path('grant/search/', views.grant_user_search_api, name='grant_user_search_api'),
    path('grant/', views.grant_currency_api, name='grant_currency_api'),
    path('grant/seen/', views.grant_seen_api, name='grant_seen_api'),

    # ─── Profile ───────────────────────────────────────────────────────────────
    path('profile/', views.profile, name='profile'),
    path('profile/edit/', views.edit_profile, name='edit_profile'),
    path('profile/<int:user_id>/', views.profile_single, name='profile_single'),
    path(
        'password/change/',
        auth_views.PasswordChangeView.as_view(
            template_name='setting/password_change.html',
            success_url=reverse_lazy('profile'),
        ),
        name='change_password',
    ),

    # ─── Student Management ────────────────────────────────────────────────────
    path('students/', views.student_list, name='student_list'),
    path('students/add/', views.add_student, name='add_student'),
    path('students/<int:pk>/edit/', views.student_edit, name='student_edit'),
    path('students/<int:pk>/delete/', views.student_delete, name='student_delete'),
    path('students/<int:pk>/level/', views.student_program_edit, name='student_program_edit'),
    path('students/pdf/', views.student_list_pdf, name='student_list_pdf'),

    # ─── Lecturer / Staff Management ───────────────────────────────────────────
    path('lecturers/', views.lecturer_list, name='lecturer_list'),
    path('lecturers/add/', views.add_lecturer, name='add_lecturer'),
    path('lecturers/<int:pk>/edit/', views.staff_edit, name='staff_edit'),
    path('lecturers/<int:pk>/delete/', views.lecturer_delete, name='lecturer_delete'),
    path('lecturers/pdf/', views.lecturer_list_pdf, name='lecturer_list_pdf'),

    # ─── Notifications ────────────────────────────────────────────────────────
    path('notifications/', views.notification_center, name='notification_center'),
    path('notifications/unread-count/', views.unread_notification_count_api, name='unread_notification_count_api'),
    path('notifications/recent/', views.notification_list_api, name='notification_list_api'),
    path('notifications/<int:notification_id>/read/', views.read_and_redirect, name='read_and_redirect'),
    path('notifications/read-all/', views.mark_all_as_read_api, name='mark_all_as_read_api'),
    path('notifications/delete-read/', views.delete_read_notifications_api, name='delete_read_notifications_api'),
    path('notifications/<int:notification_id>/delete/', views.delete_notification_api, name='delete_notification_api'),
    path('notifications/push/subscribe/', views.subscribe_push_api, name='subscribe_push_api'),
    path('notifications/push/unsubscribe/', views.unsubscribe_push_api, name='unsubscribe_push_api'),
    path('graduation/apply/', membership.graduation_apply, name='graduation_apply'),
    path('graduation/cancel/', membership.graduation_cancel, name='graduation_cancel'),
    path('graduation-requests/', membership.graduation_requests, name='graduation_requests'),
    path('graduation-requests/<int:request_id>/', membership.graduation_review, name='graduation_review'),
    path('withdraw/', membership.withdraw, name='withdraw'),
    path('president/', presidency.president_page, name='president_page'),
    path('president/members/', president_members.member_list, name='president_members'),
    path('president/members/<int:user_id>/', president_members.member_detail, name='president_member'),
    path('president/members/<int:user_id>/set/', president_members.member_set, name='president_member_set'),
    path('president/members/<int:user_id>/grant/', president_members.member_grant, name='president_member_grant'),
    path('president/codes/', president_members.code_list, name='president_codes'),
    path('president/codes/<int:code_id>/toggle/', president_members.code_toggle, name='president_code_toggle'),
    path('president/posts/', president_members.post_list, name='president_posts'),
    path('president/posts/<int:post_id>/', president_members.post_action, name='president_post_action'),
    path('president/boards/add/', presidency.board_add, name='president_board_add'),
    path('president/boards/<int:board_id>/delete/', presidency.board_delete, name='president_board_delete'),
    path('president/officers/', presidency.officer_set, name='president_officer_set'),
    path('president/transfer/', presidency.transfer_start, name='president_transfer_start'),
    path('president/transfer/cancel/', presidency.transfer_cancel, name='president_transfer_cancel'),
    path('friends/', friends.friends_api, name='friends_api'),
    path('friends/request/', friends.friend_request_api, name='friend_request_api'),
    path('friends/respond/', friends.friend_respond_api, name='friend_respond_api'),
    path('friends/remove/', friends.friend_remove_api, name='friend_remove_api'),

    # ─── LMS Integration ───────────────────────────────────────────────────────
    path('lms/', views.lms_page, name='lms_page'),
    path('lms/import-assignments/', views.lms_import_assignments_api, name='lms_import_assignments_api'),
    path('lms/download/', views.lms_download_file, name='lms_download_file'),
    
    # ─── Attendance ────────────────────────────────────────────────────────────
    path('attendance/check/', views.attendance_check_api, name='attendance_check_api'),

    # ─── DEBUG ONLY ────────────────────────────────────────────────────────────
    path('debug/reset-today/', views.debug_reset_today, name='debug_reset_today'),
]