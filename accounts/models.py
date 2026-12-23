import hashlib
from django.db import models, transaction
from django.urls import reverse
from django.contrib.auth.models import AbstractUser, UserManager
from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.db.models import Q, F
from PIL import Image
from .validators import ASCIIUsernameValidator

class CustomUserManager(UserManager):
    """IPSE 동아리원 검색 및 통계를 위한 매니저"""
    def search(self, query=None):
        queryset = self.get_queryset()
        if query is not None:
            or_lookup = (
                Q(username__icontains=query) |
                Q(first_name__icontains=query) |
                Q(last_name__icontains=query) |
                Q(email__icontains=query)
            )
            queryset = queryset.filter(or_lookup).distinct()
        return queryset

    def get_student_count(self):
        return self.model.objects.filter(is_student=True).count()

    def get_lecturer_count(self):
        return self.model.objects.filter(is_lecturer=True).count()

GENDERS = ((_("M"), _("Male")), (_("F"), _("Female")))

# 졸업생 마크 (Tailwind 빌드에 없는 색도 쓰도록 인라인 스타일)
GRADUATE_BADGE_HTML = (
    '<span title="졸업생" style="display:inline-flex;align-items:center;gap:2px;margin:0 2px;padding:0 5px;'
    'border-radius:999px;background:#eef2ff;color:#4338ca;font-size:10px;font-weight:800;line-height:16px;'
    'vertical-align:middle;white-space:nowrap"><i class="fa-solid fa-graduation-cap"></i>졸업</span>'
)

