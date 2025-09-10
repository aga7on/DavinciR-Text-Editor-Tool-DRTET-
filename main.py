import sys
from PyQt6.QtWidgets import QApplication, QMessageBox
import logging

# Импортируем наши модули
import editor_gui
import text_analyzer

def setup_logger():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[logging.StreamHandler(sys.stdout)]
    )
    logging.getLogger('PyQt6').setLevel(logging.WARNING)
    logging.getLogger('DaVinciResolveScript').setLevel(logging.WARNING)

def main():
    setup_logger()
    app = QApplication(sys.argv)
    
    window = editor_gui.AutoTranscriberApp()
    window.show()
    sys.exit(app.exec())

if __name__ == '__main__':
    main()