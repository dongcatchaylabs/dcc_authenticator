"""Vector icons, brand mark, and issuer badges rendered via QPainter."""
import colorsys
import math
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import (
    QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
)


def _new_pixmap(size: int, height: int | None = None, scale: int = 2) -> tuple[QPixmap, QPainter]:
    h = height if height is not None else size
    pm = QPixmap(size * scale, h * scale)
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(float(scale))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    return pm, p


def _make_icon(size: int, draw_fn) -> QIcon:
    icon = QIcon()
    for s in (size, size * 2):
        pm, p = _new_pixmap(size, size, scale=max(1, s // size))
        draw_fn(p, float(size))
        p.end()
        icon.addPixmap(pm)
    return icon


def dcc_mark_pixmap(size: int, with_wordmark: bool = False, dark_mode: bool = True) -> QPixmap:
    """Draw the dcc emblem (broken ring + cobalt keyhole), optionally with 'dcc' text."""
    total_h = int(round(size * 1.36)) if with_wordmark else size
    pm, p = _new_pixmap(size, total_h, scale=2)

    ring_col = QColor("#F3F4F6") if dark_mode else QColor("#141619")
    key_col = QColor("#2563EB")

    ring_box = float(size)
    cx = ring_box / 2.0
    cy = ring_box * 0.45 if with_wordmark else ring_box / 2.0
    outer_r = ring_box * 0.42
    stroke_w = max(2.0, ring_box * 0.13)
    arc_r = outer_r - stroke_w / 2.0

    # Outer broken ring: flat cap at 12 o'clock (90 deg), sweeping CCW ~315 deg
    pen = QPen(ring_col, stroke_w, Qt.SolidLine, Qt.FlatCap)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    rect = QRectF(cx - arc_r, cy - arc_r, arc_r * 2.0, arc_r * 2.0)
    p.drawArc(rect, 90 * 16, 312 * 16)

    # Keyhole in cobalt blue (#2563EB)
    p.setPen(Qt.NoPen)
    p.setBrush(key_col)
    head_r = ring_box * 0.105
    head_cy = cy - ring_box * 0.06
    p.drawEllipse(QPointF(cx, head_cy), head_r, head_r)

    top_w = head_r * 0.68
    bot_w = head_r * 1.02
    trap_top = head_cy + head_r * 0.35
    trap_bot = cy + ring_box * 0.18
    p.drawPolygon(QPolygonF([
        QPointF(cx - top_w, trap_top),
        QPointF(cx + top_w, trap_top),
        QPointF(cx + bot_w, trap_bot),
        QPointF(cx - bot_w, trap_bot),
    ]))

    if with_wordmark:
        f = QFont("Segoe UI")
        f.setPixelSize(max(10, int(round(size * 0.25))))
        f.setBold(True)
        p.setFont(f)
        p.setPen(ring_col)
        text_rect = QRectF(0, ring_box * 0.94, ring_box, total_h - ring_box * 0.94)
        p.drawText(text_rect, Qt.AlignHCenter | Qt.AlignTop, "dcc")

    p.end()
    return pm


# ---------------- Issuer Badges ----------------

def _monogram_colors(text: str) -> tuple[int, int, int]:
    h = sum(ord(c) for c in (text or "?")) % 360
    r, g, b = colorsys.hsv_to_rgb(h / 360.0, 0.55, 0.55)
    return int(r * 255), int(g * 255), int(b * 255)


def _draw_github(p: QPainter, s: float):
    # Dark rounded badge so the white Octocat silhouette stays crisp on dark and light cards
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#24292F"))
    p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.22, s * 0.22)
    p.setBrush(QColor("#FFFFFF"))
    path = QPainterPath()
    cx = s * 0.5
    # Octocat-inspired smooth head + ears + shoulders + subtle tail
    path.moveTo(cx - s * 0.16, s * 0.78)
    path.lineTo(cx - s * 0.16, s * 0.67)
    # Tail curl
    path.cubicTo(cx - s * 0.26, s * 0.70, cx - s * 0.28, s * 0.62, cx - s * 0.31, s * 0.60)
    # Left cheek -> left ear
    path.cubicTo(cx - s * 0.27, s * 0.56, cx - s * 0.30, s * 0.44, cx - s * 0.26, s * 0.35)
    path.cubicTo(cx - s * 0.28, s * 0.28, cx - s * 0.26, s * 0.21, cx - s * 0.24, s * 0.20)
    path.cubicTo(cx - s * 0.18, s * 0.20, cx - s * 0.12, s * 0.24, cx - s * 0.10, s * 0.27)
    # Top of head
    path.cubicTo(cx - s * 0.04, s * 0.25, cx + s * 0.04, s * 0.25, cx + s * 0.10, s * 0.27)
    # Right ear -> right cheek
    path.cubicTo(cx + s * 0.12, s * 0.24, cx + s * 0.18, s * 0.20, cx + s * 0.24, s * 0.20)
    path.cubicTo(cx + s * 0.26, s * 0.21, cx + s * 0.28, s * 0.28, cx + s * 0.26, s * 0.35)
    path.cubicTo(cx + s * 0.30, s * 0.44, cx + s * 0.27, s * 0.56, cx + s * 0.16, s * 0.63)
    path.lineTo(cx + s * 0.16, s * 0.78)
    path.closeSubpath()
    p.drawPath(path)


def _draw_google(p: QPainter, s: float):
    # White circular disc with subtle border for light mode + 4-color G inside
    p.setPen(QPen(QColor("#E2E5EA"), 0.8))
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QRectF(2, 2, s - 4, s - 4))
    cx, cy = s / 2.0, s / 2.0
    r = s * 0.23
    w = s * 0.115
    rect = QRectF(cx - r, cy - r, r * 2, r * 2)
    segments = [
        (42, 113, "#EA4335"),    # red top
        (155, 55, "#FBBC05"),    # yellow left
        (210, 108, "#34A853"),   # green bottom
        (318, 48, "#4285F4"),    # blue right
    ]
    for start, span, col in segments:
        pen = QPen(QColor(col), w, Qt.SolidLine, Qt.FlatCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawArc(rect, start * 16, span * 16)
    # Horizontal bar of G
    p.setPen(QPen(QColor("#4285F4"), w, Qt.SolidLine, Qt.FlatCap))
    p.drawLine(QPointF(cx, cy), QPointF(cx + r + w * 0.25, cy))


def _draw_microsoft(p: QPainter, s: float):
    pad = s * 0.16
    gap = s * 0.06
    q = (s - 2 * pad - gap) / 2.0
    colors = [
        (0, 0, "#F25022"),
        (1, 0, "#7FBA00"),
        (0, 1, "#00A4EF"),
        (1, 1, "#FFB900"),
    ]
    p.setPen(Qt.NoPen)
    for gx, gy, col in colors:
        p.setBrush(QColor(col))
        x = pad + gx * (q + gap)
        y = pad + gy * (q + gap)
        p.drawRect(QRectF(x, y, q, q))


def _draw_aws(p: QPainter, s: float):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#232F3E"))
    p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.22, s * 0.22)
    f = QFont("Segoe UI")
    f.setPixelSize(max(9, int(round(s * 0.28))))
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(QRectF(0, s * 0.12, s, s * 0.52), Qt.AlignCenter, "aws")
    # Orange smile arc
    pen = QPen(QColor("#FF9900"), max(1.6, s * 0.065), Qt.SolidLine, Qt.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawArc(QRectF(s * 0.2, s * 0.48, s * 0.6, s * 0.26), 205 * 16, 130 * 16)
    # Arrow tip
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#FF9900"))
    ax, ay = s * 0.78, s * 0.65
    p.drawPolygon(QPolygonF([
        QPointF(ax + s * 0.06, ay - s * 0.02),
        QPointF(ax - s * 0.05, ay - s * 0.07),
        QPointF(ax - s * 0.02, ay + s * 0.06),
    ]))


def _draw_apple(p: QPainter, s: float):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#1F2329"))
    p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.22, s * 0.22)
    p.setBrush(QColor("#F3F4F6"))
    cx, cy = s * 0.5, s * 0.56
    p.drawEllipse(QPointF(cx, cy), s * 0.24, s * 0.23)
    # Leaf
    p.drawEllipse(QPointF(cx + s * 0.05, s * 0.25), s * 0.07, s * 0.04)
    # Bite
    p.setBrush(QColor("#1F2329"))
    p.drawEllipse(QPointF(cx + s * 0.23, cy - s * 0.03), s * 0.1, s * 0.1)