class User(AbstractUser):
    
    is_student = models.BooleanField(default=False)
    is_lecturer = models.BooleanField(default=False)
    first_name = models.CharField(_("first name"), max_length=150, blank=True, null=True)
    last_name = models.CharField(_("last name"), max_length=150, blank=True, null=True)
    gender = models.CharField(max_length=1, choices=GENDERS, blank=True, null=True)
    phone = models.CharField(max_length=60, blank=True, null=True)
    address = models.CharField(max_length=60, blank=True, null=True)
    picture = models.ImageField(upload_to="profile_pictures/%y/%m/%d/", default="default.png", null=True)
    email = models.EmailField(blank=True, null=True)
    username_validator = ASCIIUsernameValidator()
    objects = CustomUserManager()
    total_points = models.IntegerField(default=0, verbose_name="누적 포인트")
    is_president = models.BooleanField(default=False, verbose_name="회장")
    is_vice_president = models.BooleanField(default=False, verbose_name="부회장")
    is_executive = models.BooleanField(default=False, verbose_name="임원진")
    # 회장 위임 유예기간의 구분 (accounts/presidency.py): "outgoing"=전회장, "incoming"=차회장, ""=해당 없음
    president_handover = models.CharField(max_length=8, blank=True, default="", verbose_name="회장 위임 상태")
    leaves = models.PositiveIntegerField(default=0, verbose_name="낙엽")
    # 할로윈 이벤트 전용 재화 (accounts/treats.py). 낙엽과 별개, 이벤트가 끝난 뒤에만 낙엽으로 환전
    treats = models.PositiveIntegerField(default=0, verbose_name="사탕")
    # 학습 모듈(judge 사이트) 재화 (accounts/credits.py). 낙엽·사탕과 별개, 잔액은 원장(CreditTransaction)과 함께만 바뀐다
    credits = models.PositiveIntegerField(default=0, verbose_name="크레딧")
    # 업로드 자료(과목·교수·족보 구분)를 얼마나 믿을지 0~100 (accounts/trust.py). 강의자는 저장값과 상관없이 항상 100으로 본다
    trust_score = models.PositiveSmallIntegerField(default=50, verbose_name="신뢰도")
    # 놀이터 게임의 AI 플레이어 계정 (is_active=False로 만들어 로그인·랭킹·목록에서 빠진다)
    is_bot = models.BooleanField(default=False, verbose_name="AI 봇")
    # 졸업생: 본인 신청 → 운영진 승인. 기능 제한 없이 이름 옆에 졸업생 마크만 붙는다.
    is_graduate = models.BooleanField(default=False, verbose_name="졸업생")
    graduated_at = models.DateTimeField(null=True, blank=True, verbose_name="졸업생 전환일")
    class Meta:
        ordering = ("-date_joined",)

    @property
    def get_full_name(self):
        """이름이 없을 경우 학번(ID)을 반환하여 시스템 에러를 방지합니다."""
        if self.first_name and self.last_name:
            return f"{self.last_name} {self.first_name}"
        return self.username

    def __str__(self):
        return f"{self.username} ({self.get_full_name})"

    def get_picture(self):
        try:
            return self.picture.url
        except:
            return settings.MEDIA_URL + "default.png"

    @property
    def display_name(self):
        """사이트 노출용 이름: 학생 닉네임 우선, 없으면 학번(username)."""
        try:
            if hasattr(self, "student") and self.student.nickname:
                return self.student.nickname
        except Student.DoesNotExist:
            pass
        return self.username

    @property
    def display_chat_name(self):
        """채팅용 표시 이름: 닉네임 → 실명 → 학번 순 폴백."""
        try:
            if hasattr(self, "student") and self.student.nickname:
                return self.student.nickname
        except Student.DoesNotExist:
            pass
        name = f"{self.last_name or ''}{self.first_name or ''}".strip()
        return name if name else self.username

    @property
    def display_author(self):
        """댓글, 공지, 투표, 설문 등 작성자 표시용 포맷:
        설정한 닉네임이 있으면 닉네임, 없으면 기존 포맷:
        이름(성+이름)이 있으면 '[학번 앞2자리] 이름', 없으면 '학번(username)'
        """
        try:
            if hasattr(self, "student") and self.student.nickname:
                return self.student.nickname
        except Student.DoesNotExist:
            pass

        last = self.last_name or ""
        first = self.first_name or ""
        name = f"{last}{first}".strip()
        
        if name:
            un = self.username or ""
            prefix = ""
            if un.isdigit():
                if len(un) >= 9 and (un.startswith('20') or un.startswith('19')):
                    prefix = un[2:4]
                else:
                    prefix = un[:2]
            
            if prefix:
                return f"[{prefix}] {name}"
            return name
        return self.username

    @property
    def president_title(self):
        """회장 호칭. 위임 유예기간에는 전회장/차회장으로 나뉜다."""
        return {"outgoing": "전회장", "incoming": "차회장"}.get(self.president_handover, "회장")

    @property
    def get_user_role(self):
        """사이트에서 표시할 역할 문자열을 반환합니다."""
        if self.is_superuser:
            return "관리자"
        elif self.is_president:
            return self.president_title
        elif self.is_vice_president:
            return "부회장"
        elif self.is_executive or self.is_lecturer:
            return "임원진"
        elif self.is_student:
            return "동아리원"
        return "일반 사용자"

    @property
    def role_badge_label(self):
        """커뮤니티/랭킹 등에 노출할 역할 뱃지 텍스트를 반환합니다."""
        if self.is_president:
            return self.president_title
        elif self.is_vice_president:
            return "부회장"
        elif self.is_executive or self.is_lecturer:
            return "임원진"
        return ""

    @property
    def role_badge_class(self):
        """역할 뱃지에 적용할 Tailwind CSS 클래스를 반환합니다."""
        if self.is_president:
            return "bg-yellow-100 text-yellow-800 border border-yellow-200"
        elif self.is_vice_president:
            return "bg-amber-100 text-amber-700 border border-amber-200"
        elif self.is_executive or self.is_lecturer:
            return "bg-violet-100 text-violet-700 border border-violet-200"
        return ""

    @property
    def get_rank_medal_class(self):
        """문제 풀이 랭킹 1, 2, 3위에 따라 gold, silver, bronze를 반환합니다. 캐시를 적용합니다."""
        if not self.is_student or self.total_points <= 0:
            return ""
        from django.core.cache import cache
        top_3_ids = cache.get('top_3_solved_user_ids')
        if top_3_ids is None:
            top_3_ids = list(
                User.objects.filter(is_student=True, total_points__gt=0)
                .order_by('-total_points', 'username')
                .values_list('id', flat=True)[:3]
            )
            cache.set('top_3_solved_user_ids', top_3_ids, 60)
            
        if self.id in top_3_ids:
            idx = top_3_ids.index(self.id)
            if idx == 0:
                return 'gold'
            elif idx == 1:
                return 'silver'
            elif idx == 2:
                return 'bronze'
        return ""

    @property
    def graduate_badge_html(self):
        """졸업생 마크 (게시글·댓글·프로필 등 이름 옆)."""
        from django.utils.safestring import mark_safe
        if not self.is_graduate:
            return ""
        return mark_safe(GRADUATE_BADGE_HTML)

    @property
    def badge_html(self):
        """회원 직책 및 랭킹 메달을 아이콘 형태로 반환합니다."""
        from django.utils.safestring import mark_safe
        badges = [GRADUATE_BADGE_HTML] if self.is_graduate else []
        if self.is_president:
            badges.append('<i class="fa-solid fa-crown text-yellow-500" title="' + self.president_title + '" style="margin-left: 2px; margin-right: 2px;"></i>')
        elif self.is_vice_president:
            badges.append('<i class="fa-solid fa-crown text-slate-400" title="부회장" style="margin-left: 2px; margin-right: 2px;"></i>')
        elif self.is_executive or self.is_lecturer:
            badges.append('<i class="fa-solid fa-id-badge text-violet-500" title="임원진" style="margin-left: 2px; margin-right: 2px;"></i>')
            
        medal = self.get_rank_medal_class
        if medal == 'gold':
            badges.append('<i class="fa-solid fa-medal text-yellow-500" title="우수부원 1등" style="margin-left: 2px; margin-right: 2px;"></i>')
        elif medal == 'silver':
            badges.append('<i class="fa-solid fa-medal text-slate-400" title="우수부원 2등" style="margin-left: 2px; margin-right: 2px;"></i>')
        elif medal == 'bronze':
            badges.append('<i class="fa-solid fa-medal text-amber-600" title="우수부원 3등" style="margin-left: 2px; margin-right: 2px;"></i>')
            
        return mark_safe("".join(badges))

    def save(self, *args, **kwargs):
        """프로필 이미지 최적화 로직 유지"""
        super().save(*args, **kwargs)
        try:
            img = Image.open(self.picture.path)
            if img.height > 300 or img.width > 300:
                img.thumbnail((300, 300))
                img.save(self.picture.path)
        except:
            pass

    def adjust_leaves(self, amount, transaction_type, description=""):
        """안전하게 사용자의 낙엽을 조정하는 헬퍼 메서드 (동시성 제어 및 잔액 검증 포함)"""
        with transaction.atomic():
            user = User.objects.select_for_update().get(id=self.id)
            if amount < 0 and user.leaves + amount < 0:
                raise ValueError("낙엽이 부족합니다.")
                
            LeafTransaction.objects.create(
                user=user,
                amount=amount,
                transaction_type=transaction_type,
                description=description
            )


