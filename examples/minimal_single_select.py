from PyQt6.QtWidgets import QApplication

from nikon_browser_qt import NikonBrowserDialog


app = QApplication([])
ctx = NikonBrowserDialog.select_image_context()
if ctx is not None:
    print(ctx.to_dict())