def _draw_discord(p: QPainter, s: float):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#5865F2"))
    p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.22, s * 0.22)
    p.setBrush(QColor("#FFFFFF"))
    p.drawRoundedRect(QRectF(s * 0.22, s * 0.3, s * 0.56, s * 0.38), s * 0.14, s * 0.14)
    p.setBrush(QColor("#5865F2"))
    p.drawEllipse(QPointF(s * 0.39, s * 0.49), s * 0.065, s * 0.075)
    p.drawEllipse(QPointF(s * 0.61, s * 0.49), s * 0.065, s * 0.075)


def _draw_gitlab(p: QPainter, s: float):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#2A233A"))
    p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.22, s * 0.22)
    cx = s / 2.0
    p.setBrush(QColor("#E24329"))
    p.drawPolygon(QPolygonF([
        QPointF(cx, s * 0.78),
        QPointF(s * 0.24, s * 0.42),
        QPointF(s * 0.33, s * 0.22),
        QPointF(s * 0.42, s * 0.42),
        QPointF(s * 0.58, s * 0.42),
        QPointF(s * 0.67, s * 0.22),
        QPointF(s * 0.76, s * 0.42),
    ]))


def _draw_cloudflare(p: QPainter, s: float):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#24292F"))
    p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.22, s * 0.22)
    p.setBrush(QColor("#F38020"))
    p.drawEllipse(QPointF(s * 0.46, s * 0.52), s * 0.19, s * 0.17)
    p.drawEllipse(QPointF(s * 0.63, s * 0.58), s * 0.13, s * 0.12)
    p.drawRoundedRect(QRectF(s * 0.23, s * 0.53, s * 0.54, s * 0.18), s * 0.09, s * 0.09)