class Student(models.Model):
    """IPSE 동아리원(학생) 상세 정보 모델"""
    student = models.OneToOneField(User, on_delete=models.CASCADE)
    student_number = models.IntegerField(null=True, blank=True, unique=True, verbose_name="학번")

    # 💡 프로필 커스텀을 위해 새로 추가할 필드들
    nickname = models.CharField(max_length=30, blank=True, default="", verbose_name="닉네임")
    bio = models.CharField(max_length=100, blank=True, verbose_name="한 줄 소개")
    github_url = models.URLField(blank=True, verbose_name="GitHub 주소")
    blog_url = models.URLField(blank=True, verbose_name="블로그 주소")
    level = models.IntegerField(default=1, verbose_name="현재 레벨")

    # 동아리원 인증 필드
    is_verified = models.BooleanField(default=False, verbose_name="동아리원 인증 여부")
    verification_document = models.FileField(
        upload_to="verification_docs/%y/%m/%d/",
        null=True,
        blank=True,
        verbose_name="인증 서류",
        help_text="재학증명서 또는 학생증 사진 (JPG, PNG, PDF)",
    )

    # 알림 설정 필드
    notify_gathering_all = models.BooleanField(default=True, verbose_name="전체 번개 모임 알림 받기")
    notify_gathering_joined = models.BooleanField(default=True, verbose_name="참여 중인 번개 모임 알림 받기")
    notify_post_comment = models.BooleanField(default=True, verbose_name="내 게시글 댓글 및 답글 알림 받기")
    notify_game_season_ending = models.BooleanField(default=True, verbose_name="게임 시즌 종료 알림 받기")

    class Meta:
        ordering = ("-student__date_joined",)

    def __str__(self):
        return self.student.get_full_name


