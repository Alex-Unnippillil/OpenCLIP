"""Native Game Clip Master desktop."""


def launch(home):
    from PySide6.QtWidgets import QApplication

    from .main import Window

    app = QApplication.instance() or QApplication([])
    app.setApplicationName("Game Clip Master")
    window = Window(home)
    window.show()
    app.exec()