def _draw_bitwarden(p: QPainter, s: float):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#175DDC"))
    p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.22, s * 0.22)
    p.setBrush(QColor("#FFFFFF"))
    p.drawPolygon(QPolygonF([
        QPointF(s * 0.28, s * 0.26),
        QPointF(s * 0.72, s * 0.26),
        QPointF(s * 0.72, s * 0.55),
        QPointF(s * 0.5, s * 0.76),
        QPointF(s * 0.28, s * 0.55),
    ]))


def _draw_steam(p: QPainter, s: float):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#171A21"))
    p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.22, s * 0.22)
    p.setPen(QPen(QColor("#FFFFFF"), max(2.0, s * 0.09), Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(s * 0.34, s * 0.64), QPointF(s * 0.62, s * 0.38))
    p.setBrush(QColor("#FFFFFF"))
    p.setPen(Qt.NoPen)
    p.drawEllipse(QPointF(s * 0.62, s * 0.38), s * 0.14, s * 0.14)
    p.drawEllipse(QPointF(s * 0.34, s * 0.64), s * 0.1, s * 0.1)


def _draw_dropbox(p: QPainter, s: float):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#1B2432"))
    p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.22, s * 0.22)
    p.setBrush(QColor("#0061FF"))
    cx, cy = s * 0.5, s * 0.46
    for dx, dy in ((-0.16, -0.11), (0.16, -0.11), (-0.16, 0.11), (0.16, 0.11)):
        px, py = cx + dx * s, cy + dy * s
        p.drawPolygon(QPolygonF([
            QPointF(px, py - s * 0.09),
            QPointF(px + s * 0.15, py),
            QPointF(px, py + s * 0.09),
            QPointF(px - s * 0.15, py),
        ]))