class LMSToken(models.Model):
    """충북대 LMS(Moodle) 연동 토큰 저장 모델"""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="lms_token",
        verbose_name="사용자",
    )
    token = models.CharField(max_length=200, verbose_name="LMS 토큰")
    lms_username = models.CharField(max_length=100, blank=True, verbose_name="LMS 아이디")
    moodle_user_id = models.IntegerField(null=True, blank=True, verbose_name="Moodle 사용자 ID")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="연동 일시")
    last_used_at = models.DateTimeField(auto_now=True, verbose_name="마지막 사용")

    class Meta:
        verbose_name = "LMS 토큰"
        verbose_name_plural = "LMS 토큰"

    def __str__(self):
        return f"{self.user.username} - LMS 연동"


class LeafTransaction(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="leaf_transactions")
    amount = models.IntegerField(verbose_name="변동 수량")  # 양수: 획득, 음수: 소비
    transaction_type = models.CharField(max_length=50, verbose_name="거래 유형")
    description = models.CharField(max_length=255, blank=True, verbose_name="상세 내용")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="거래 일시")
    previous_hash = models.CharField(max_length=64, blank=True, verbose_name="이전 트랜잭션 해시")
    hash = models.CharField(max_length=64, blank=True, verbose_name="현재 트랜잭션 해시")

    class Meta:
        ordering = ("created_at",)

    def calculate_hash(self):
        sha = hashlib.sha256()
        created_str = self.created_at.isoformat() if self.created_at else "pending"
        sha.update(f"{self.previous_hash}{self.user_id}{self.amount}{self.transaction_type}{created_str}".encode('utf-8'))
        return sha.hexdigest()

    def save(self, *args, **kwargs):
        if not self.id:
            with transaction.atomic():
                last_tx = LeafTransaction.objects.filter(user=self.user).select_for_update().last()
                if last_tx:
                    self.previous_hash = last_tx.hash
                else:
                    self.previous_hash = "genesis"
                
                super().save(*args, **kwargs)
                self.hash = self.calculate_hash()
                LeafTransaction.objects.filter(id=self.id).update(hash=self.hash)
                
                # F() 객체를 활용하여 동시성 레이스 컨디션 방지
                User.objects.filter(id=self.user_id).update(leaves=F('leaves') + self.amount)
        else:
            raise PermissionError("이미 기록된 거래 이력은 수정할 수 없습니다.")


class LeafCode(models.Model):
    """보상 코드. reward_type에 따라 낙엽 또는 AI 크레딧을 지급한다 (새 재화가 생기면 종류만 늘리면 된다)."""
    class RewardType(models.TextChoices):
        LEAF = "leaf", "낙엽"
        CREDIT = "credit", "크레딧"

    code = models.CharField(max_length=50, unique=True, verbose_name="보상 코드")
    reward_type = models.CharField(max_length=10, choices=RewardType.choices, default=RewardType.LEAF, verbose_name="지급 재화")
    amount = models.PositiveIntegerField(verbose_name="지급 수량")
    is_active = models.BooleanField(default=True, verbose_name="활성화 여부")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="생성 일시")

    class Meta:
        verbose_name = "보상 코드"
        verbose_name_plural = "보상 코드 목록"

    def __str__(self):
        return f"{self.code} ({self.get_reward_type_display()} {self.amount}개)"


