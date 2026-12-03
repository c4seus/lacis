from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible, QAccessibleActionInterface, QAccessibleInterface
from PySide6.QtWidgets import QAbstractButton, QWidget


def is_interactive(widget: QWidget) -> bool:
    accepts_tab_focus = bool(widget.focusPolicy() & Qt.FocusPolicy.TabFocus)
    takes_focus_itself = accepts_tab_focus and widget.focusProxy() is None

    return takes_focus_itself or isinstance(widget, QAbstractButton)


def accessible_name(widget: QWidget) -> str:
    interface = QAccessible.queryAccessibleInterface(widget)

    return interface.text(QAccessible.Text.Name).strip() if interface is not None else ""


def widgets_in(window: QWidget) -> list[QWidget]:
    return [window, *window.findChildren(QWidget)]


def interactive_widgets_without_accessible_name(window: QWidget) -> list[QWidget]:
    return [
        widget
        for widget in widgets_in(window)
        if widget.isVisibleTo(window) and is_interactive(widget) and not accessible_name(widget)
    ]


def is_reachable_with_tab(widget: QWidget, window: QWidget) -> bool:
    return (
        bool(widget.focusPolicy() & Qt.FocusPolicy.TabFocus)
        and widget.isEnabled()
        and widget.isVisibleTo(window)
        and widget.focusProxy() is None
    )


def tab_order(window: QWidget) -> list[QWidget]:
    order: list[QWidget] = []
    widget = window.nextInFocusChain()

    while widget is not None and widget is not window:
        if is_reachable_with_tab(widget, window):
            order.append(widget)
        widget = widget.nextInFocusChain()

    return order


def interface_of(widget: QWidget) -> QAccessibleInterface:
    interface = QAccessible.queryAccessibleInterface(widget)
    assert interface is not None

    return interface


def text_of(widget: QWidget, text: QAccessible.Text) -> str:
    return interface_of(widget).text(text)


def press(widget: QWidget) -> None:
    actions = interface_of(widget).actionInterface()
    assert actions is not None
    actions.doAction(QAccessibleActionInterface.pressAction())