def _draw_slack(p: QPainter, s: float):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#231D29"))
    p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.22, s * 0.22)
    colors = ["#36C5F0", "#2EB67D", "#E01E5A", "#ECB22E"]
    rects = [
        QRectF(s * 0.24, s * 0.42, s * 0.22, s * 0.08),
        QRectF(s * 0.52, s * 0.24, s * 0.08, s * 0.22),
        QRectF(s * 0.4, s * 0.52, s * 0.08, s * 0.22),
        QRectF(s * 0.52, s * 0.5, s * 0.22, s * 0.08),
    ]
    for rect, col in zip(rects, colors):
        p.setBrush(QColor(col))
        p.drawRoundedRect(rect, s * 0.04, s * 0.04)


_BRAND_PAINTERS = {
    "github": _draw_github,
    "google": _draw_google,
    "gmail": _draw_google,
    "microsoft": _draw_microsoft,
    "azure": _draw_microsoft,
    "outlook": _draw_microsoft,
    "aws": _draw_aws,
    "amazon": _draw_aws,
    "apple": _draw_apple,
    "icloud": _draw_apple,
    "discord": _draw_discord,
    "gitlab": _draw_gitlab,
    "cloudflare": _draw_cloudflare,
    "bitwarden": _draw_bitwarden,
    "steam": _draw_steam,
    "dropbox": _draw_dropbox,
    "slack": _draw_slack,
}


def issuer_badge_pixmap(issuer: str, label: str, size: int = 36) -> QPixmap:
    """Return a crisp 36x36 brand vector badge or deterministic monogram."""
    pm, p = _new_pixmap(size, size, scale=2)
    s = float(size)
    key = (issuer or label or "").strip().lower()
    drawn = False
    for brand, fn in _BRAND_PAINTERS.items():
        if brand in key:
            fn(p, s)
            drawn = True
            break

    if not drawn:
        src = (issuer or label or "?").strip()
        words = [w for w in src.split() if w]
        txt = "".join(w[0] for w in words[:2]).upper() if words else "?"
        r, g, b = _monogram_colors(src)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(r, g, b))
        p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.24, s * 0.24)
        f = QFont("Segoe UI")
        f.setPixelSize(max(11, int(round(s * 0.38))))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(QRectF(0, 0, s, s), Qt.AlignCenter, txt[:2])

    p.end()
    return pm


# ---------------- UI Vector Icons ----------------