class LeafCodeUsage(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="used_codes")
    leaf_code = models.ForeignKey(LeafCode, on_delete=models.CASCADE, related_name="usages")
    used_at = models.DateTimeField(auto_now_add=True, verbose_name="사용 일시")

    class Meta:
        unique_together = ('user', 'leaf_code')
        verbose_name = "보상 코드 사용 이력"
        verbose_name_plural = "보상 코드 사용 이력 목록"

    def __str__(self):
        return f"{self.user.username} - {self.leaf_code.code} 사용"


class Notification(models.Model):
    NOTIFICATION_TYPES = [
        ('gathering_created', '새 번개 모임 개설'),
        ('gathering_join', '모임 참여 신청'),
        ('gathering_leave', '모임 참여 취소'),
        ('gathering_comment', '모임 댓글 등록'),
        ('gathering_update', '모임 정보 변경'),
        ('gathering_cancel', '모임 취소'),
        ('post_comment', '게시글 댓글 등록'),
        ('comment_reply', '댓글 답글 등록'),
        ('game_season_ending', '게임 시즌 종료 예정'),
        ('game_season_reward', '게임 시즌 보상 지급'),
        ('friend_request', '친구 요청'),
        ('friend_accept', '친구 요청 수락'),
        ('game_invite', '게임 초대'),
        ('graduation_request', '졸업생 전환 신청'),
        ('graduation_result', '졸업생 전환 결과'),
        ('currency_grant', '재화 지급'),
    ]

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications',
        verbose_name="수신자"
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications_sent',
        null=True,
        blank=True,
        verbose_name="송신자"
    )
    notification_type = models.CharField(
        max_length=20,
        choices=NOTIFICATION_TYPES,
        verbose_name="알림 유형"
    )
    gathering = models.ForeignKey(
        'community.GatheringEvent',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name="관련 번개 모임"
    )
    post = models.ForeignKey(
        'community.CommunityPost',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name="관련 게시글"
    )
    message = models.CharField(max_length=255, verbose_name="알림 메시지")
    # 알림을 눌렀을 때 이동할 사이트 내부 경로 (예: 게임 초대 → "/game/gostop/?room=3")
    link = models.CharField(max_length=255, blank=True, default="", verbose_name="이동 경로")
    is_read = models.BooleanField(default=False, verbose_name="읽음 여부")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="생성일시")

    class Meta:
        ordering = ['-created_at']
        verbose_name = "알림"
        verbose_name_plural = "알림 목록"

    def __str__(self):
        return f"[{self.get_notification_type_display()}] {self.recipient.username} - {self.message[:20]}"


class Friendship(models.Model):
    """친구 관계. from_user가 요청하고 to_user가 수락하면 accepted가 된다 (한 쌍에 행 하나)."""
    STATUS_CHOICES = [("pending", "요청 중"), ("accepted", "친구")]

    from_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="friend_requests_sent", verbose_name="요청한 사람"
    )
    to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="friend_requests_received", verbose_name="요청받은 사람"
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending", verbose_name="상태")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="요청일시")
    accepted_at = models.DateTimeField(null=True, blank=True, verbose_name="수락일시")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["from_user", "to_user"], name="unique_friendship_pair")]
        verbose_name = "친구 관계"
        verbose_name_plural = "친구 관계 목록"

    def __str__(self):
        return f"{self.from_user} → {self.to_user} ({self.get_status_display()})"

    @classmethod
    def between(cls, a, b):
        """두 사람 사이의 관계 행 (방향 무관). 없으면 None."""
        return cls.objects.filter(
            models.Q(from_user=a, to_user=b) | models.Q(from_user=b, to_user=a)
        ).first()


