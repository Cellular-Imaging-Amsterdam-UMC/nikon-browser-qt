from PyQt6.QtWidgets import QApplication

from nikon_browser_qt import NikonBrowserDialog


app = QApplication([])
contexts = NikonBrowserDialog.select_image_contexts()
for ctx in contexts:
    print(ctx.to_dict())