def icon_search(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: float):
        pen = QPen(QColor(color), 1.6, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        r = s * 0.28
        cx, cy = s * 0.42, s * 0.42
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.drawLine(QPointF(cx + r * 0.72, cy + r * 0.72), QPointF(s * 0.82, s * 0.82))
    return _make_icon(size, _draw)


def icon_settings(color: str, size: int = 18) -> QIcon:
    def _draw(p: QPainter, s: float):
        cx, cy = s / 2.0, s / 2.0
        col = QColor(color)
        pen = QPen(col, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        # 8-tooth gear path
        r_out = s * 0.39
        r_in = s * 0.29
        pts = []
        n = 8
        for i in range(n):
            a0 = (2 * math.pi * i) / n
            da = (2 * math.pi) / (n * 4)
            pts.append(QPointF(cx + r_in * math.cos(a0 - 1.4 * da), cy + r_in * math.sin(a0 - 1.4 * da)))
            pts.append(QPointF(cx + r_out * math.cos(a0 - 0.65 * da), cy + r_out * math.sin(a0 - 0.65 * da)))
            pts.append(QPointF(cx + r_out * math.cos(a0 + 0.65 * da), cy + r_out * math.sin(a0 + 0.65 * da)))
            pts.append(QPointF(cx + r_in * math.cos(a0 + 1.4 * da), cy + r_in * math.sin(a0 + 1.4 * da)))
        p.drawPolygon(QPolygonF(pts))
        p.drawEllipse(QPointF(cx, cy), s * 0.13, s * 0.13)
    return _make_icon(size, _draw)


def icon_info(color: str, size: int = 18) -> QIcon:
    def _draw(p: QPainter, s: float):
        cx, cy = s / 2.0, s / 2.0
        col = QColor(color)
        p.setPen(QPen(col, 1.5))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(cx, cy), s * 0.37, s * 0.37)
        p.setPen(QPen(col, 1.7, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(cx, cy - s * 0.04), QPointF(cx, cy + s * 0.18))
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawEllipse(QPointF(cx, cy - s * 0.16), 1.1, 1.1)
    return _make_icon(size, _draw)


def icon_lock(color: str, size: int = 18) -> QIcon:
    def _draw(p: QPainter, s: float):
        col = QColor(color)
        pen = QPen(col, 1.55, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        # Body
        p.drawRoundedRect(QRectF(s * 0.24, s * 0.44, s * 0.52, s * 0.36), 2.5, 2.5)
        # Shackle
        path = QPainterPath()
        path.moveTo(s * 0.34, s * 0.44)
        path.lineTo(s * 0.34, s * 0.33)
        path.arcTo(QRectF(s * 0.34, s * 0.18, s * 0.32, s * 0.3), 180, -180)
        path.lineTo(s * 0.66, s * 0.44)
        p.drawPath(path)
    return _make_icon(size, _draw)


def icon_copy(color: str, size: int = 17) -> QIcon:
    def _draw(p: QPainter, s: float):
        col = QColor(color)
        p.setPen(QPen(col, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        # Front rectangle
        p.drawRoundedRect(QRectF(s * 0.2, s * 0.33, s * 0.44, s * 0.48), 2.0, 2.0)
        # Back L-shape
        path = QPainterPath()
        path.moveTo(s * 0.36, s * 0.33)
        path.lineTo(s * 0.36, s * 0.21)
        path.lineTo(s * 0.78, s * 0.21)
        path.lineTo(s * 0.78, s * 0.66)
        path.lineTo(s * 0.64, s * 0.66)
        p.drawPath(path)
    return _make_icon(size, _draw)


def icon_check(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: float):
        p.setPen(QPen(QColor(color), 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(QPolygonF([
            QPointF(s * 0.2, s * 0.53),
            QPointF(s * 0.42, s * 0.74),
            QPointF(s * 0.82, s * 0.3),
        ]))
    return _make_icon(size, _draw)


def icon_pin(color: str, size: int = 17, filled: bool = False) -> QIcon:
    def _draw(p: QPainter, s: float):
        col = QColor(color)
        p.save()
        p.translate(s / 2.0, s / 2.0)
        p.rotate(42.0)
        p.setPen(QPen(col, 1.45, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(col if filled else Qt.NoBrush)
        # Top cap
        p.drawLine(QPointF(-s * 0.16, -s * 0.28), QPointF(s * 0.16, -s * 0.28))
        # Neck + base body
        p.drawPolygon(QPolygonF([
            QPointF(-s * 0.11, -s * 0.28),
            QPointF(s * 0.11, -s * 0.28),
            QPointF(s * 0.12, s * 0.02),
            QPointF(s * 0.2, s * 0.11),
            QPointF(-s * 0.2, s * 0.11),
            QPointF(-s * 0.12, s * 0.02),
        ]))
        # Needle
        p.drawLine(QPointF(0, s * 0.11), QPointF(0, s * 0.34))
        p.restore()
    return _make_icon(size, _draw)


def icon_more(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: float):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        cx = s / 2.0
        for dy in (-0.25, 0.0, 0.25):
            p.drawEllipse(QPointF(cx, s * (0.5 + dy)), 1.35, 1.35)
    return _make_icon(size, _draw)


def icon_close(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: float):
        p.setPen(QPen(QColor(color), 1.65, Qt.SolidLine, Qt.RoundCap))
        m = s * 0.27
        p.drawLine(QPointF(m, m), QPointF(s - m, s - m))
        p.drawLine(QPointF(s - m, m), QPointF(m, s - m))
    return _make_icon(size, _draw)


def icon_eye_off(color: str, size: int = 18) -> QIcon:
    def _draw(p: QPainter, s: float):
        pen = QPen(QColor(color), 1.45, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(s * 0.14, s * 0.5)
        path.quadTo(s * 0.5, s * 0.2, s * 0.86, s * 0.5)
        path.quadTo(s * 0.5, s * 0.8, s * 0.14, s * 0.5)
        p.drawPath(path)
        p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.12, s * 0.12)
        p.drawLine(QPointF(s * 0.2, s * 0.8), QPointF(s * 0.8, s * 0.2))
    return _make_icon(size, _draw)


def icon_qr(color: str, size: int = 44) -> QPixmap:
    """Return a crisp 44x44 QR finder-pattern matrix pixmap."""
    pm, p = _new_pixmap(size, size, scale=2)
    s = float(size)
    col = QColor(color)
    pen = QPen(col, max(1.6, s * 0.055), Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin)

    def _finder(x: float, y: float, w: float):
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(x, y, w, w))
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        in_w = w * 0.42
        off = (w - in_w) / 2.0
        p.drawRect(QRectF(x + off, y + off, in_w, in_w))

    fw = s * 0.34
    m = s * 0.1
    _finder(m, m, fw)
    _finder(s - m - fw, m, fw)
    _finder(m, s - m - fw, fw)

    # Bottom-right data dots
    p.setPen(Qt.NoPen)
    p.setBrush(col)
    dot = s * 0.085
    bx, by = s - m - fw, s - m - fw
    for dx, dy in ((0.0, 0.0), (0.16, 0.0), (0.0, 0.16), (0.24, 0.16), (0.12, 0.25), (0.25, 0.25)):
        p.drawRect(QRectF(bx + dx * s, by + dy * s, dot, dot))

    p.end()
    return pm


def icon_capture(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: float):
        p.setPen(QPen(QColor(color), 1.45, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        # Camera/snipping frame
        p.drawRoundedRect(QRectF(s * 0.15, s * 0.28, s * 0.7, s * 0.5), 2.2, 2.2)
        p.drawEllipse(QPointF(s * 0.5, s * 0.53), s * 0.14, s * 0.14)
        p.drawLine(QPointF(s * 0.36, s * 0.28), QPointF(s * 0.42, s * 0.19))
        p.drawLine(QPointF(s * 0.58, s * 0.19), QPointF(s * 0.64, s * 0.28))
        p.drawLine(QPointF(s * 0.42, s * 0.19), QPointF(s * 0.58, s * 0.19))
    return _make_icon(size, _draw)


def icon_folder(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: float):
        p.setPen(QPen(QColor(color), 1.45, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(s * 0.15, s * 0.26)
        path.lineTo(s * 0.42, s * 0.26)
        path.lineTo(s * 0.50, s * 0.36)
        path.lineTo(s * 0.85, s * 0.36)
        path.lineTo(s * 0.85, s * 0.76)
        path.lineTo(s * 0.15, s * 0.76)
        path.closeSubpath()
        p.drawPath(path)
    return _make_icon(size, _draw)


def icon_camera(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: float):
        p.setPen(QPen(QColor(color), 1.45, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(s * 0.14, s * 0.3, s * 0.48, s * 0.4), 2.0, 2.0)
        p.drawPolygon(QPolygonF([
            QPointF(s * 0.62, s * 0.44),
            QPointF(s * 0.86, s * 0.32),
            QPointF(s * 0.86, s * 0.68),
            QPointF(s * 0.62, s * 0.56),
        ]))
    return _make_icon(size, _draw)