class CreditTransaction(models.Model):
    """크레딧 원장. 거래마다 거래 후 잔액과 회원별 해시 체인(낙엽 원장과 같은 방식)을 남기고, 한 번 쓰면 고칠 수 없다.
    거래는 accounts/credits.py의 grant / spend로만 만든다."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="credit_transactions")
    amount = models.IntegerField(verbose_name="변동 수량")  # 양수: 획득, 음수: 사용
    balance_after = models.PositiveIntegerField(verbose_name="거래 후 잔액")
    transaction_type = models.CharField(max_length=50, verbose_name="거래 유형")
    description = models.CharField(max_length=255, blank=True, verbose_name="상세 내용")
    created_at = models.DateTimeField(default=timezone.now, editable=False, verbose_name="거래 일시")
    previous_hash = models.CharField(max_length=64, blank=True, verbose_name="이전 거래 해시")
    hash = models.CharField(max_length=64, blank=True, verbose_name="현재 거래 해시")

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["user", "created_at"], name="credit_tx_user_created")]
        verbose_name = "크레딧 거래 내역"
        verbose_name_plural = "크레딧 거래 내역"

    def __str__(self):
        return f"{self.user} {self.amount:+d} ({self.transaction_type})"

    def calculate_hash(self):
        raw = (f"{self.previous_hash}{self.user_id}{self.amount}{self.balance_after}"
               f"{self.transaction_type}{self.created_at.isoformat()}")
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def save(self, *args, **kwargs):
        if self.pk:
            raise PermissionError("이미 기록된 거래 이력은 수정할 수 없습니다.")
        super().save(*args, **kwargs)


class TreatTransaction(models.Model):
    """사탕 원장. 하루 획득 상한과 이벤트 순위(마감 시각까지의 합계)를 이 기록으로 계산한다."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="treat_transactions")
    amount = models.IntegerField(verbose_name="변동 수량")
    transaction_type = models.CharField(max_length=30, verbose_name="유형")
    description = models.CharField(max_length=255, blank=True, verbose_name="상세 내용")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="일시")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "사탕 거래 내역"
        verbose_name_plural = "사탕 거래 내역"

    def __str__(self):
        return f"{self.user} {self.amount:+d} ({self.transaction_type})"


class GraduationRequest(models.Model):
    """졸업생 전환 신청. 본인이 신청하고 운영진(관리자·회장단·임원진)이 승인/거절한다."""
    STATUS_CHOICES = [("pending", "대기"), ("approved", "승인"), ("rejected", "거절")]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="graduation_requests", verbose_name="신청자"
    )
    message = models.CharField(max_length=200, blank=True, verbose_name="신청 메모")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending", verbose_name="상태")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="신청일시")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="graduation_reviews", verbose_name="처리자"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True, verbose_name="처리일시")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "졸업생 전환 신청"
        verbose_name_plural = "졸업생 전환 신청 목록"

    def __str__(self):
        return f"{self.user} - {self.get_status_display()}"


class PushSubscription(models.Model):
    """PWA 백그라운드 푸시 알림을 수신하는 개별 기기 구독 정보"""
    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name='push_subscriptions',
        verbose_name="학생 프로필"
    )
    endpoint = models.TextField(unique=True, verbose_name="푸시 엔드포인트 URL")
    p256dh = models.TextField(verbose_name="클라이언트 공개키(p256dh)")
    auth = models.TextField(verbose_name="클라이언트 인증 토큰(auth)")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="등록일시")

    class Meta:
        verbose_name = "웹 푸시 구독"
        verbose_name_plural = "웹 푸시 구독 목록"

    def __str__(self):
        return f"{self.student.student.username} - {self.endpoint[:30]}..."


class Attendance(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='attendances')
    date = models.DateField(verbose_name="출석 일자")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'date')
        verbose_name = "출석 체크"
        verbose_name_plural = "출석 체크 목록"

    def __str__(self):
        return f"{self.user.username} - {self.date}"


def get_attendance_streak(user, reference_date=None):
    """KST 기준 연속 출석 일수를 반환합니다. reference_date 포함 역방향으로 계산합니다."""
    from datetime import timedelta
    from django.utils import timezone

    if reference_date is None:
        kst_now = timezone.now() + timedelta(hours=9)
        reference_date = kst_now.date()

    attended_dates = set(
        Attendance.objects.filter(user=user).values_list('date', flat=True)
    )

    streak = 0
    check_date = reference_date
    while check_date in attended_dates:
        streak += 1
        check_date -= timedelta(days=1)
    return streak


