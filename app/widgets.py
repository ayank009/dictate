"""Custom painted widgets: the round mic button, the floating pill, a toggle."""

from __future__ import annotations

import math

from PySide6.QtCore import Property, QEasingCurve, QPoint, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QMenu, QWidget

from . import theme


def paint_mic(p: QPainter, cx: float, cy: float, h: float, color: QColor) -> None:
    """Draw a mic glyph centred on (cx, cy) with overall height h."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    pen = QPen(color, max(2.0, h * 0.105), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)

    # capsule
    cw, ch = h * 0.34, h * 0.53
    cap = QRectF(cx - cw / 2, cy - h * 0.55, cw, ch)
    p.drawRoundedRect(cap, cw / 2, cw / 2)

    # cradle (bottom U)
    aw = h * 0.66
    cradle = QRectF(cx - aw / 2, cy - h * 0.38, aw, h * 0.56)
    p.drawArc(cradle, int(195 * 16), int(150 * 16))

    # stem + base
    p.drawLine(QPointF(cx, cy + h * 0.18), QPointF(cx, cy + h * 0.42))
    p.drawLine(QPointF(cx - h * 0.28, cy + h * 0.42), QPointF(cx + h * 0.28, cy + h * 0.42))
    p.restore()


class MicButton(QWidget):
    clicked = Signal()

    def __init__(self, diameter: int = 140, parent=None):
        super().__init__(parent)
        self.setFixedSize(diameter, diameter)
        self.setCursor(Qt.PointingHandCursor)
        self._listening = False
        self._hover = False
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)

    def set_listening(self, on: bool) -> None:
        self._listening = on
        if on:
            self._timer.start()
        else:
            self._timer.stop()
            self._phase = 0.0
        self.update()

    def _tick(self) -> None:
        self._phase = (self._phase + 0.085) % (2 * math.pi)
        self.update()

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w = self.width()
        c = QPointF(w / 2, w / 2)
        r = w / 2 - 16

        if self._listening:
            for i in range(3):
                frac = ((self._phase / (2 * math.pi)) + i / 3.0) % 1.0
                alpha = int(110 * (1.0 - frac))
                rad = r + 4 + frac * 14
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(224, 120, 86, alpha), 2))
                p.drawEllipse(c, rad, rad)

        grad = QRadialGradient(c - QPointF(0, r * 0.35), r * 1.6)
        if self._listening:
            grad.setColorAt(0.0, QColor("#f2a27c"))
            grad.setColorAt(1.0, QColor("#c85f3a"))
        elif self._hover:
            grad.setColorAt(0.0, QColor("#2c2c3a"))
            grad.setColorAt(1.0, QColor("#1a1a24"))
        else:
            grad.setColorAt(0.0, QColor("#24242f"))
            grad.setColorAt(1.0, QColor("#14141c"))

        p.setBrush(QBrush(grad))
        p.setPen(QPen(QColor("#2e2e3d") if not self._listening else QColor("#ffb894"), 1))
        p.drawEllipse(c, r, r)

        self._draw_glow(p, c, r)
        paint_mic(p, c.x(), c.y() + r * 0.02, r * 0.92,
                  QColor("#ffffff") if self._listening else QColor("#dcdce8"))

    def _draw_glow(self, p: QPainter, c: QPointF, r: float) -> None:
        if not self._listening:
            return
        g = QRadialGradient(c, r * 1.5)
        g.setColorAt(0.75, QColor(242, 162, 124, 40))
        g.setColorAt(1.0, QColor(242, 162, 124, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(c, r * 1.15, r * 1.15)


class Pill(QWidget):
    """Always-on-top floating mic. Never takes focus — clicking it does not
    move the cursor out of the field you are typing into."""

    clicked = Signal()
    rightClicked = Signal(QPoint)
    moved = Signal()

    def __init__(self, size: int = 62, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._listening = False
        self._phase = 0.0
        self._press_pos: QPoint | None = None
        self._press_win: QPoint | None = None
        self._dragged = False

        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)

    def set_listening(self, on: bool) -> None:
        self._listening = on
        if on:
            self._timer.start()
        else:
            self._timer.stop()
            self._phase = 0.0
        self.update()

    def _tick(self) -> None:
        self._phase = (self._phase + 0.085) % (2 * math.pi)
        self.update()

    # ---------------------------------------------------------------- mouse
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press_pos = e.globalPosition().toPoint()
            self._press_win = self.frameGeometry().topLeft()
            self._dragged = False
        elif e.button() == Qt.RightButton:
            self.rightClicked.emit(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self._press_pos is None:
            return
        delta = e.globalPosition().toPoint() - self._press_pos
        if abs(delta.x()) + abs(delta.y()) > 4:
            self._dragged = True
            self.move(self._press_win + delta)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            if not self._dragged:
                self.clicked.emit()
            else:
                self.moved.emit()
            self._press_pos = None

    # ---------------------------------------------------------------- paint
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w = self.width()
        c = QPointF(w / 2, w / 2)
        r = w / 2 - 5

        if self._listening:
            for i in range(2):
                frac = ((self._phase / (2 * math.pi)) + i / 2.0) % 1.0
                alpha = int(120 * (1.0 - frac))
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(224, 120, 86, alpha), 2))
                p.drawEllipse(c, r + frac * 5, r + frac * 5)

        grad = QRadialGradient(c - QPointF(0, r * 0.35), r * 1.7)
        if self._listening:
            grad.setColorAt(0.0, QColor("#f2a27c"))
            grad.setColorAt(1.0, QColor("#c85f3a"))
        else:
            grad.setColorAt(0.0, QColor("#20202b"))
            grad.setColorAt(1.0, QColor("#111119"))

        p.setBrush(QBrush(grad))
        p.setPen(QPen(QColor("#3a3a4a") if not self._listening else QColor("#ffb894"), 1))
        p.drawEllipse(c, r, r)

        paint_mic(p, c.x(), c.y() + r * 0.02, r * 1.02,
                  QColor("#ffffff") if self._listening else QColor("#cfcfdd"))


class FieldMic(QWidget):
    """Small 'dictate' button that pops next to any editable text box the
    operator clicks. Never takes focus, so the caret stays in the field."""

    clicked = Signal()
    rightClicked = Signal(QPoint)
    closed = Signal()

    W, H = 122, 38

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.W, self.H)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.PointingHandCursor)
        self._listening = False
        self._hover = False
        self._pressed = False
        self._phase = 0.0
        self._pulse = QTimer(self)
        self._pulse.setInterval(40)
        self._pulse.timeout.connect(self._tick)
        self._idle = QTimer(self)
        self._idle.setSingleShot(True)
        self._idle.timeout.connect(self._idle_timeout)

    def set_listening(self, on: bool) -> None:
        on = bool(on)
        if on == self._listening:
            return
        self._listening = on
        if on:
            self._idle.stop()
            self._pulse.start()
        else:
            self._pulse.stop()
            self._phase = 0.0
            if self.isVisible():
                self._idle.start(4500)
        self.update()

    def _tick(self) -> None:
        self._phase = (self._phase + 0.12) % (2 * math.pi)
        self.update()

    def _idle_timeout(self) -> None:
        if not self._listening:
            self.hide()

    def show_at(self, click_x: int, click_y: int, listening: bool = False) -> None:
        screen = QGuiApplication.screenAt(QPoint(int(click_x), int(click_y))) or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        x = int(click_x) + 16
        y = int(click_y) + 20
        if x + self.W > g.left() + g.width() - 4:
            x = int(click_x) - self.W - 10
        if y + self.H > g.top() + g.height() - 4:
            y = int(click_y) - self.H - 8
        x = max(g.left() + 4, min(x, g.left() + g.width() - self.W - 4))
        y = max(g.top() + 4, min(y, g.top() + g.height() - self.H - 4))
        self._idle.stop()
        if bool(listening) != self._listening:
            self.set_listening(listening)
        self.move(x, y)
        self.show()
        self.raise_()
        if not listening:
            self._idle.start(9000)
        self.update()

    def hideEvent(self, e):
        self._idle.stop()
        try:
            self.closed.emit()
        except Exception:
            pass
        super().hideEvent(e)

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._pressed = True
            self.update()
        elif e.button() == Qt.RightButton:
            self.rightClicked.emit(e.globalPosition().toPoint())

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            was = self._pressed
            self._pressed = False
            self.update()
            if was and self.rect().contains(e.position().toPoint()):
                self.clicked.emit()


    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(0.5, 0.5, self.W - 1, self.H - 1)
        rad = r.height() / 2
        if self._listening:
            glow = 0.5 + 0.5 * math.sin(self._phase)
            p.setPen(QPen(QColor(242, 162, 124, int(70 + 90 * glow)), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(1.5, 1.5, -1.5, -1.5), rad - 1.5, rad - 1.5)
        grad = QLinearGradient(0, 0, 0, self.H)
        if self._listening:
            grad.setColorAt(0.0, QColor("#f2a27c"))
            grad.setColorAt(1.0, QColor("#c85f3a"))
        elif self._hover or self._pressed:
            grad.setColorAt(0.0, QColor("#2c2c3a"))
            grad.setColorAt(1.0, QColor("#1a1a24"))
        else:
            grad.setColorAt(0.0, QColor("#24242f"))
            grad.setColorAt(1.0, QColor("#14141c"))
        p.setPen(QPen(QColor("#ffb894") if self._listening else QColor("#3a3a4a"), 1))
        p.setBrush(QBrush(grad))
        p.drawRoundedRect(r, rad, rad)
        paint_mic(p, 23, self.H / 2 + 0.5, 17,
                  QColor("#ffffff") if self._listening else QColor("#dcdce8"))
        p.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
        p.setPen(QColor("#ffffff") if self._listening else QColor("#dcdce8"))
        p.drawText(QRectF(40, 0, self.W - 62, self.H), int(Qt.AlignVCenter | Qt.AlignLeft),
                   "listening" if self._listening else "dictate")
        if self._listening:
            a = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(self._phase))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, int(a * 255)))
            p.drawEllipse(QPointF(self.W - 13, self.H / 2), 3.2, 3.2)


class ToggleSwitch(QWidget):
    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setFixedSize(44, 24)
        self.setCursor(Qt.PointingHandCursor)
        self._checked = checked
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, on: bool, emit: bool = False) -> None:
        if on == self._checked:
            return
        self._checked = on
        if emit:
            self.toggled.emit(on)
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def get_knob(self) -> float:
        return self._pos

    def set_knob(self, v: float) -> None:
        self._pos = v
        self.update()

    knob = Property(float, get_knob, set_knob)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.setChecked(not self._checked, emit=True)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(Qt.NoPen)
        if self._checked:
            p.setBrush(QColor(theme.ACCENT))
        else:
            p.setBrush(QColor("#24242f"))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)

        d = self.height() - 6
        x = 3 + self._pos * (self.width() - d - 6)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(x, 3, d, d))
