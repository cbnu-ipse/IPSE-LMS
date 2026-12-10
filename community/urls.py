from django.urls import path
from . import officer_views, views

urlpatterns = [
    path('', views.community_main, name='community_main'),
    path('post/add/', views.post_add, name='post_add'),
    path('post/<int:post_id>/delete/', views.delete_post, name='delete_post'),
    path('post/<int:post_id>/edit/', views.edit_post, name='edit_post'),
    path('notice/<int:notice_id>/', views.notice_detail, name='notice_detail'),
    path('activity/<int:activity_id>/', views.activity_detail, name='activity_detail'),
    path('upload-image/', views.upload_editor_image, name='upload_editor_image'),
    # 임원진 전용 인수인계 게시판 (회장·부회장·임원진만, community/officers.py)
    path('officers/', officer_views.officer_list, name='officer_list'),
    path('officers/new/', officer_views.officer_create, name='officer_create'),
    path('officers/<int:post_id>/', officer_views.officer_detail, name='officer_detail'),
    path('officers/<int:post_id>/edit/', officer_views.officer_edit, name='officer_edit'),
    path('officers/<int:post_id>/delete/', officer_views.officer_delete, name='officer_delete'),
    path('officers/<int:post_id>/files/<int:file_id>/', officer_views.officer_attachment_download, name='officer_attachment_download'),
    path('officers/<int:post_id>/files/<int:file_id>/delete/', officer_views.officer_attachment_delete, name='officer_attachment_delete'),
    path('officers/<int:post_id>/comments/add/', officer_views.officer_comment_add, name='officer_comment_add'),
    path('officers/<int:post_id>/comments/<int:comment_id>/delete/', officer_views.officer_comment_delete, name='officer_comment_delete'),
    path('img/<int:width>/<path:name>', views.resized_image, name='resized_image'),
    path('upload-video/', views.upload_editor_video, name='upload_editor_video'),
    path('schedules/', views.schedule_list, name='schedule_list'),
    path('schedule/<int:schedule_id>/', views.schedule_detail, name='schedule_detail'),
    # 투표
    # 설문조사 API 및 CSV 내보내기
    path('surveys/<int:survey_id>/respond/', views.survey_respond, name='survey_respond'),
    path('surveys/<int:survey_id>/results/export/', views.survey_results_export, name='survey_results_export'),
    path('api/surveys/<int:survey_id>/results/', views.survey_results_api, name='survey_results_api'),
    # iCal 캘린더 피드
    path('schedules/calendar.ics', views.global_calendar_feed, name='global_calendar_feed'),
    path('schedules/personal/<str:token>/calendar.ics', views.personal_calendar_feed, name='personal_calendar_feed'),
    path('schedules/subscribe/', views.calendar_subscribe, name='calendar_subscribe'),
    # 신규 동아리 부원 모집
    path('recruitment/', views.recruit_list, name='recruit_list'),
    path('recruitment/create/', views.recruit_create, name='recruit_create'),
    path('recruitment/<int:form_id>/edit/', views.recruit_edit, name='recruit_edit'),
    path('recruitment/<int:form_id>/manage/', views.recruit_manage, name='recruit_manage'),
    path('recruitment/<int:form_id>/csv/', views.recruit_download_csv, name='recruit_download_csv'),
    
    # ─── 자유 게시판 및 번개 모임 (Meetup) ──────────────────────────────────────
    path('home/', views.community_home, name='community_home'),
    path('board/<int:post_id>/', views.post_detail, name='post_detail'),
    path('board/add/', views.post_create, name='post_create'),
    path('board/<int:post_id>/edit/', views.post_edit, name='post_edit'),
    path('board/attachment/<int:attachment_id>/delete/', views.delete_attachment_api, name='delete_attachment_api'),
    path('board/<int:post_id>/delete/', views.post_delete, name='post_delete'),
    path('meetups/', views.gathering_list, name='gathering_list'),
    path('meetup/<int:gathering_id>/', views.gathering_detail, name='gathering_detail'),
    path('meetup/create/', views.gathering_create, name='gathering_create'),
    path('meetup/<int:gathering_id>/join/', views.gathering_join_toggle, name='gathering_join_toggle'),
    path('meetup/<int:gathering_id>/cancel/', views.gathering_cancel, name='gathering_cancel'),
    path('board/<int:post_id>/like/', views.post_like_toggle, name='post_like_toggle'),
    path('board/<int:post_id>/dislike/', views.post_dislike_toggle, name='post_dislike_toggle'),
    path('comment/<int:comment_id>/like/', views.comment_like_toggle, name='comment_like_toggle'),
    path('comment/<int:comment_id>/dislike/', views.comment_dislike_toggle, name='comment_dislike_toggle'),
    path('meetup/comment/<int:comment_id>/like/', views.gathering_comment_like_toggle, name='gathering_comment_like_toggle'),
    path('meetup/comment/<int:comment_id>/dislike/', views.gathering_comment_dislike_toggle, name='gathering_comment_dislike_toggle'),
    path('api/og-preview/', views.og_preview, name='og_preview'),
    path('api/sync-notices/', views.sync_notices_api, name='sync_notices_api'),
    # 방명록
    path('guestbook/', views.guestbook, name='guestbook'),
    path('guestbook/api/create/', views.guestbook_create_api, name='guestbook_create_api'),
]