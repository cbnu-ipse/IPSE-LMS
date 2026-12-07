// 게시글 본문 사진을 점진적으로 보여 준다: 작은 저화질 버전(320px)을 흐리게 먼저 띄우고, 선명한 버전(1600px)이 도착하면 천천히 선명해진다.
// 서버가 작은 버전을 만들어 준다 (community/images.py, /community/img/<너비>/<경로>). 업로드된 사진(/media/editor_images, /media/post_attachments)만 다루고
// 그 밖의 사진(외부 주소, GIF)은 건드리지 않는다. 작은 버전이나 선명한 버전을 못 받으면 원본으로 되돌아가 사진이 사라지는 일이 없게 한다.
(function () {
    'use strict';
    var LOW = 320, HIGH = 1600;
    var UPLOAD = /^\/media\/((?:editor_images|post_attachments)\/[^?#]+\.(?:jpe?g|png|webp))$/i;

    function variant(path, width) { return path.replace(/^\/media\//, '/community/img/' + width + '/'); }

    // 같은 사이트의 업로드 사진이면 /media/... 경로를, 아니면 null
    function uploadPath(src) {
        if (!src) return null;
        var path = src;
        try { var u = new URL(src, window.location.href); if (u.origin !== window.location.origin) return null; path = u.pathname; } catch (e) { return null; }
        return UPLOAD.test(path) ? path : null;
    }

    var io = (typeof IntersectionObserver === 'function') ? new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) { if (entry.isIntersecting) { io.unobserve(entry.target); loadHigh(entry.target); } });
    }, { rootMargin: '400px 0px' }) : null;      // 화면에 가까워졌을 때만 선명한 버전을 받는다 (긴 글에서 아래쪽 사진을 미리 다 받지 않는다)

    function loadHigh(img) {
        var path = img.dataset.piPath, hi = new Image();
        hi.decoding = 'async';
        hi.onload = function () {
            img.src = hi.src;
            requestAnimationFrame(function () { requestAnimationFrame(function () { img.classList.remove('pi-low'); }); });   // 흐림·확대가 천천히 풀린다 (CSS transition)
        };
        hi.onerror = function () { img.src = path; img.classList.remove('pi-low'); };      // 선명한 버전을 못 받으면 원본으로
        hi.src = variant(path, HIGH);
    }

    function upgrade(img) {
        if (img.dataset.pi) return;
        var path = uploadPath(img.getAttribute('src'));
        if (!path) return;
        img.dataset.pi = '1'; img.dataset.piPath = path;
        img.classList.add('pi-img', 'pi-low');
        img.addEventListener('error', function onError() {         // 작은 버전을 못 받으면 원본으로 되돌린다
            img.removeEventListener('error', onError);
            img.src = path; img.classList.remove('pi-low');
        });
        img.src = variant(path, LOW);
        if (io) io.observe(img); else loadHigh(img);
    }

    function scan(root) { Array.prototype.forEach.call(root.querySelectorAll('img'), upgrade); }

    // 본문 뷰어(Toast UI)는 나중에 그려지므로 사진이 추가될 때마다 처리한다
    function watch(root) {
        if (!root) return;
        scan(root);
        new MutationObserver(function (records) {
            records.forEach(function (r) { Array.prototype.forEach.call(r.addedNodes, function (n) {
                if (n.nodeType !== 1) return;
                if (n.tagName === 'IMG') upgrade(n); else if (n.querySelectorAll) scan(n);
            }); });
        }).observe(root, { childList: true, subtree: true });
    }

    window.progressiveImages = { variant: variant, uploadPath: uploadPath, watch: watch, LOW: LOW, HIGH: HIGH };
})();
