/**
 * Winter pixelated animation engine for IPSE-LMS.
 * Renders crisp pixel-art club members (with pixelated real profile photos & ranked nicknames)
 * building a snowman and having a snowball fight across unused spaces, ensuring the same
 * animation never appears twice on screen simultaneously.
 */
(function () {
    'use strict';

    var crewEl = document.getElementById('wt-crew-data');
    if (!crewEl) return;

    var rawCrew = [];
    try {
        rawCrew = JSON.parse(crewEl.textContent || '[]');
    } catch (e) {
        rawCrew = [];
    }
    if (!Array.isArray(rawCrew) || !rawCrew.length) {
        rawCrew = [{ name: '', photo: '' }, { name: '', photo: '' }, { name: '', photo: '' }, { name: '', photo: '' }];
    }

    var reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var FULL_CYCLE_SEC = 24;
    var SINGLE_CYCLE_SEC = 12;
    var FRAME_MS = 1000 / 24;

    var OUTFITS = [
        { coat: '#991b35', coatDark: '#6d1326', hat: '#175436', scarf: '#d4a84f', hair: '#2d1e18', hatStyle: 'beanie' },
        { coat: '#1e6b45', coatDark: '#13422b', hat: '#991b35', scarf: '#f5e6c4', hair: '#4a2c1d', hatStyle: 'earmuff' },
        { coat: '#1d4ed8', coatDark: '#1e3a8a', hat: '#d97706', scarf: '#fcfaf5', hair: '#1e293b', hatStyle: 'beanie' },
        { coat: '#b45309', coatDark: '#78350f', hat: '#175436', scarf: '#be123c', hair: '#3b2419', hatStyle: 'cap' },
        { coat: '#6d28d9', coatDark: '#4c1d95', hat: '#be123c', scarf: '#fde68a', hair: '#1f2937', hatStyle: 'beanie' },
        { coat: '#0f766e', coatDark: '#115e59', hat: '#991b35', scarf: '#f5e6c4', hair: '#573624', hatStyle: 'earmuff' },
        { coat: '#be123c', coatDark: '#881337', hat: '#0f766e', scarf: '#fef3c7', hair: '#1e293b', hatStyle: 'cap' },
        { coat: '#334155', coatDark: '#1e293b', hat: '#d4a84f', scarf: '#991b35', hair: '#3b2419', hatStyle: 'beanie' }
    ];

    function hashName(str, fallbackIdx) {
        if (!str) return fallbackIdx % OUTFITS.length;
        var h = 0;
        for (var i = 0; i < str.length; i++) {
            h = ((h << 5) - h + str.charCodeAt(i)) | 0;
        }
        return Math.abs(h) % OUTFITS.length;
    }

    // Build pixelated 10x10 offscreen canvas cache for real profile photos
    var PORTRAIT_RES = 10;
    var photoCache = {};

    function loadPixelPortrait(url) {
        if (!url || photoCache[url]) return;
        var entry = { ready: false, canvas: null };
        photoCache[url] = entry;
        var img = new Image();
        img.onload = function () {
            var sw = img.naturalWidth || img.width;
            var sh = img.naturalHeight || img.height;
            if (!sw || !sh) return;
            var side = Math.min(sw, sh);
            var sx = Math.floor((sw - side) / 2);
            var sy = Math.floor((sh - side) / 2);
            var off = document.createElement('canvas');
            off.width = PORTRAIT_RES;
            off.height = PORTRAIT_RES;
            var octx = off.getContext('2d');
            octx.imageSmoothingEnabled = true;
            octx.imageSmoothingQuality = 'medium';
            octx.drawImage(img, sx, sy, side, side, 0, 0, PORTRAIT_RES, PORTRAIT_RES);
            entry.canvas = off;
            entry.ready = true;
        };
        img.src = url;
    }

    var members = rawCrew.map(function (c, i) {
        var name = (c && typeof c.name === 'string') ? c.name.trim() : '';
        var photo = (c && typeof c.photo === 'string') ? c.photo.trim() : '';
        if (photo) loadPixelPortrait(photo);
        return {
            name: name,
            photo: photo,
            outfit: OUTFITS[hashName(name, i)]
        };
    });

    function isGameScreen() {
        if (document.querySelector('nav[data-game-collapsed]')) return true;
        var path = window.location.pathname || '';
        if (path.indexOf('/game/') === 0 && path !== '/game/' && path.indexOf('/game/ranking') !== 0) {
            return true;
        }
        return false;
    }

    var SPRITE_BASE_HEAD = [
        '....HHHH....',
        '...HHHHHH...',
        '..WWWWWWWW..',
        '..KKKKKKKK..',
        '..KSSSSSSK..',
        '..KSEESESK..',
        '..KSRSSRSK..',
        '...SSSSSS...'
    ];

    var SPRITE_BODIES = {
        idle: [
            '...FFFFFF...',
            '..GCCCCCCGG.',
            '..CCCCCCCC..',
            '..CDDDDDDC..',
            '..CDDDDDDC..',
            '...BB..BB...',
            '...BB..BB...',
            '............'
        ],
        walk1: [
            '...FFFFFF...',
            '..GCCCCCCGG.',
            '..CCCCCCCC..',
            '..CDDDDDDC..',
            '..CDDDDDDC..',
            '..BB....BB..',
            '..BB........',
            '............'
        ],
        walk2: [
            '...FFFFFF...',
            '..GCCCCCCGG.',
            '..CCCCCCCC..',
            '..CDDDDDDC..',
            '..CDDDDDDC..',
            '...BB..BB...',
            '.......BB...',
            '............'
        ],
        scoop: [
            '............',
            '...FFFFFF...',
            '..CCCCCCCC..',
            '..CDDDDDDC..',
            '.G.CDDDDC.G.',
            '..GG....GG..',
            '...BB..BB...',
            '............'
        ],
        throwPose: [
            '...FFFFFF...',
            '..CCCCCCCCGG',
            '.GCCCCCCCC..',
            '..CDDDDDDC..',
            '..CDDDDDDC..',
            '..BB...BB...',
            '..BB........',
            '............'
        ],
        cheer: [
            '.G.FFFFFF.G.',
            '..GCCCCCCGG.',
            '...CCCCCC...',
            '..CDDDDDDC..',
            '..CDDDDDDC..',
            '...BB..BB...',
            '............',
            '............'
        ],
        hit: [
            '...FFFFFF...',
            '.G.CCCCCC.G.',
            '..CCCCCCCC..',
            '..CDDDDDDC..',
            '..CDDDDDDC..',
            '..BB....BB..',
            '............',
            '............'
        ]
    };

    var PINE_SPRITE = [
        '....WW....',
        '...WGGW...',
        '...GGGG...',
        '..WGGGGW..',
        '..GGGGGG..',
        '.WGGGGGGW.',
        '.GGGGGGGG.',
        'WGGGGGGGGW',
        'GGGGGGGGGG',
        '.DDDDDDDD.',
        '....TT....',
        '....TT....',
        '...TTTT...'
    ];

    function clamp(v, lo, hi) {
        return v < lo ? lo : (v > hi ? hi : v);
    }

    function lerp(a, b, t) {
        return a + (b - a) * clamp(t, 0, 1);
    }

    function drawPixel(ctx, x, y, w, h, color, P, dpr) {
        ctx.fillStyle = color;
        ctx.fillRect(
            Math.round(x * P * dpr),
            Math.round(y * P * dpr),
            Math.round(w * P * dpr),
            Math.round(h * P * dpr)
        );
    }

    function drawMatrix(ctx, rows, gx, gy, palette, flipX, P, dpr) {
        var h = rows.length;
        var w = rows[0].length;
        for (var r = 0; r < h; r++) {
            var row = rows[r];
            for (var c = 0; c < w; c++) {
                var ch = row.charAt(c);
                if (ch === '.') continue;
                var col = palette[ch];
                if (!col) continue;
                var px = flipX ? (gx + (w - 1 - c)) : (gx + c);
                drawPixel(ctx, px, gy + r, 1, 1, col, P, dpr);
            }
        }
    }

    function drawPineTree(ctx, gx, gy, P, dpr) {
        drawMatrix(ctx, PINE_SPRITE, gx, gy, {
            W: '#f8fafc',
            G: '#1e6b45',
            D: '#13422b',
            T: '#78350f'
        }, false, P, dpr);
    }

    function drawSnowBall(ctx, cx, cy, radius, P, dpr) {
        var r = Math.round(radius);
        if (r <= 0) return;
        for (var dy = -r; dy <= r; dy++) {
            for (var dx = -r; dx <= r; dx++) {
                var dist2 = dx * dx + dy * dy;
                if (dist2 <= r * r + 0.35) {
                    var color = '#ffffff';
                    if (dy > r * 0.45 || dx > r * 0.45) color = '#cbd5e1';
                    else if (dy > 0 || dx > r * 0.15) color = '#e2e8f0';
                    drawPixel(ctx, cx + dx, cy + dy, 1, 1, color, P, dpr);
                }
            }
        }
    }

    function drawMember(ctx, member, gx, gy, pose, flipX, P, dpr, canvasCssW) {
        var o = member.outfit;
        var bobY = 0;
        if (pose === 'walk1') bobY = -1;
        else if (pose === 'scoop') bobY = 1;
        else if (pose === 'cheer') bobY = -2;

        var bodyRows = SPRITE_BODIES[pose] || SPRITE_BODIES.idle;
        var palette = {
            H: o.hat,
            W: '#ffffff',
            K: o.hair,
            S: '#fcd9b6',
            E: '#1e293b',
            R: '#f472b6',
            F: o.scarf,
            C: o.coat,
            D: o.coatDark,
            G: '#fcfaf5',
            B: '#334155'
        };

        var cachedPhoto = member.photo ? photoCache[member.photo] : null;
        var topY = gy + bobY;

        if (cachedPhoto && cachedPhoto.ready && cachedPhoto.canvas) {
            // Crisp 10x10 pixelated real profile photo framed inside a 12x12 white pixel border
            drawPixel(ctx, gx, gy - 3 + bobY, 12, 12, '#ffffff', P, dpr);
            drawPixel(ctx, gx, gy - 3 + bobY, 12, 1, o.hat, P, dpr);
            ctx.save();
            ctx.imageSmoothingEnabled = false;
            ctx.drawImage(
                cachedPhoto.canvas,
                0, 0, PORTRAIT_RES, PORTRAIT_RES,
                Math.round((gx + 1) * P * dpr),
                Math.round((gy - 2 + bobY) * P * dpr),
                Math.round(PORTRAIT_RES * P * dpr),
                Math.round(PORTRAIT_RES * P * dpr)
            );
            ctx.restore();
            topY = gy - 3 + bobY;
        } else {
            var headRows = SPRITE_BASE_HEAD.slice();
            if (o.hatStyle === 'beanie') {
                headRows[0] = '.....WW.....';
            } else if (o.hatStyle === 'earmuff') {
                headRows[0] = '....HHHH....';
                headRows[1] = '...HKKKKH...';
                headRows[4] = '.HKSSSSSSKH.';
                headRows[5] = '.HKSEESESKH.';
            } else if (o.hatStyle === 'cap') {
                headRows[2] = '..HHHHHHHH..';
            }
            drawMatrix(ctx, headRows, gx, gy + bobY, palette, flipX, P, dpr);
        }

        drawMatrix(ctx, bodyRows, gx, gy + 8 + bobY, palette, flipX, P, dpr);

        if (member.name) {
            ctx.save();
            ctx.font = '700 ' + Math.round(10 * dpr) + 'px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
            var textW = ctx.measureText(member.name).width / dpr;
            var padX = 5;
            var boxW = Math.min(textW + padX * 2, canvasCssW - 8);
            var boxH = 14;
            var centerX = (gx + 6) * P;
            var boxX = clamp(centerX - boxW / 2, 4, canvasCssW - boxW - 4);
            var boxY = Math.max(2, topY * P - 17);

            ctx.fillStyle = 'rgba(252, 250, 245, 0.94)';
            ctx.fillRect(Math.round(boxX * dpr), Math.round(boxY * dpr), Math.round(boxW * dpr), Math.round(boxH * dpr));
            ctx.strokeStyle = 'rgba(148, 163, 184, 0.7)';
            ctx.lineWidth = Math.max(1, Math.round(dpr));
            ctx.strokeRect(Math.round(boxX * dpr) + 0.5, Math.round(boxY * dpr) + 0.5, Math.round(boxW * dpr) - 1, Math.round(boxH * dpr) - 1);

            ctx.fillStyle = '#334155';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText(member.name, Math.round((boxX + boxW / 2) * dpr), Math.round((boxY + boxH / 2 + 0.5) * dpr), Math.round((boxW - 4) * dpr));
            ctx.restore();
        }
    }

    function drawSnowGround(ctx, gw, groundY, gh, P, dpr) {
        for (var x = 0; x < gw; x += 2) {
            var wave = Math.round(Math.sin(x * 0.14) * 1.1);
            var sy = groundY + wave;
            drawPixel(ctx, x, sy, 2, 1, '#cbd5e1', P, dpr);
            drawPixel(ctx, x, sy + 1, 2, 2, '#f1f5f9', P, dpr);
            drawPixel(ctx, x, sy + 3, 2, Math.max(1, gh - sy - 3), '#ffffff', P, dpr);
        }
    }

    function drawSnowFort(ctx, gx, groundY, P, dpr) {
        drawPixel(ctx, gx - 4, groundY - 1, 9, 2, '#e2e8f0', P, dpr);
        drawPixel(ctx, gx - 3, groundY - 3, 7, 2, '#ffffff', P, dpr);
        drawPixel(ctx, gx - 2, groundY - 4, 4, 1, '#ffffff', P, dpr);
        drawPixel(ctx, gx - 3, groundY - 2, 2, 1, '#cbd5e1', P, dpr);
        drawPixel(ctx, gx + 1, groundY - 1, 3, 1, '#cbd5e1', P, dpr);
    }

    function drawSnowman(ctx, cx, groundY, stage, decoProgress, P, dpr) {
        if (stage <= 0) {
            drawPixel(ctx, cx - 3, groundY - 1, 6, 1, '#e2e8f0', P, dpr);
            return;
        }
        drawSnowBall(ctx, cx, groundY - 4, 4, P, dpr);
        if (stage < 2) return;

        drawSnowBall(ctx, cx, groundY - 10, 3, P, dpr);
        drawPixel(ctx, cx, groundY - 11, 1, 1, '#1e293b', P, dpr);
        drawPixel(ctx, cx, groundY - 9, 1, 1, '#1e293b', P, dpr);
        if (stage < 3) return;

        drawSnowBall(ctx, cx, groundY - 15, 2.4, P, dpr);
        if (decoProgress > 0.2) {
            drawPixel(ctx, cx - 1, groundY - 16, 1, 1, '#1e293b', P, dpr);
            drawPixel(ctx, cx + 1, groundY - 16, 1, 1, '#1e293b', P, dpr);
            drawPixel(ctx, cx, groundY - 15, 2, 1, '#f97316', P, dpr);
        }
        if (decoProgress > 0.5) {
            drawPixel(ctx, cx - 2, groundY - 13, 5, 1, '#991b35', P, dpr);
            drawPixel(ctx, cx + 2, groundY - 12, 1, 2, '#991b35', P, dpr);
            drawPixel(ctx, cx - 5, groundY - 11, 2, 1, '#78350f', P, dpr);
            drawPixel(ctx, cx - 6, groundY - 12, 1, 1, '#78350f', P, dpr);
            drawPixel(ctx, cx + 4, groundY - 11, 2, 1, '#78350f', P, dpr);
            drawPixel(ctx, cx + 6, groundY - 12, 1, 1, '#78350f', P, dpr);
        }
        if (decoProgress > 0.8) {
            drawPixel(ctx, cx - 3, groundY - 18, 7, 1, '#1e293b', P, dpr);
            drawPixel(ctx, cx - 2, groundY - 19, 5, 1, '#d4a84f', P, dpr);
            drawPixel(ctx, cx - 2, groundY - 21, 5, 2, '#1e293b', P, dpr);
        }
    }

    function drawSparkle(ctx, gx, gy, frame, color, P, dpr) {
        if (frame % 2 === 0) {
            drawPixel(ctx, gx, gy - 1, 1, 3, color, P, dpr);
            drawPixel(ctx, gx - 1, gy, 3, 1, color, P, dpr);
        } else {
            drawPixel(ctx, gx - 1, gy - 1, 1, 1, color, P, dpr);
            drawPixel(ctx, gx + 1, gy - 1, 1, 1, color, P, dpr);
            drawPixel(ctx, gx - 1, gy + 1, 1, 1, color, P, dpr);
            drawPixel(ctx, gx + 1, gy + 1, 1, 1, color, P, dpr);
        }
    }

    function drawImpactPoof(ctx, gx, gy, age, P, dpr) {
        var r = age * 7;
        var dirs = [
            [-1, -1], [1, -1], [-1.3, 0.2], [1.3, 0.2], [0, -1.4], [-0.5, 0.7], [0.5, 0.7]
        ];
        for (var i = 0; i < dirs.length; i++) {
            var px = Math.round(gx + dirs[i][0] * r);
            var py = Math.round(gy + dirs[i][1] * r + age * age * 4);
            drawPixel(ctx, px, py, 1, 1, i % 2 === 0 ? '#ffffff' : '#bae6fd', P, dpr);
        }
    }

    var VOLLEYS = [
        { from: 0, to: 2, start: 0.04, dur: 0.16 },
        { from: 3, to: 1, start: 0.14, dur: 0.16 },
        { from: 1, to: 3, start: 0.30, dur: 0.16 },
        { from: 2, to: 0, start: 0.40, dur: 0.16 },
        { from: 0, to: 3, start: 0.56, dur: 0.16 },
        { from: 2, to: 1, start: 0.62, dur: 0.16 },
        { from: 1, to: 2, start: 0.78, dur: 0.16 },
        { from: 3, to: 0, start: 0.84, dur: 0.16 }
    ];

    function renderStage(stage, elapsedSec) {
        var el = stage.el;
        var canvas = stage.canvas;
        var rect = el.getBoundingClientRect();
        var W = Math.floor(rect.width);
        var H = Math.floor(rect.height);
        if (W < 40 || H < 40) return;

        var dpr = Math.min(window.devicePixelRatio || 1, 2);
        var targetW = Math.round(W * dpr);
        var targetH = Math.round(H * dpr);
        if (canvas.width !== targetW || canvas.height !== targetH) {
            canvas.width = targetW;
            canvas.height = targetH;
        }

        var ctx = canvas.getContext('2d');
        ctx.imageSmoothingEnabled = false;
        ctx.clearRect(0, 0, targetW, targetH);

        var P = (W < 180 || H < 90) ? 2 : 3;
        var gw = Math.floor(W / P);
        var gh = Math.floor(H / P);
        var groundY = gh - 5;
        var cx = Math.floor(gw / 2);

        if (gw >= 48) {
            drawPineTree(ctx, 3, groundY - 13, P, dpr);
            if (gw >= 72) {
                drawPineTree(ctx, gw - 13, groundY - 13, P, dpr);
            }
        }
        drawSnowGround(ctx, gw, groundY, gh, P, dpr);

        var mode = stage.mode || 'both';
        var t;
        if (reducedMotion) {
            t = mode === 'snowball' ? 14.0 : 9.0;
        } else if (mode === 'snowman') {
            t = elapsedSec % SINGLE_CYCLE_SEC; // stays within 0..12s (snowman build + celebrate + reset)
            if (t >= 10.5) t = 22.5 + (t - 10.5); // smooth reset phase
        } else if (mode === 'snowball') {
            t = 10.5 + (elapsedSec % SINGLE_CYCLE_SEC); // 10.5..22.5s (snowball fight loop)
        } else {
            t = elapsedSec % FULL_CYCLE_SEC;
        }

        var stepFrame = Math.floor(t * 6) % 2;

        if (gw < 64) {
            renderCompactStage(ctx, stage, gw, groundY, cx, t, stepFrame, P, dpr, W, mode);
            return;
        }

        var maxCrew = gw >= 115 ? 4 : 2;
        var actorCount = Math.min(maxCrew, members.length);
        var actors = [];
        for (var i = 0; i < actorCount; i++) {
            actors.push(members[(stage.offset + i) % members.length]);
        }

        var leftHome = Math.max(8, Math.floor(gw * 0.22) - 6);
        var rightHome = Math.min(gw - 20, Math.floor(gw * 0.78) - 6);
        var leftOuter = Math.max(3, leftHome - 15);
        var rightOuter = Math.min(gw - 15, rightHome + 15);
        var leftBuildX = cx - 18;
        var rightBuildX = cx + 6;

        for (var s = 0; s < 7; s++) {
            var sx = Math.floor((s * 29 + elapsedSec * 5) % gw);
            var sy = Math.floor((s * 17 + elapsedSec * 9) % (groundY - 2));
            drawPixel(ctx, sx, sy, 1, 1, 'rgba(255,255,255,0.75)', P, dpr);
        }

        if (t < 10.5) {
            var smStage = 0;
            var deco = 0;
            if (t >= 2.8) smStage = 1;
            if (t >= 5.2) smStage = 2;
            if (t >= 7.0) {
                smStage = 3;
                deco = clamp((t - 7.0) / 1.4, 0, 1);
            }
            drawSnowman(ctx, cx, groundY, smStage, deco, P, dpr);

            if (t < 2.8) {
                var p1 = t / 2.8;
                var bx1 = Math.round(lerp(leftHome + 10, cx, p1));
                var br1 = 1.5 + p1 * 2.5;
                drawSnowBall(ctx, bx1, groundY - Math.round(br1), br1, P, dpr);
            } else if (t >= 2.8 && t < 5.2) {
                var p2 = (t - 2.8) / 2.4;
                var bx2 = Math.round(lerp(rightHome - 2, cx, p2));
                var br2 = 1.5 + p2 * 1.5;
                drawSnowBall(ctx, bx2, groundY - Math.round(br2) - Math.round(p2 * 6), br2, P, dpr);
            } else if (t >= 5.2 && t < 7.0) {
                var p3 = (t - 5.2) / 1.8;
                var bx3 = Math.round(lerp(leftBuildX + 10, cx, p3));
                drawSnowBall(ctx, bx3, groundY - 4 - Math.round(p3 * 11), 2.2, P, dpr);
            }

            if (t >= 8.2) {
                var sf = Math.floor(t * 4);
                drawSparkle(ctx, cx - 10, groundY - 22, sf, '#d4a84f', P, dpr);
                drawSparkle(ctx, cx + 10, groundY - 20, sf + 1, '#38bdf8', P, dpr);
            }

            var a0x, a0pose = 'idle';
            if (t < 2.8) {
                a0x = lerp(leftHome, cx - 14, t / 2.8);
                a0pose = stepFrame ? 'walk1' : 'walk2';
            } else if (t < 5.2) {
                a0x = leftBuildX;
                a0pose = stepFrame ? 'scoop' : 'idle';
            } else if (t < 7.0) {
                a0x = lerp(leftBuildX, cx - 13, (t - 5.2) / 1.8);
                a0pose = stepFrame ? 'walk1' : 'walk2';
            } else if (t < 8.4) {
                a0x = leftBuildX;
                a0pose = 'idle';
            } else {
                a0x = leftBuildX;
                a0pose = (Math.floor(t * 5) % 2 === 0) ? 'cheer' : 'idle';
            }
            drawMember(ctx, actors[0], Math.round(a0x), groundY - 15, a0pose, false, P, dpr, W);

            if (actors.length >= 2) {
                var a1x, a1pose = 'idle';
                if (t < 2.8) {
                    a1x = rightBuildX;
                    a1pose = stepFrame ? 'idle' : 'cheer';
                } else if (t < 5.2) {
                    a1x = lerp(rightHome, cx + 3, (t - 2.8) / 2.4);
                    a1pose = stepFrame ? 'walk1' : 'walk2';
                } else if (t < 8.4) {
                    a1x = rightBuildX;
                    a1pose = stepFrame ? 'scoop' : 'idle';
                } else {
                    a1x = rightBuildX;
                    a1pose = (Math.floor((t + 0.2) * 5) % 2 === 0) ? 'cheer' : 'idle';
                }
                drawMember(ctx, actors[1], Math.round(a1x), groundY - 15, a1pose, true, P, dpr, W);
            }

            if (actors.length >= 4) {
                var cheerRest = t >= 8.4 && (Math.floor(t * 4) % 2 === 0);
                drawMember(ctx, actors[2], leftOuter, groundY - 15, cheerRest ? 'cheer' : (stepFrame ? 'walk1' : 'idle'), false, P, dpr, W);
                drawMember(ctx, actors[3], rightOuter, groundY - 15, cheerRest ? 'cheer' : (stepFrame ? 'walk2' : 'idle'), true, P, dpr, W);
            }
        } else if (t < 22.5) {
            var ft = (t - 10.5) / 12.0;
            if (mode === 'both') {
                drawSnowman(ctx, cx, groundY, 3, 1, P, dpr);
            }
            drawSnowFort(ctx, leftHome + 11, groundY, P, dpr);
            drawSnowFort(ctx, rightHome + 1, groundY, P, dpr);

            var slots = actors.length >= 4
                ? [
                    { x: leftHome - 4, flip: false, team: 'L' },
                    { x: leftOuter, flip: false, team: 'L' },
                    { x: rightHome + 2, flip: true, team: 'R' },
                    { x: rightOuter, flip: true, team: 'R' }
                ]
                : [
                    { x: leftHome - 2, flip: false, team: 'L' },
                    { x: rightHome + 2, flip: true, team: 'R' }
                ];

            var poses = slots.map(function () { return 'idle'; });
            var hitMarks = [];

            for (var v = 0; v < VOLLEYS.length; v++) {
                var vol = VOLLEYS[v];
                var fromIdx = vol.from % slots.length;
                var toIdx = vol.to % slots.length;
                if (slots[fromIdx].team === slots[toIdx].team) {
                    toIdx = (fromIdx + 1) % slots.length;
                }
                var dt = ft - vol.start;
                if (dt >= -0.05 && dt < 0) {
                    poses[fromIdx] = 'scoop';
                } else if (dt >= 0 && dt < 0.04) {
                    poses[fromIdx] = 'throwPose';
                }
                if (dt >= 0 && dt <= vol.dur) {
                    var prog = dt / vol.dur;
                    var sx0 = slots[fromIdx].x + (slots[fromIdx].flip ? 1 : 10);
                    var sx1 = slots[toIdx].x + 6;
                    var bx = lerp(sx0, sx1, prog);
                    var arcH = Math.min(18, Math.max(9, Math.abs(sx1 - sx0) * 0.25));
                    var by = (groundY - 10) - Math.sin(prog * Math.PI) * arcH;
                    var prevP = Math.max(0, prog - 0.12);
                    var tx = lerp(sx0, sx1, prevP);
                    var ty = (groundY - 10) - Math.sin(prevP * Math.PI) * arcH;
                    drawPixel(ctx, Math.round(tx), Math.round(ty), 1, 1, 'rgba(255,255,255,0.75)', P, dpr);
                    drawSnowBall(ctx, Math.round(bx), Math.round(by), 1.4, P, dpr);
                } else if (dt > vol.dur && dt <= vol.dur + 0.08) {
                    var age = (dt - vol.dur) / 0.08;
                    poses[toIdx] = 'hit';
                    hitMarks.push({ x: slots[toIdx].x + 6, y: groundY - 11, age: age });
                }
            }

            for (var m = 0; m < slots.length; m++) {
                var bob = poses[m] === 'idle' && ((Math.floor(t * 3) + m) % 2 === 0) ? 'walk1' : poses[m];
                drawMember(ctx, actors[m], slots[m].x, groundY - 15, bob, slots[m].flip, P, dpr, W);
            }
            for (var h = 0; h < hitMarks.length; h++) {
                drawImpactPoof(ctx, hitMarks[h].x, hitMarks[h].y, hitMarks[h].age, P, dpr);
                drawSparkle(ctx, hitMarks[h].x, hitMarks[h].y - 8, Math.floor(t * 8), '#38bdf8', P, dpr);
            }
        } else {
            var rt = (t - 22.5) / 1.5;
            var smFade = rt < 0.4 ? 2 : (rt < 0.75 ? 1 : 0);
            drawSnowman(ctx, cx, groundY, smFade, 0, P, dpr);
            drawMember(ctx, actors[0], leftHome, groundY - 15, 'cheer', false, P, dpr, W);
            if (actors.length >= 2) {
                drawMember(ctx, actors[1], rightHome, groundY - 15, 'cheer', true, P, dpr, W);
            }
            for (var f = 0; f < 16; f++) {
                var fx = Math.floor((f * 13 + rt * 45) % gw);
                var fy = Math.floor((f * 9 + rt * 20) % groundY);
                drawPixel(ctx, fx, fy, 1, 1, '#ffffff', P, dpr);
            }
        }
    }

    function renderCompactStage(ctx, stage, gw, groundY, cx, t, stepFrame, P, dpr, W, mode) {
        var actorA = members[stage.offset % members.length];
        var actorB = members[(stage.offset + 1) % members.length];
        var isRightGutter = stage.side === 'right';
        var smX = isRightGutter ? Math.max(8, gw - 12) : Math.min(gw - 9, 10);
        var kidX = isRightGutter ? Math.max(4, smX - 18) : Math.min(gw - 15, smX + 8);
        var flipKid = !isRightGutter;

        if (mode === 'snowman' || (mode === 'both' && t < 10.5)) {
            var buildStage = t < 3 ? 1 : (t < 6 ? 2 : (t < 22 ? 3 : 1));
            var deco = t >= 6 ? 1 : 0;
            drawSnowman(ctx, smX, groundY, buildStage, deco, P, dpr);
            var pose = t < 7.5 ? (stepFrame ? 'scoop' : 'walk1') : (stepFrame ? 'cheer' : 'idle');
            drawMember(ctx, actorA, kidX, groundY - 15, pose, flipKid, P, dpr, W);
        } else {
            drawSnowFort(ctx, isRightGutter ? gw - 7 : 6, groundY, P, dpr);
            var ft = (t - 10.5) % 3.0;
            var pose2 = ft < 0.7 ? 'scoop' : (ft < 1.1 ? 'throwPose' : 'idle');
            drawMember(ctx, actorB, kidX, groundY - 15, pose2, !flipKid, P, dpr, W);
            if (ft >= 0.9 && ft <= 2.3) {
                var p = (ft - 0.9) / 1.4;
                var startX = kidX + (flipKid ? 10 : 1);
                var endX = isRightGutter ? 2 : gw - 3;
                var bx = lerp(startX, endX, p);
                var by = (groundY - 10) - Math.sin(p * Math.PI) * 10;
                drawSnowBall(ctx, Math.round(bx), Math.round(by), 1.4, P, dpr);
            }
        }
    }

    var inlineStages = [];
    var stages = [];
    var gutters = { left: null, right: null };
    var bottomStage = null;

    function createStage(el, offset, side, mode) {
        var canvas = el.querySelector('.wt-pixel-canvas');
        if (!canvas) {
            canvas = document.createElement('canvas');
            canvas.className = 'wt-pixel-canvas';
            canvas.setAttribute('aria-hidden', 'true');
            el.appendChild(canvas);
        }
        var stage = { el: el, canvas: canvas, offset: offset, side: side || 'center', mode: mode || 'both', visible: false };
        stages.push(stage);
        return stage;
    }

    function ensureAmbientContainers() {
        if (isGameScreen()) return;
        var main = document.querySelector('main');
        if (!main) return;

        if (!gutters.left) {
            var gl = document.createElement('div');
            gl.id = 'wt-gutter-left';
            gl.className = 'wt-pixel-stage wt-pixel-gutter';
            gl.setAttribute('aria-hidden', 'true');
            document.body.appendChild(gl);
            gutters.left = createStage(gl, 0, 'left', 'snowman');
        }
        if (!gutters.right) {
            var gr = document.createElement('div');
            gr.id = 'wt-gutter-right';
            gr.className = 'wt-pixel-stage wt-pixel-gutter';
            gr.setAttribute('aria-hidden', 'true');
            document.body.appendChild(gr);
            gutters.right = createStage(gr, 2, 'right', 'snowball');
        }
        if (!bottomStage) {
            var bm = document.createElement('div');
            bm.id = 'wt-bottom-stage';
            bm.className = 'wt-pixel-stage wt-pixel-bottom hidden';
            bm.setAttribute('aria-hidden', 'true');
            main.appendChild(bm);
            bottomStage = createStage(bm, 0, 'bottom', 'both');
        }
    }

    function isAncestorHidden(el) {
        var cur = el;
        while (cur && cur !== document.body) {
            if (cur.classList && cur.classList.contains('hidden')) return true;
            var st = window.getComputedStyle(cur);
            if (st.display === 'none' || st.visibility === 'hidden') return true;
            cur = cur.parentElement;
        }
        return false;
    }

    function findContentBounds(main) {
        var vw = window.innerWidth;
        var minLeft = vw;
        var maxRight = 0;
        var maxBottom = 0;
        var found = false;

        var children = main.children;
        for (var i = 0; i < children.length; i++) {
            var child = children[i];
            if (child.id === 'wt-bottom-stage') continue;
            var style = window.getComputedStyle(child);
            if (style.display === 'none' || style.visibility === 'hidden') continue;
            var r = child.getBoundingClientRect();
            if (r.width === 0 && r.height === 0) continue;

            found = true;
            if (r.bottom > maxBottom) maxBottom = r.bottom;

            if (r.width >= vw - 40 && child.firstElementChild) {
                var inner = child.firstElementChild.getBoundingClientRect();
                if (inner.width > 0 && inner.width < vw - 160) {
                    if (inner.left < minLeft) minLeft = inner.left;
                    if (inner.right > maxRight) maxRight = inner.right;
                    continue;
                }
            }
            if (r.left < minLeft) minLeft = r.left;
            if (r.right > maxRight) maxRight = r.right;
        }

        if (!found) {
            var navInner = document.querySelector('#site-nav > div');
            var fallbackRect = navInner ? navInner.getBoundingClientRect() : { left: 0, right: vw, bottom: 0 };
            return { left: fallbackRect.left, right: fallbackRect.right, contentBottom: fallbackRect.bottom };
        }

        if (maxRight - minLeft >= vw - 40) {
            var navWrap = document.querySelector('#site-nav > div');
            if (navWrap) {
                var nr = navWrap.getBoundingClientRect();
                minLeft = nr.left;
                maxRight = nr.right;
            }
        }
        return { left: minLeft, right: maxRight, contentBottom: maxBottom };
    }

    function layoutAmbientSpaces() {
        var vw = window.innerWidth;
        var vh = window.innerHeight;

        if (isGameScreen()) {
            for (var i = 0; i < stages.length; i++) stages[i].visible = false;
            if (gutters.left) gutters.left.el.style.display = 'none';
            if (gutters.right) gutters.right.el.style.display = 'none';
            if (bottomStage) bottomStage.el.classList.add('hidden');
            return;
        }

        // Step 1: Allow at most ONE visible inline empty-state scene per page
        var activeInlineStage = null;
        var inlineInViewport = false;
        for (var k = 0; k < inlineStages.length; k++) {
            var st = inlineStages[k];
            if (isAncestorHidden(st.el.parentElement)) {
                st.visible = false;
                continue;
            }
            if (!activeInlineStage) {
                if (st.el.style.display === 'none') st.el.style.display = '';
                var sr = st.el.getBoundingClientRect();
                st.visible = sr.bottom > 0 && sr.top < vh && sr.width > 0;
                activeInlineStage = st;
                inlineInViewport = st.visible;
            } else {
                if (st.el.style.display !== 'none') st.el.style.display = 'none';
                st.visible = false;
            }
        }

        var main = document.querySelector('main');
        if (!main) return;

        var bounds = findContentBounds(main);
        var mainRect = main.getBoundingClientRect();
        var footer = document.querySelector('footer');
        var footerRect = footer ? footer.getBoundingClientRect() : null;
        var banner = document.querySelector('.wt-banner');
        var nav = document.getElementById('site-nav');
        var topGuard = Math.max(
            nav ? nav.getBoundingClientRect().bottom : 0,
            banner ? banner.getBoundingClientRect().bottom : 0
        ) + 8;

        // Step 2: Bottom empty space stage (only when no inline empty-state scene is active)
        var bottomActive = false;
        if (bottomStage) {
            var gap = mainRect.bottom - bounds.contentBottom;
            if (!activeInlineStage && gap >= 108) {
                var targetH = clamp(Math.floor(gap - 14), 96, 146) + 'px';
                if (bottomStage.el.style.height !== targetH) {
                    bottomStage.el.style.height = targetH;
                }
                if (bottomStage.el.classList.contains('hidden')) {
                    bottomStage.el.classList.remove('hidden');
                }
                var br = bottomStage.el.getBoundingClientRect();
                bottomStage.visible = br.bottom > 0 && br.top < vh;
                bottomActive = true;
            } else {
                if (!bottomStage.el.classList.contains('hidden')) {
                    bottomStage.el.classList.add('hidden');
                }
                bottomStage.visible = false;
            }
        }

        // Step 3: Desktop side gutters — suppressed if inline/bottom stage is visible so no duplicate scene shows;
        // when shown, left runs snowman-building ONLY and right runs snowball-fight ONLY.
        var suppressGutters = inlineInViewport || bottomActive;
        var bottomLimit = footerRect ? Math.min(vh, footerRect.top) - 6 : vh - 8;
        var fab = document.getElementById('assistant-fab-container');
        var fabRect = (fab && fab.offsetParent !== null) ? fab.getBoundingClientRect() : null;

        var leftWidth = Math.floor(bounds.left - 10);
        var rightWidth = Math.floor(vw - bounds.right - 10);

        var leftFits = !suppressGutters && vw > 1200 && leftWidth >= 84 && (bottomLimit - topGuard) >= 96;
        var rightBottom = bottomLimit;
        if (fabRect && fabRect.left >= bounds.right - 20) {
            rightBottom = Math.min(rightBottom, fabRect.top - 10);
        }
        var rightFits = !suppressGutters && vw > 1200 && rightWidth >= 84 && (rightBottom - topGuard) >= 96;

        if (gutters.left) {
            if (leftFits) {
                var lh = Math.min(160, bottomLimit - topGuard);
                var lw = Math.min(leftWidth, 280);
                gutters.left.mode = rightFits ? 'snowman' : 'both';
                gutters.left.offset = 0;
                gutters.left.el.style.display = 'block';
                gutters.left.el.style.left = Math.max(4, Math.floor((leftWidth - lw) / 2) + 4) + 'px';
                gutters.left.el.style.top = Math.floor(bottomLimit - lh) + 'px';
                gutters.left.el.style.width = lw + 'px';
                gutters.left.el.style.height = lh + 'px';
                gutters.left.visible = true;
            } else {
                gutters.left.el.style.display = 'none';
                gutters.left.visible = false;
            }
        }

        if (gutters.right) {
            if (rightFits) {
                var rh = Math.min(160, rightBottom - topGuard);
                var rw = Math.min(rightWidth, 280);
                gutters.right.mode = leftFits ? 'snowball' : 'both';
                gutters.right.offset = leftFits ? (members.length >= 4 ? 2 : 0) : 0;
                gutters.right.el.style.display = 'block';
                gutters.right.el.style.left = Math.floor(bounds.right + 6 + (rightWidth - rw) / 2) + 'px';
                gutters.right.el.style.top = Math.floor(rightBottom - rh) + 'px';
                gutters.right.el.style.width = rw + 'px';
                gutters.right.el.style.height = rh + 'px';
                gutters.right.visible = true;
            } else {
                gutters.right.el.style.display = 'none';
                gutters.right.visible = false;
            }
        }
    }

    var startTime = performance.now();
    var lastDraw = 0;
    var rafId = null;

    function tick(now) {
        rafId = null;
        if (document.hidden) return;
        if (now - lastDraw >= FRAME_MS) {
            lastDraw = now;
            var elapsed = (now - startTime) / 1000;
            for (var i = 0; i < stages.length; i++) {
                if (stages[i].visible) {
                    renderStage(stages[i], elapsed);
                }
            }
        }
        if (!reducedMotion) {
            rafId = requestAnimationFrame(tick);
        }
    }

    function drawStatic() {
        for (var i = 0; i < stages.length; i++) {
            if (stages[i].visible) {
                renderStage(stages[i], 9.0);
            }
        }
    }

    function init() {
        var inlineEls = document.querySelectorAll('.wt-snowman[data-wt-scene="empty"]');
        for (var i = 0; i < inlineEls.length; i++) {
            var st = createStage(inlineEls[i], 0, 'center', 'both');
            inlineStages.push(st);
        }

        ensureAmbientContainers();
        layoutAmbientSpaces();

        var layoutQueued = false;
        function queueLayout() {
            if (layoutQueued) return;
            layoutQueued = true;
            requestAnimationFrame(function () {
                layoutQueued = false;
                layoutAmbientSpaces();
                if (reducedMotion) drawStatic();
            });
        }

        window.addEventListener('resize', queueLayout, { passive: true });
        window.addEventListener('scroll', queueLayout, { passive: true });
        document.addEventListener('visibilitychange', function () {
            if (!document.hidden && !reducedMotion && !rafId) {
                rafId = requestAnimationFrame(tick);
            }
        });

        var main = document.querySelector('main');
        if (main && 'MutationObserver' in window) {
            var mo = new MutationObserver(function (mutations) {
                for (var j = 0; j < mutations.length; j++) {
                    var target = mutations[j].target;
                    if (target && target.id !== 'wt-bottom-stage' && !(target.classList && target.classList.contains('wt-snowman'))) {
                        queueLayout();
                        return;
                    }
                }
            });
            mo.observe(main, { attributes: true, attributeFilter: ['class', 'style'], subtree: true });
        }

        if (reducedMotion) {
            drawStatic();
        } else {
            rafId = requestAnimationFrame(tick);
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