def get_max_attendance_streak(user):
    """전체 기간을 대상으로 가장 길었던 연속 출석일수를 반환합니다."""
    attended_dates = sorted(
        Attendance.objects.filter(user=user).values_list('date', flat=True)
    )

    max_streak = 0
    current_streak = 0
    prev_date = None
    for d in attended_dates:
        if prev_date is not None and (d - prev_date).days == 1:
            current_streak += 1
        else:
            current_streak = 1
        max_streak = max(max_streak, current_streak)
        prev_date = d
    return max_streak


class CurrencyGrant(models.Model):
    """운영진이 홈페이지에서 회원에게 재화(낙엽·크레딧)를 지급한 기록. 지급받은 사람이 접속하면 한 번 안내 창으로 보여 준다
    (seen_at). 지급 권한은 Django 권한 accounts.grant_currency(관리자 화면에서 부여) 또는 관리자 계정이다."""
    class Currency(models.TextChoices):
        LEAF = "leaf", "낙엽"
        CREDIT = "credit", "크레딧"

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="currency_grants_received",
                                  verbose_name="받은 사람")
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   related_name="currency_grants_given", verbose_name="지급한 사람")
    currency = models.CharField(max_length=10, choices=Currency.choices, verbose_name="재화")
    amount = models.PositiveIntegerField(verbose_name="수량")
    reason = models.CharField(max_length=100, blank=True, verbose_name="사유")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="지급 일시")
    seen_at = models.DateTimeField(null=True, blank=True, verbose_name="받은 사람이 확인한 시각")

    class Meta:
        ordering = ["-id"]
        permissions = [("grant_currency", "재화(낙엽·크레딧)를 지급할 수 있음")]
        indexes = [models.Index(fields=["recipient", "seen_at"], name="grant_recipient_seen")]
        verbose_name = "재화 지급"
        verbose_name_plural = "재화 지급 내역"

    def __str__(self):
        return f"{self.granted_by} → {self.recipient}: {self.get_currency_display()} {self.amount}"


class TrustEvent(models.Model):
    """신뢰도 변동 내역. 점수는 accounts/trust.py의 adjust()로만 바꾼다."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="trust_events")
    delta = models.SmallIntegerField(verbose_name="변동")
    score_after = models.PositiveSmallIntegerField(verbose_name="변동 후 신뢰도")
    reason = models.CharField(max_length=100, verbose_name="사유")
    document_id = models.PositiveIntegerField(null=True, blank=True, verbose_name="관련 자료 ID")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="trust_events_made", verbose_name="처리한 사람")
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-id"]
        verbose_name = "신뢰도 변동 내역"
        verbose_name_plural = "신뢰도 변동 내역"

    def __str__(self):
        return f"{self.user_id} {self.delta:+d} → {self.score_after} ({self.reason})"


class PresidencyTransfer(models.Model):
    """회장 직책 위임 한 건. 유예기간(ends_at까지) 동안 전회장·차회장 둘 다 회장 권한을 가진다 (accounts/presidency.py)."""

    STATUS_CHOICES = [("active", "유예기간"), ("completed", "위임 완료"), ("cancelled", "취소")]

    outgoing = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                 related_name="presidency_given", verbose_name="전회장")
    incoming = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                 related_name="presidency_received", verbose_name="차회장")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="active")
    previous_officers = models.JSONField(default=dict, blank=True, verbose_name="위임 직전 부회장·임원진")
    started_at = models.DateTimeField(auto_now_add=True)
    ends_at = models.DateTimeField(verbose_name="유예기간 종료")
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            models.UniqueConstraint(fields=["status"], condition=models.Q(status="active"), name="one_active_presidency_transfer"),
        ]
        verbose_name = "회장 위임"
        verbose_name_plural = "회장 위임 목록"
