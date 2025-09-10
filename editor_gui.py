import sys
import os
import re
import logging
import platform
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QPushButton, QTextEdit, QFileDialog,
                             QLabel, QSizePolicy, QMessageBox, QComboBox, QMenuBar,
                             QMenu, QLineEdit, QDialog, QDialogButtonBox, QCheckBox,
                             QSlider, QSpinBox)
from PyQt6.QtGui import QFont, QTextCharFormat, QColor, QTextCursor, QAction, QKeySequence
from PyQt6.QtCore import Qt, QTimer

import text_analyzer
import timeline_xml_manager
import semantic_analyzer

# Безопасный импорт config_manager
try:
    import config_manager
    CONFIG_AVAILABLE = True
except ImportError as e:
    logging.warning(f"Config manager not available: {e}")
    CONFIG_AVAILABLE = False
    config_manager = None

# --- Логика взаимодействия с Resolve (теперь внутри GUI) ---

def get_resolve_instance():
    """Получает объект Resolve, обрабатывая разные сценарии запуска."""
    try:
        if 'resolve' in globals():
            return globals()['resolve']
        
        if platform.system() == "Windows":
            program_data = os.environ.get("PROGRAMDATA", "C:\\ProgramData")
            script_api_path = os.path.join(program_data, "Blackmagic Design", "DaVinci Resolve", "Support", "Developer", "Scripting", "Modules")
            if script_api_path not in sys.path:
                sys.path.append(script_api_path)
        
        import DaVinciResolveScript as dvr_script
        return dvr_script.scriptapp("Resolve")
    except Exception as e:
        logging.error(f"Критическая ошибка при подключении к Resolve: {e}")
        return None

class SearchDialog(QDialog):
    """Диалог поиска по тексту."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Поиск по тексту")
        self.setModal(True)
        self.resize(400, 150)
        
        layout = QVBoxLayout()
        
        # Поле ввода
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Введите текст для поиска...")
        layout.addWidget(QLabel("Поиск:"))
        layout.addWidget(self.search_input)
        
        # Опции поиска
        self.case_sensitive = QCheckBox("Учитывать регистр")
        self.whole_words = QCheckBox("Только целые слова")
        layout.addWidget(self.case_sensitive)
        layout.addWidget(self.whole_words)
        
        # Кнопки
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        
        self.setLayout(layout)
        self.search_input.setFocus()

class SemanticAnalysisDialog(QDialog):
    """Диалог настроек семантического анализа."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Настройки семантического анализа")
        self.setModal(True)
        self.resize(450, 300)
        
        layout = QVBoxLayout()
        
        # Описание
        description = QLabel(
            "<b>Семантический анализ (экспериментальная функция)</b><br><br>"
            "Использует нейронную сеть для поиска фраз с похожим смыслом, "
            "даже если они сформулированы по-разному.<br><br>"
            "<b>Примеры:</b><br>"
            "• \"Это очень важно\" ≈ \"Данный вопрос крайне значим\"<br>"
            "• \"Пойдем в магазин\" ≈ \"Давайте отправимся за покупками\"<br><br>"
            "<b>Внимание:</b> Первый запуск может занять 2-5 минут для загрузки модели."
        )
        description.setWordWrap(True)
        layout.addWidget(description)
        
        # Настройка порога схожести
        layout.addWidget(QLabel("<b>Порог семантической схожести:</b>"))
        
        # Слайдер для порога
        self.similarity_slider = QSlider(Qt.Orientation.Horizontal)
        self.similarity_slider.setMinimum(70)  # 0.70
        self.similarity_slider.setMaximum(95)  # 0.95
        self.similarity_slider.setValue(85)    # 0.85 по умолчанию
        self.similarity_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.similarity_slider.setTickInterval(5)
        
        # Метка со значением
        self.similarity_label = QLabel("0.85 (рекомендуется)")
        self.similarity_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        # Обновление метки при изменении слайдера
        self.similarity_slider.valueChanged.connect(self.update_similarity_label)
        
        layout.addWidget(self.similarity_slider)
        layout.addWidget(self.similarity_label)
        
        # Пояснения к порогам
        thresholds_info = QLabel(
            "<small>"
            "<b>0.70-0.80:</b> Более свободный поиск (может найти ложные совпадения)<br>"
            "<b>0.80-0.90:</b> Сбалансированный поиск (рекомендуется)<br>"
            "<b>0.90-0.95:</b> Строгий поиск (только очень похожие фразы)"
            "</small>"
        )
        thresholds_info.setWordWrap(True)
        layout.addWidget(thresholds_info)
        
        # Кнопки
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        
        self.setLayout(layout)
    
    def update_similarity_label(self, value):
        """Обновляет метку с текущим значением порога."""
        threshold = value / 100.0
        if threshold < 0.8:
            recommendation = "(свободный поиск)"
        elif threshold <= 0.9:
            recommendation = "(рекомендуется)"
        else:
            recommendation = "(строгий поиск)"
        
        self.similarity_label.setText(f"{threshold:.2f} {recommendation}")
    
    def get_similarity_threshold(self) -> float:
        """Возвращает выбранный порог схожести."""
        return self.similarity_slider.value() / 100.0

# ---- Основной класс приложения ----

class AutoTranscriberApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AutoTranscriber")
        self.resize(1000, 700)

        self.history = History()
        self.text_elements = []
        self.resolve = get_resolve_instance()
        self.timeline_manager = None
        self.current_xml_path = None
        self.marked_words = []  # Список помеченных слов для маркеров
        self.search_results = []  # Результаты поиска
        self.current_search_index = -1  # Текущий результат поиска
        # Инициализируем менеджер конфигурации если доступен
        if CONFIG_AVAILABLE:
            self.config_manager = config_manager.ConfigManager()
        else:
            self.config_manager = None

        self.create_menu_bar()
        self.create_widgets()
        self.create_layout()
        self.create_connections()
        self.apply_style()
        self.update_text_display()

    def create_menu_bar(self):
        """Создает меню бар с файловыми операциями."""
        menubar = self.menuBar()
        
        # Меню "Файл"
        file_menu = menubar.addMenu("Файл")
        
        # Открыть .srt
        open_srt_action = QAction("Открыть .srt", self)
        open_srt_action.setShortcut(QKeySequence("Ctrl+O"))
        open_srt_action.triggered.connect(self.open_srt)
        file_menu.addAction(open_srt_action)
        
        # Открыть XML таймлайн
        open_xml_action = QAction("Открыть XML таймлайн", self)
        open_xml_action.setShortcut(QKeySequence("Ctrl+Shift+O"))
        open_xml_action.triggered.connect(self.open_xml_timeline)
        file_menu.addAction(open_xml_action)
        
        file_menu.addSeparator()
        
        # Экспорт XML+SRT из Resolve
        export_action = QAction("Экспорт XML+SRT из Resolve", self)
        export_action.setShortcut(QKeySequence("Ctrl+E"))
        export_action.triggered.connect(self.export_xml_from_resolve)
        file_menu.addAction(export_action)
        
        file_menu.addSeparator()
        
        # Выход
        exit_action = QAction("Выход", self)
        exit_action.setShortcut(QKeySequence("Ctrl+Q"))
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)
        
        # Меню "Правка"
        edit_menu = menubar.addMenu("Правка")
        
        # Поиск
        search_action = QAction("Поиск", self)
        search_action.setShortcut(QKeySequence("Ctrl+F"))
        search_action.triggered.connect(self.show_search_dialog)
        edit_menu.addAction(search_action)
        
        # Найти далее
        find_next_action = QAction("Найти далее", self)
        find_next_action.setShortcut(QKeySequence("F3"))
        find_next_action.triggered.connect(self.find_next)
        edit_menu.addAction(find_next_action)
        
        edit_menu.addSeparator()
        
        # Отменить/Повторить
        undo_action = QAction("Отменить", self)
        undo_action.setShortcut(QKeySequence("Ctrl+Z"))
        undo_action.triggered.connect(self.undo)
        edit_menu.addAction(undo_action)
        
        redo_action = QAction("Повторить", self)
        redo_action.setShortcut(QKeySequence("Ctrl+Y"))
        redo_action.triggered.connect(self.redo)
        edit_menu.addAction(redo_action)
        
        # Меню "Настройки"
        settings_menu = menubar.addMenu("Настройки")
        
        # Редактирование филлеров
        edit_fillers_action = QAction("Ред. филлерные слова", self)
        edit_fillers_action.triggered.connect(self.edit_fillers_config)
        settings_menu.addAction(edit_fillers_action)
        
        # Редактирование якорей
        edit_anchors_action = QAction("Ред. якорь повторных слов", self)
        edit_anchors_action.triggered.connect(self.edit_anchors_config)
        settings_menu.addAction(edit_anchors_action)
        
        settings_menu.addSeparator()
        
        # Перезагрузка конфигурации
        reload_config_action = QAction("Перезагрузить конфигурацию", self)
        reload_config_action.setShortcut(QKeySequence("F5"))
        reload_config_action.triggered.connect(self.reload_config)
        settings_menu.addAction(reload_config_action)
        
        # Меню "Справка"
        help_menu = menubar.addMenu("Справка")
        
        # Горячие клавиши
        shortcuts_action = QAction("Горячие клавиши", self)
        shortcuts_action.setShortcut(QKeySequence("F1"))
        shortcuts_action.triggered.connect(self.show_shortcuts_help)
        help_menu.addAction(shortcuts_action)
        
        help_menu.addSeparator()
        
        # О программе
        about_action = QAction("О программе", self)
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)

    def create_widgets(self):
        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)

        # Основной текстовый редактор
        self.text_editor = QTextEdit()
        self.text_editor.setReadOnly(True)
        self.text_editor.setFont(QFont("Consolas", 12))
        
        # Кнопки анализа
        self.btn_find_fillers = QPushButton("Найти филлеры")
        self.btn_find_repetitions = QPushButton("Найти повторы")
        self.btn_semantic_analysis = QPushButton("Семантический анализ (β)")
        self.btn_reset = QPushButton("Сбросить всё")
        
        # Проверяем доступность семантического анализа
        if not semantic_analyzer.is_semantic_analysis_available():
            self.btn_semantic_analysis.setEnabled(False)
            self.btn_semantic_analysis.setToolTip("Требуется установка: pip install sentence-transformers torch")
        
        # Выбор целевой аудио дорожки
        self.target_audio_label = QLabel("Целевая аудио дорожка:")
        self.target_audio_combo = QComboBox()
        self.target_audio_combo.addItem("Не выбрана")
        self.target_audio_combo.setEnabled(False)
        self.target_audio_combo.setMinimumWidth(400)

        # Кнопки управления (перемещены)
        self.btn_undo = QPushButton("Отменить")
        self.btn_redo = QPushButton("Повторить")
        self.btn_apply_changes = QPushButton("Применить изменения")
        self.btn_apply_markers = QPushButton("Применить маркеры")
        self.btn_apply_markers.setEnabled(False)

        self.status_bar = self.statusBar()
        self.status_bar.showMessage("Готов к работе")

    def create_layout(self):
        vbox = QVBoxLayout()
        
        # Панель анализа
        hbox_analysis = QHBoxLayout()
        hbox_analysis.addWidget(self.btn_find_fillers)
        hbox_analysis.addWidget(self.btn_find_repetitions)
        hbox_analysis.addWidget(self.btn_semantic_analysis)
        hbox_analysis.addWidget(self.btn_reset)
        hbox_analysis.addStretch(1)
        vbox.addLayout(hbox_analysis)
        
        # Выбор целевой аудио дорожки
        hbox_target_audio = QHBoxLayout()
        hbox_target_audio.addWidget(self.target_audio_label)
        hbox_target_audio.addWidget(self.target_audio_combo)
        hbox_target_audio.addStretch(1)
        vbox.addLayout(hbox_target_audio)
        
        # Основной текстовый редактор
        vbox.addWidget(self.text_editor)
        
        # Нижняя панель с кнопками управления
        bottom_layout = QHBoxLayout()
        
        # Левая часть - Undo/Redo
        left_buttons = QHBoxLayout()
        left_buttons.addWidget(self.btn_undo)
        left_buttons.addWidget(self.btn_redo)
        left_buttons.addStretch(1)
        
        # Правая часть - Применить изменения и маркеры
        right_buttons = QHBoxLayout()
        right_buttons.addStretch(1)
        right_buttons.addWidget(self.btn_apply_markers)
        right_buttons.addWidget(self.btn_apply_changes)
        
        bottom_layout.addLayout(left_buttons)
        bottom_layout.addLayout(right_buttons)
        vbox.addLayout(bottom_layout)

        self.central_widget.setLayout(vbox)

    def create_connections(self):
        self.btn_find_fillers.clicked.connect(self.find_fillers)
        self.btn_find_repetitions.clicked.connect(self.find_repetitions)
        self.btn_semantic_analysis.clicked.connect(self.find_semantic_repetitions)
        self.btn_reset.clicked.connect(self.reset_all)
        self.btn_apply_changes.clicked.connect(self.apply_changes)
        self.btn_apply_markers.clicked.connect(self.apply_markers_to_timeline)
        self.btn_undo.clicked.connect(self.undo)
        self.btn_redo.clicked.connect(self.redo)
        self.target_audio_combo.currentTextChanged.connect(self.on_target_audio_changed)

        # Обработка клавиш и контекстного меню
        self.text_editor.keyPressEvent = self.on_key_press
        self.text_editor.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.text_editor.customContextMenuRequested.connect(self.show_context_menu)

    def apply_style(self):
        style_sheet = """
        QMainWindow { background-color: #2B2B2B; color: #FFFFFF; }
        QPushButton { 
            background-color: #3C3C3C; 
            border-radius: 15px; 
            padding: 8px 16px; 
            color: #FFFFFF; 
            border: 1px solid #555555; 
        }
        QPushButton:hover { background-color: #4A4A4A; }
        QPushButton:pressed { background-color: #2F2F2F; }
        QPushButton:disabled { background-color: #2A2A2A; color: #666666; }
        QTextEdit { 
            background-color: #1E1E1E; 
            color: #FFFFFF; 
            border: 1px solid #555555; 
            border-radius: 8px; 
        }
        QStatusBar { background-color: #3C3C3C; color: #FFFFFF; }
        QMenuBar { background-color: #3C3C3C; color: #FFFFFF; }
        QMenuBar::item { background-color: transparent; padding: 4px 8px; }
        QMenuBar::item:selected { background-color: #4A4A4A; }
        QMenu { background-color: #3C3C3C; color: #FFFFFF; border: 1px solid #555555; }
        QMenu::item:selected { background-color: #4A4A4A; }
        """
        self.setStyleSheet(style_sheet)

    def get_current_timeline(self):
        """Надежно получает текущий таймлайн с детальным логированием."""
        logging.info("Attempting to get current timeline...")
        if not self.resolve:
            logging.error("Resolve instance is not available.")
            return None
        
        project_manager = self.resolve.GetProjectManager()
        if not project_manager:
            logging.error("Failed to get Project Manager. DaVinci Resolve may not be fully loaded.")
            return None
        logging.info("Project Manager obtained successfully.")

        project = project_manager.GetCurrentProject()
        if not project:
            logging.error("No project is currently open in DaVinci Resolve.")
            return None
        logging.info(f"Project '{project.GetName()}' obtained successfully.")

        timeline = project.GetCurrentTimeline()
        if not timeline:
            logging.error("No timeline is active. Please open a timeline in the editor.")
            return None
        logging.info(f"Timeline '{timeline.GetName()}' obtained successfully.")
        
        return timeline

    def get_timeline_info(self):
        timeline = self.get_current_timeline()
        if not timeline:
            return None
        try:
            fps_val = timeline.GetSetting('timelineFrameRate')
            fps_str = str(fps_val)
            if not fps_str or not fps_str.replace('.', '', 1).isdigit():
                fps = 24.0
            else:
                fps = float(fps_str)
            
            start_frame_val = timeline.GetSetting('timelineStartFrame')
            try:
                start_frame = int(start_frame_val)
            except (ValueError, TypeError):
                logging.warning(f"Не удалось получить корректное значение начального кадра таймлайна ('{start_frame_val}'). Используется значение по умолчанию 0.")
                start_frame = 0
                
            return {
                "fps": fps,
                "start_frame": start_frame
            }
        except Exception as e:
            logging.error(f"Error reading timeline settings: {e}")
            return None

    def add_marker(self, time_in_sec):
        timeline = self.get_current_timeline()
        if not timeline:
            return False
        info = self.get_timeline_info()
        if not info:
            logging.error("Failed to get timeline info for marker.")
            return False
        frame = int(time_in_sec * info['fps'])
        result = timeline.AddMarker(frame, "Green", "", "Marker", 0)
        if not result:
            logging.error(f"timeline.AddMarker() returned False for frame {frame}.")
        return result

    def update_text_display(self):
        """Обновляет отображение текста с улучшенным форматированием."""
        cursor = self.text_editor.textCursor()
        cursor_position = cursor.position()  # Сохраняем позицию курсора
        
        cursor.beginEditBlock()
        
        full_text = ' '.join(el.value for el in self.text_elements)
        self.text_editor.setPlainText(full_text)

        # Применяем форматирование по умолчанию (белый цвет) ко всему тексту
        default_format = QTextCharFormat()
        default_format.setForeground(QColor("#FFFFFF"))
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.setCharFormat(default_format)

        # Формат для вырезанного текста
        cut_format = QTextCharFormat()
        cut_format.setForeground(QColor("#808080"))  # Темно-серый текст (как было)
        cut_format.setBackground(QColor("#444400"))  # Темно-желтый фон как обводка
        cut_format.setFontStrikeOut(True)

        # Формат для помеченных слов (маркеры)
        marked_format = QTextCharFormat()
        marked_format.setForeground(QColor("#FFD700"))  # Золотой цвет
        marked_format.setBackground(QColor("#4A4A00"))  # Темно-желтый фон

        current_pos = 0
        for el in self.text_elements:
            word_length = len(el.value)
            
            # Применяем форматирование в зависимости от состояния элемента
            if el.cut:
                cursor.setPosition(current_pos)
                cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, word_length)
                cursor.mergeCharFormat(cut_format)
            elif getattr(el, 'marked_for_timeline', False):
                cursor.setPosition(current_pos)
                cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, word_length)
                cursor.mergeCharFormat(marked_format)
                
            current_pos += word_length + 1
        
        cursor.endEditBlock()
        
        # Восстанавливаем позицию курсора, но не перемещаем к началу
        if cursor_position <= len(full_text):
            cursor.setPosition(cursor_position)
            self.text_editor.setTextCursor(cursor)

    def get_selected_word_indices(self):
        cursor = self.text_editor.textCursor()
        start, end = cursor.selectionStart(), cursor.selectionEnd()
        selected_indices = []
        current_pos = 0
        for i, el in enumerate(self.text_elements):
            word_len = len(el.value)
            if start <= current_pos + word_len and end >= current_pos:
                selected_indices.append(i)
            current_pos += word_len + 1
        return selected_indices

    def apply_action(self, indices, action_type):
        # Сохраняем текущее состояние флагов 'cut' для отмены/повтора
        old_cut_states = {idx: self.text_elements[idx].cut for idx in indices if idx < len(self.text_elements)}
        action = Action(type=action_type, indices=indices.copy(), old_states=old_cut_states)
        self.history.add_action(action)
        
        for idx in indices:
            if idx < len(self.text_elements):
                self.text_elements[idx].cut = (action_type == 'cut') # 'cut' или 'uncut'
        self.update_text_display()

    # ---- Обработчики событий ----
    def open_srt(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "Открыть .srt файл", "", "SRT Files (*.srt)")
        if file_path:
            try:
                parsed_elements = text_analyzer.parse_srt(file_path)
                if not parsed_elements:
                    QMessageBox.warning(self, "Предупреждение", "Не удалось найти текстовые блоки в файле.")
                    return
                self.text_elements = parsed_elements
                
                # Если XML таймлайн уже загружен, синхронизируем с ним
                if self.timeline_manager:
                    self.sync_srt_with_timeline()
                else:
                    self.update_text_display()
                    
                self.status_bar.showMessage(f"Загружено слов: {len(self.text_elements)}")
            except Exception as e:
                QMessageBox.critical(self, "Ошибка", f"Ошибка при чтении файла: {e}")

    def find_fillers(self):
        if not self.text_elements: 
            return
        
        # Загружаем список филлеров из конфигурации или используем по умолчанию
        if self.config_manager:
            filler_list = self.config_manager.load_fillers_config()
        else:
            filler_list = ["ну", "эээ", "типа", "как бы", "короче", "значит", "вот", "это", "там", "блин"]
            
        text_analyzer.find_fillers(self.text_elements, filler_list)
        self.update_text_display()
        self.status_bar.showMessage(f"Найдены и помечены слова-паразиты ({len(filler_list)} слов в списке).")

    def find_repetitions(self):
        if not self.text_elements: 
            return
        
        # Сначала используем оригинальный быстрый алгоритм
        text_analyzer.find_inner_take_repetitions_original(self.text_elements)
        
        # Затем применяем поиск по якорным словам если доступен
        if self.config_manager:
            anchors_config = self.config_manager.load_anchors_config()
            text_analyzer.find_repetitions_by_anchors(self.text_elements, anchors_config)
            message = "Найдены и помечены повторы (с якорными словами)."
        else:
            message = "Найдены и помечены повторы."
        
        self.update_text_display()
        self.status_bar.showMessage(message)

    def find_semantic_repetitions(self):
        """Запускает семантический анализ для поиска повторений."""
        if not self.text_elements:
            return
            
        if not semantic_analyzer.is_semantic_analysis_available():
            QMessageBox.warning(self, "Функция недоступна", 
                              "Для семантического анализа необходимо установить дополнительные библиотеки:\n\n"
                              "pip install sentence-transformers torch numpy\n\n"
                              "Внимание: Загрузка может занять несколько минут при первом запуске!")
            return
        
        # Показываем диалог с настройками
        dialog = SemanticAnalysisDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
            
        similarity_threshold = dialog.get_similarity_threshold()
        
        # Показываем прогресс
        self.status_bar.showMessage("Выполняется семантический анализ... Это может занять время.")
        QApplication.processEvents()  # Обновляем UI
        
        try:
            # Запускаем семантический анализ
            semantic_analyzer.find_semantic_repetitions(self.text_elements, similarity_threshold)
            
            self.update_text_display()
            self.status_bar.showMessage(f"Семантический анализ завершен (порог схожести: {similarity_threshold:.2f}).")
            
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Ошибка семантического анализа: {e}")
            self.status_bar.showMessage("Ошибка семантического анализа.")

    def reset_all(self):
        for el in self.text_elements:
            el.cut = False
            el.is_filler = False
            el.is_repetition = False
            el.marked_for_timeline = False
        
        self.marked_words.clear()
        self.btn_apply_markers.setEnabled(False)
        self.search_results.clear()
        self.current_search_index = -1
        
        self.update_text_display()
        self.status_bar.showMessage("Все пометки сброшены.")

    def show_context_menu(self, position):
        """Показывает контекстное меню для текстового редактора."""
        cursor = self.text_editor.textCursor()
        menu = QMenu(self)
        
        # Стандартные действия редактирования
        if cursor.hasSelection():
            # Копировать
            copy_action = QAction("Копировать", self)
            copy_action.setShortcut(QKeySequence("Ctrl+C"))
            copy_action.triggered.connect(self.text_editor.copy)
            menu.addAction(copy_action)
            
            menu.addSeparator()
            
            # Действие "Пометить для маркера"
            mark_action = QAction("Пометить для маркера", self)
            mark_action.triggered.connect(self.mark_selected_words)
            menu.addAction(mark_action)
        else:
            # Если нет выделения, показываем только общие действия
            select_all_action = QAction("Выделить все", self)
            select_all_action.setShortcut(QKeySequence("Ctrl+A"))
            select_all_action.triggered.connect(self.text_editor.selectAll)
            menu.addAction(select_all_action)
        
        # Показываем меню только если есть действия
        if menu.actions():
            menu.exec(self.text_editor.mapToGlobal(position))

    def mark_selected_words(self):
        """Помечает выделенные слова для создания маркеров."""
        selected_indices = self.get_selected_word_indices()
        if not selected_indices:
            return
            
        # Добавляем в список помеченных слов
        for idx in selected_indices:
            if idx < len(self.text_elements) and idx not in self.marked_words:
                self.marked_words.append(idx)
                self.text_elements[idx].marked_for_timeline = True
        
        # Обновляем отображение
        self.update_text_display()
        
        # Активируем кнопку применения маркеров
        if self.marked_words:
            self.btn_apply_markers.setEnabled(True)
            
        self.status_bar.showMessage(f"Помечено слов для маркеров: {len(self.marked_words)}")

    def apply_markers_to_timeline(self):
        """Применяет маркеры к активному таймлайну в DaVinci Resolve."""
        if not self.marked_words:
            QMessageBox.information(self, "Информация", "Нет помеченных слов для создания маркеров.")
            return
            
        if not self.resolve:
            QMessageBox.critical(self, "Ошибка", "DaVinci Resolve не подключен.")
            return
            
        timeline = self.get_current_timeline()
        if not timeline:
            QMessageBox.critical(self, "Ошибка", "Нет активного таймлайна в DaVinci Resolve.")
            return
            
        try:
            success_count = 0
            for word_idx in self.marked_words:
                if word_idx < len(self.text_elements):
                    element = self.text_elements[word_idx]
                    if self.add_marker(element.start_time):
                        success_count += 1
            
            # Очищаем список помеченных слов
            for idx in self.marked_words:
                if idx < len(self.text_elements):
                    self.text_elements[idx].marked_for_timeline = False
            
            self.marked_words.clear()
            self.btn_apply_markers.setEnabled(False)
            self.update_text_display()
            
            QMessageBox.information(self, "Готово", 
                                  f"Создано маркеров: {success_count} из {len(self.marked_words)}")
            self.status_bar.showMessage(f"Маркеры применены: {success_count}")
            
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Ошибка при создании маркеров: {e}")

    def show_search_dialog(self):
        """Показывает диалог поиска."""
        dialog = SearchDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            search_text = dialog.search_input.text().strip()
            if search_text:
                self.search_in_text(search_text, 
                                  dialog.case_sensitive.isChecked(),
                                  dialog.whole_words.isChecked())

    def search_in_text(self, search_text, case_sensitive=False, whole_words=False):
        """Выполняет поиск в тексте."""
        self.search_results.clear()
        self.current_search_index = -1
        
        if not search_text or not self.text_elements:
            return
            
        # Подготавливаем текст для поиска
        if not case_sensitive:
            search_text = search_text.lower()
            
        # Ищем во всех элементах
        for i, element in enumerate(self.text_elements):
            element_text = element.value
            if not case_sensitive:
                element_text = element_text.lower()
                
            if whole_words:
                # Поиск целых слов
                if re.search(r'\b' + re.escape(search_text) + r'\b', element_text):
                    self.search_results.append(i)
            else:
                # Обычный поиск
                if search_text in element_text:
                    self.search_results.append(i)
        
        if self.search_results:
            self.current_search_index = 0
            self.highlight_search_result()
            self.status_bar.showMessage(f"Найдено: {len(self.search_results)} результатов")
        else:
            self.status_bar.showMessage("Ничего не найдено")

    def find_next(self):
        """Переходит к следующему результату поиска."""
        if not self.search_results:
            return
            
        self.current_search_index = (self.current_search_index + 1) % len(self.search_results)
        self.highlight_search_result()

    def highlight_search_result(self):
        """Подсвечивает текущий результат поиска."""
        if not self.search_results or self.current_search_index < 0:
            return
            
        result_index = self.search_results[self.current_search_index]
        
        # Вычисляем позицию в тексте
        position = 0
        for i in range(result_index):
            position += len(self.text_elements[i].value) + 1
            
        # Выделяем слово
        cursor = self.text_editor.textCursor()
        cursor.setPosition(position)
        cursor.movePosition(QTextCursor.MoveOperation.Right, 
                          QTextCursor.MoveMode.KeepAnchor, 
                          len(self.text_elements[result_index].value))
        self.text_editor.setTextCursor(cursor)
        
        # Прокручиваем к результату
        self.text_editor.ensureCursorVisible()
        
        self.status_bar.showMessage(f"Результат {self.current_search_index + 1} из {len(self.search_results)}")

    def show_shortcuts_help(self):
        """Показывает справку по горячим клавишам."""
        help_text = """
<h2>🎯 Горячие клавиши AutoTranscriber</h2>

<h3>📁 Файловые операции:</h3>
<table>
<tr><td><b>Ctrl+O</b></td><td>Открыть .srt файл</td></tr>
<tr><td><b>Ctrl+Shift+O</b></td><td>Открыть XML таймлайн</td></tr>
<tr><td><b>Ctrl+E</b></td><td>Экспорт XML+SRT из Resolve</td></tr>
<tr><td><b>Ctrl+Q</b></td><td>Выход из программы</td></tr>
</table>

<h3>🔍 Поиск и навигация:</h3>
<table>
<tr><td><b>Ctrl+F</b></td><td>Открыть диалог поиска</td></tr>
<tr><td><b>F3</b></td><td>Найти следующий результат</td></tr>
</table>

<h3>✏️ Редактирование:</h3>
<table>
<tr><td><b>Backspace</b></td><td>Вырезать/восстановить выделенные слова</td></tr>
<tr><td><b>Ctrl+Z</b></td><td>Отменить последнее действие</td></tr>
<tr><td><b>Ctrl+Y</b></td><td>Повторить отмененное действие</td></tr>
</table>

<h3>🎯 Маркеры:</h3>
<table>
<tr><td><b>ПКМ</b></td><td>Контекстное меню → "Пометить для маркера"</td></tr>
</table>

<h3>⚙️ Настройки:</h3>
<table>
<tr><td><b>F5</b></td><td>Перезагрузить конфигурацию</td></tr>
</table>

<h3>ℹ️ Справка:</h3>
<table>
<tr><td><b>F1</b></td><td>Показать эту справку</td></tr>
</table>

<h3>💡 Советы:</h3>
<ul>
<li>Выделите слова мышью и нажмите <b>Backspace</b> для быстрого вырезания</li>
<li>Используйте <b>ПКМ → "Пометить для маркера"</b> для создания меток в таймлайне</li>
<li>Поиск поддерживает регулярные выражения и поиск целых слов</li>
<li>Все изменения можно отменить через <b>Ctrl+Z</b></li>
<li><b>Настройки → Ред. филлерные слова</b> - редактировать список слов-паразитов</li>
<li><b>Настройки → Ред. якорь повторных слов</b> - настроить поиск повторов</li>
<li>После редактирования YAML файлов нажмите <b>F5</b> для применения изменений</li>
</ul>
        """
        
        msg = QMessageBox(self)
        msg.setWindowTitle("Справка - Горячие клавиши")
        msg.setTextFormat(Qt.TextFormat.RichText)
        msg.setText(help_text)
        msg.setStandardButtons(QMessageBox.StandardButton.Ok)
        msg.exec()

    def show_about(self):
        """Показывает информацию о программе."""
        about_text = """
<h2>🎬 AutoTranscriber</h2>
<p><b>Версия:</b> 2.0</p>
<p><b>Описание:</b> Инструмент для автоматического редактирования субтитров и аудио в DaVinci Resolve</p>

<h3>✨ Основные возможности:</h3>
<ul>
<li>🔍 Поиск и удаление слов-паразитов</li>
<li>🔄 Обнаружение и удаление повторений</li>
<li>📝 Редактирование субтитров с предварительным просмотром</li>
<li>🎯 Создание маркеров в таймлайне DaVinci Resolve</li>
<li>📊 Синхронизация с XML таймлайнами</li>
<li>💾 Экспорт отредактированных XML и SRT файлов</li>
</ul>

<h3>🛠️ Технологии:</h3>
<ul>
<li>Python 3.6+</li>
<li>PyQt6 для интерфейса</li>
<li>DaVinci Resolve API</li>
<li>XML/SRT обработка</li>
</ul>

<h3>📞 Поддержка:</h3>
<p>Для получения помощи используйте <b>F1</b> для просмотра горячих клавиш</p>
        """
        
        msg = QMessageBox(self)
        msg.setWindowTitle("О программе AutoTranscriber")
        msg.setTextFormat(Qt.TextFormat.RichText)
        msg.setText(about_text)
        msg.setStandardButtons(QMessageBox.StandardButton.Ok)
        msg.exec()

    def edit_fillers_config(self):
        """Открывает файл конфигурации филлеров для редактирования."""
        if not self.config_manager:
            QMessageBox.warning(self, "Функция недоступна", 
                              "Для редактирования конфигурации необходимо установить PyYAML:\n\n"
                              "pip install PyYAML\n\n"
                              "После установки перезапустите приложение.")
            return
            
        try:
            self.config_manager.open_fillers_config_in_editor()
            QMessageBox.information(self, "Редактирование конфигурации", 
                                  "Файл config_fillers.yaml открыт в системном редакторе.\n\n"
                                  "После редактирования нажмите F5 для перезагрузки конфигурации.")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось открыть файл конфигурации: {e}")

    def edit_anchors_config(self):
        """Открывает файл конфигурации якорных слов для редактирования."""
        if not self.config_manager:
            QMessageBox.warning(self, "Функция недоступна", 
                              "Для редактирования конфигурации необходимо установить PyYAML:\n\n"
                              "pip install PyYAML\n\n"
                              "После установки перезапустите приложение.")
            return
            
        try:
            self.config_manager.open_anchors_config_in_editor()
            QMessageBox.information(self, "Редактирование конфигурации", 
                                  "Файл config_anchors.yaml открыт в системном редакторе.\n\n"
                                  "После редактирования нажмите F5 для перезагрузки конфигурации.")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось открыть файл конфигурации: {e}")

    def reload_config(self):
        """Перезагружает конфигурацию из файлов."""
        if not self.config_manager:
            QMessageBox.warning(self, "Функция недоступна", 
                              "Для работы с конфигурацией необходимо установить PyYAML:\n\n"
                              "pip install PyYAML\n\n"
                              "После установки перезапустите приложение.")
            return
            
        try:
            # Проверяем, что файлы конфигурации валидны
            fillers = self.config_manager.load_fillers_config()
            anchors = self.config_manager.load_anchors_config()
            
            self.status_bar.showMessage(f"Конфигурация перезагружена: {len(fillers)} филлеров, "
                                      f"{len(anchors.get('anchor_words', {}).get('restart_markers', []))} якорей.")
            
            QMessageBox.information(self, "Конфигурация обновлена", 
                                  f"✅ Загружено филлеров: {len(fillers)}\n"
                                  f"✅ Загружено якорных слов: {sum(len(v) for v in anchors.get('anchor_words', {}).values())}\n\n"
                                  "Новые настройки будут применены при следующем поиске.")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка конфигурации", 
                               f"Ошибка при загрузке конфигурации: {e}\n\n"
                               "Проверьте синтаксис YAML файлов.")

    # ---- Новые методы для работы с XML ----
    
    def open_xml_timeline(self):
        """Открывает XML файл таймлайна."""
        file_path, _ = QFileDialog.getOpenFileName(self, "Открыть XML таймлайн", "", "XML Files (*.xml)")
        if file_path:
            try:
                self.timeline_manager = timeline_xml_manager.TimelineXMLManager(file_path)
                self.current_xml_path = file_path
                
                if self.timeline_manager.tree:
                    clips_count = len(self.timeline_manager.clips)
                    self.status_bar.showMessage(f"XML таймлайн загружен: {clips_count} клипов, FPS: {self.timeline_manager.fps}")
                    
                    # Заполняем список доступных аудио дорожек
                    self.populate_audio_tracks_list()
                    
                    # Если у нас уже есть SRT элементы, синхронизируем их с таймлайном
                    if self.text_elements:
                        self.sync_srt_with_timeline()
                else:
                    QMessageBox.critical(self, "Ошибка", "Не удалось загрузить XML файл.")
                    
            except Exception as e:
                QMessageBox.critical(self, "Ошибка", f"Ошибка при загрузке XML: {e}")

    def export_xml_from_resolve(self):
        """Экспортирует текущий таймлайн из DaVinci Resolve в XML."""
        if not self.resolve:
            QMessageBox.critical(self, "Ошибка", "DaVinci Resolve не подключен.")
            return
            
        timeline = self.get_current_timeline()
        if not timeline:
            QMessageBox.critical(self, "Ошибка", "Нет активного таймлайна в DaVinci Resolve.")
            return
            
        # Выбираем путь для сохранения
        file_path, _ = QFileDialog.getSaveFileName(self, "Сохранить XML таймлайн", 
                                                  f"{timeline.GetName()}.xml", "XML Files (*.xml)")
        if file_path:
            try:
                # Создаем временный XML менеджер для экспорта
                temp_manager = timeline_xml_manager.TimelineXMLManager()
                
                # Используем новый метод, который экспортирует и XML и SRT
                success, xml_path, srt_path = temp_manager.export_timeline_and_subtitles_via_resolve_api(
                    self.resolve, timeline.GetName()
                )
                
                # Обрабатываем результаты экспорта
                if xml_path:  # Если есть путь к XML (даже если success=False)
                    message = ""
                    
                    # Если есть SRT, загружаем его автоматически
                    if srt_path and os.path.exists(srt_path):
                        try:
                            parsed_elements = text_analyzer.parse_srt(srt_path)
                            if parsed_elements:
                                self.text_elements = parsed_elements
                                message += f"✅ SRT загружен: {os.path.basename(srt_path)} ({len(parsed_elements)} элементов)\n"
                                logging.info(f"SRT loaded with {len(parsed_elements)} elements")
                            else:
                                message += f"⚠️ SRT файл пуст: {os.path.basename(srt_path)}\n"
                        except Exception as e:
                            message += f"❌ Ошибка загрузки SRT: {e}\n"
                    else:
                        message += "📝 Субтитры не найдены в таймлайне\n"
                    
                    if success:
                        # Автоматический экспорт XML успешен
                        self.timeline_manager = timeline_xml_manager.TimelineXMLManager(xml_path)
                        self.current_xml_path = xml_path
                        message += f"✅ XML экспортирован автоматически: {os.path.basename(xml_path)}"
                        
                        # Заполняем список доступных аудио дорожек
                        self.populate_audio_tracks_list()
                        
                        # Синхронизируем с таймлайном если есть элементы
                        if self.text_elements and self.timeline_manager:
                            logging.info(f"Syncing {len(self.text_elements)} elements with timeline")
                            self.sync_srt_with_timeline()
                            logging.info(f"After sync: {len(self.text_elements)} elements")
                            
                            # Принудительно обновляем отображение
                            self.update_text_display()
                        
                        self.status_bar.showMessage("XML и SRT загружены автоматически")
                        QMessageBox.information(self, "Экспорт завершен", message)
                    else:
                        # XML требует ручного сохранения
                        message += f"⏳ XML экспорт требует ручного подтверждения\n"
                        message += f"📁 Сохраните файл как: {os.path.basename(xml_path)}\n"
                        message += f"📂 В папку: {os.path.dirname(xml_path)}"
                        
                        # Показываем диалог с кнопкой для проверки файла
                        reply = QMessageBox.question(self, "Ручное сохранение XML", 
                                                   message + "\n\nПосле сохранения нажмите 'Yes' для загрузки XML",
                                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                        
                        if reply == QMessageBox.StandardButton.Yes:
                            # Проверяем, был ли файл сохранен
                            if os.path.exists(xml_path):
                                self.timeline_manager = timeline_xml_manager.TimelineXMLManager(xml_path)
                                self.current_xml_path = xml_path
                                
                                # Заполняем список доступных аудио дорожек
                                self.populate_audio_tracks_list()
                                
                                # Синхронизируем с таймлайном если есть элементы
                                if self.text_elements and self.timeline_manager:
                                    self.sync_srt_with_timeline()
                                
                                self.status_bar.showMessage("XML и SRT загружены после ручного сохранения")
                                QMessageBox.information(self, "Загрузка завершена", 
                                                       f"✅ XML загружен: {os.path.basename(xml_path)}\n" + 
                                                       (f"✅ SRT синхронизирован с XML" if self.text_elements else ""))
                            else:
                                QMessageBox.warning(self, "Файл не найден", 
                                                  f"XML файл не найден: {os.path.basename(xml_path)}\n"
                                                  f"Используйте 'Открыть XML таймлайн' для ручной загрузки")
                    
                else:
                    # Показываем инструкции для ручного экспорта
                    message = "Автоматический экспорт не поддерживается.\n\n"
                    message += "Пожалуйста, экспортируйте вручную:\n"
                    message += "1. В DaVinci Resolve: File → Export → Timeline\n"
                    message += "2. Выберите формат: Final Cut Pro XML\n"
                    message += f"3. Сохраните в папку: exported_data/\n"
                    message += "4. Затем используйте 'Открыть XML таймлайн'\n\n"
                    
                    # Если SRT был экспортирован, но XML нет
                    if srt_path and os.path.exists(srt_path):
                        message += f"✅ SRT экспортирован: {os.path.basename(srt_path)}"
                    
                    QMessageBox.information(self, "Ручной экспорт", message)
                    
            except Exception as e:
                QMessageBox.critical(self, "Ошибка", f"Ошибка при экспорте XML: {e}")

    def sync_srt_with_timeline(self):
        """Синхронизирует SRT элементы с загруженным XML таймлайном."""
        if not self.timeline_manager or not self.text_elements:
            return
            
        try:
            # Получаем выбранную целевую аудио дорожку
            selected_audio_file = self.get_selected_audio_file()
            
            synced_elements = timeline_xml_manager.sync_srt_with_timeline(
                self.text_elements, self.timeline_manager, selected_audio_file
            )
            self.text_elements = synced_elements
            self.update_text_display()
            self.status_bar.showMessage("SRT синхронизирован с XML таймлайном.")
            
        except Exception as e:
            logging.error(f"Error syncing SRT with timeline: {e}")
            QMessageBox.warning(self, "Предупреждение", f"Ошибка синхронизации: {e}")

    def apply_changes(self):
        """Применяет изменения и сохраняет новый XML+SRT."""
        if not self.timeline_manager:
            QMessageBox.critical(self, "Ошибка", "XML таймлайн не загружен. Сначала откройте XML файл.")
            return
            
        if not self.text_elements:
            QMessageBox.critical(self, "Ошибка", "Нет текстовых элементов для обработки.")
            return
            
        cut_ranges = text_analyzer.get_cut_ranges(self.text_elements)
        if not cut_ranges:
            QMessageBox.information(self, "Информация", "Нет помеченных слов для вырезания.")
            return
        
        # КРИТИЧЕСКАЯ ДИАГНОСТИКА: Проверяем cut_ranges
        logging.info("=== CUT RANGES DIAGNOSTIC ===")
        logging.info(f"Found {len(cut_ranges)} cut ranges:")
        for i, cut_range in enumerate(cut_ranges[:5]):  # Показываем первые 5
            start_time = cut_range['start']
            end_time = cut_range['end']
            duration = end_time - start_time
            
            # Конвертируем в таймкод для проверки
            start_hours = int(start_time // 3600)
            start_minutes = int((start_time % 3600) // 60)
            start_secs = start_time % 60
            
            logging.info(f"  Range {i+1}: {start_time:.2f}s - {end_time:.2f}s (duration: {duration:.2f}s)")
            logging.info(f"    Timecode: {start_hours:02d}:{start_minutes:02d}:{start_secs:05.2f}")
        
        # Проверяем, что cut_ranges находятся в разумных пределах
        timeline_start = self.timeline_manager.timeline_start_time if self.timeline_manager else 0
        for cut_range in cut_ranges:
            if cut_range['start'] < timeline_start:
                logging.warning(f"⚠️  Cut range starts before timeline: {cut_range['start']:.2f}s < {timeline_start:.2f}s")
            if cut_range['start'] >= 7200:  # 02:00:00
                logging.warning(f"⚠️  Cut range starts very late: {cut_range['start']:.2f}s (after 02:00:00)")
        
        # Проверяем помеченные элементы
        cut_elements = [el for el in self.text_elements if el.cut]
        logging.info(f"Elements marked for cutting: {len(cut_elements)}")
        if cut_elements:
            for i, el in enumerate(cut_elements[:3]):  # Первые 3
                logging.info(f"  Cut element {i+1}: '{el.value}' ({el.start_time:.2f}s - {el.end_time:.2f}s)")
            
        try:
            # Получаем выбранную целевую аудио дорожку
            selected_audio_file = self.get_selected_audio_file()
            if not selected_audio_file:
                QMessageBox.warning(self, "Предупреждение", "Выберите целевую аудио дорожку для редактирования.")
                return
            
            # Применяем вырезания к XML с разрезанием дорожек
            success = self.timeline_manager.apply_cuts_to_timeline_with_track_splitting(cut_ranges, selected_audio_file)
            
            if success:
                # Создаем имена для выходных файлов
                base_name = os.path.splitext(os.path.basename(self.current_xml_path))[0]
                output_dir = os.path.dirname(self.current_xml_path)
                
                xml_output_path = os.path.join(output_dir, f"{base_name}_edited.xml")
                srt_output_path = os.path.join(output_dir, f"{base_name}_edited.srt")
                
                # Сохраняем XML
                xml_saved = self.timeline_manager.save_timeline(xml_output_path)
                
                # Сохраняем отредактированный SRT
                srt_saved = self._save_edited_srt(srt_output_path)
                
                if xml_saved and srt_saved:
                    self.current_xml_path = xml_output_path
                    
                    message = f"✅ Изменения применены и сохранены:\n\n"
                    message += f"📁 XML: {os.path.basename(xml_output_path)}\n"
                    message += f"📁 SRT: {os.path.basename(srt_output_path)}\n\n"
                    message += f"📊 Обработано фрагментов: {len(cut_ranges)}\n"
                    message += f"🎯 Целевая дорожка: {selected_audio_file}\n\n"
                    message += f"💡 Импортируйте {os.path.basename(xml_output_path)} в DaVinci Resolve"
                    
                    self.status_bar.showMessage(f"Изменения сохранены: {os.path.basename(xml_output_path)}")
                    QMessageBox.information(self, "Готово", message)
                else:
                    error_msg = "Ошибки при сохранении:\n"
                    if not xml_saved:
                        error_msg += "❌ Не удалось сохранить XML\n"
                    if not srt_saved:
                        error_msg += "❌ Не удалось сохранить SRT\n"
                    QMessageBox.critical(self, "Ошибка", error_msg)
            else:
                QMessageBox.critical(self, "Ошибка", "Не удалось применить вырезания к XML.")
                
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Ошибка при применении изменений: {e}")

    def _save_edited_srt(self, output_path):
        """Сохраняет отредактированный SRT файл (без вырезанных элементов)."""
        try:
            # Фильтруем элементы, оставляя только не вырезанные
            active_elements = [el for el in self.text_elements if not el.cut]
            
            if not active_elements:
                logging.warning("No active elements to save in SRT")
                return False
            
            # Создаем SRT контент
            srt_content = ""
            for i, element in enumerate(active_elements, 1):
                start_time = self._seconds_to_srt_time(element.start_time)
                end_time = self._seconds_to_srt_time(element.end_time)
                
                srt_entry = f"{i}\n{start_time} --> {end_time}\n{element.value}\n\n"
                srt_content += srt_entry
            
            # Сохраняем файл
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(srt_content)
            
            logging.info(f"Edited SRT saved: {output_path} ({len(active_elements)} elements)")
            return True
            
        except Exception as e:
            logging.error(f"Error saving edited SRT: {e}")
            return False

    def _seconds_to_srt_time(self, seconds):
        """Конвертирует секунды в формат времени SRT."""
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millisecs = int((seconds % 1) * 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{millisecs:03d}"


    def _select_best_audio_track(self, audio_files):
        """Умный выбор лучшей аудио дорожки на основе SRT и других критериев."""
        if not audio_files:
            return None
        
        # Критерий 1: Если есть SRT, выбираем дорожку, которая ПОКРЫВАЕТ весь SRT диапазон
        if self.text_elements:
            srt_start = min(el.start_time for el in self.text_elements)
            srt_end = max(el.end_time for el in self.text_elements)
            srt_duration = srt_end - srt_start
            
            logging.info(f"🎯 SRT time range: {srt_start:.2f}s - {srt_end:.2f}s (duration: {srt_duration:.2f}s)")
            
            # Ищем дорожку, которая ПОКРЫВАЕТ весь SRT диапазон
            best_match = None
            best_coverage = 0
            
            for file_name, info in audio_files.items():
                # Проверяем покрытие SRT диапазона
                track_start = info['start_time']
                track_end = info['end_time']
                
                # Вычисляем пересечение
                overlap_start = max(srt_start, track_start)
                overlap_end = min(srt_end, track_end)
                overlap = max(0, overlap_end - overlap_start)
                coverage = overlap / srt_duration if srt_duration > 0 else 0
                
                # Бонус за ключевые слова
                keyword_bonus = 0
                if any(keyword in file_name.lower() for keyword in ['21.08.2025', 'audio', 'main', 'primary']):
                    keyword_bonus = 0.1  # Увеличиваем coverage
                
                total_coverage = coverage + keyword_bonus
                
                logging.info(f"Audio track '{file_name}': range={track_start:.1f}s-{track_end:.1f}s, "
                           f"coverage={coverage:.2%}, total_score={total_coverage:.2f}")
                
                if total_coverage > best_coverage:
                    best_coverage = total_coverage
                    best_match = file_name
            
            if best_match and best_coverage > 0.3:  # Снижаем порог до 30%
                logging.info(f"✅ Selected by SRT coverage: {best_match} (coverage: {best_coverage:.2%})")
                return best_match
            else:
                logging.warning(f"⚠️  No track covers SRT range well. Best: {best_match} ({best_coverage:.2%})")
                logging.warning(f"🚨 SRT range {srt_start:.1f}s-{srt_end:.1f}s extends beyond available audio tracks!")
                
                # Принудительно выбираем Compound Clip 4 если он есть
                for file_name in audio_files.keys():
                    if "compound clip" in file_name.lower():
                        logging.info(f"🔧 Force selecting Compound Clip: {file_name}")
                        return file_name
        
        # Критерий 2: Поиск по ключевым словам
        for file_name in audio_files.keys():
            if any(keyword in file_name.lower() for keyword in ['21.08.2025', 'audio', 'main', 'primary']):
                logging.info(f"Selected by keyword match: {file_name}")
                return file_name
        
        # Критерий 3: Самый длинный файл
        best_match = max(audio_files.keys(), key=lambda x: audio_files[x]['duration'])
        logging.info(f"Selected longest audio track: {best_match}")
        return best_match

    def populate_audio_tracks_list(self):
        """Заполняет список доступных аудио дорожек из XML."""
        if not self.timeline_manager:
            return
        
        try:
            # Очищаем список
            self.target_audio_combo.clear()
            self.target_audio_combo.addItem("Не выбрана")
            
            # Получаем все аудио клипы
            audio_clips = self.timeline_manager.get_clips_by_type('audio')
            
            # Группируем по именам файлов
            audio_files = {}
            for clip in audio_clips:
                file_name = clip.name
                if file_name not in audio_files:
                    audio_files[file_name] = {
                        'duration': 0,
                        'clips_count': 0,
                        'start_time': float('inf'),
                        'end_time': 0
                    }
                
                audio_files[file_name]['duration'] += clip.get_duration_seconds()
                audio_files[file_name]['clips_count'] += 1
                audio_files[file_name]['start_time'] = min(audio_files[file_name]['start_time'], clip.start_time)
                audio_files[file_name]['end_time'] = max(audio_files[file_name]['end_time'], clip.end_time)
            
            # Добавляем в список с информацией
            for file_name, info in audio_files.items():
                duration_str = f"{info['duration']:.1f}с"
                clips_str = f"{info['clips_count']} клип(ов)"
                display_text = f"{file_name} ({duration_str}, {clips_str})"
                self.target_audio_combo.addItem(display_text, file_name)
            
            # Активируем список если есть элементы
            if len(audio_files) > 0:
                self.target_audio_combo.setEnabled(True)
                
                # Умный выбор аудио дорожки
                best_match = self._select_best_audio_track(audio_files)
                
                # Устанавливаем выбор
                for i in range(self.target_audio_combo.count()):
                    if self.target_audio_combo.itemData(i) == best_match:
                        self.target_audio_combo.setCurrentIndex(i)
                        break
                
                logging.info(f"Auto-selected audio track: {best_match}")
            else:
                self.target_audio_combo.setEnabled(False)
                
            logging.info(f"Found {len(audio_files)} audio files in timeline")
            
        except Exception as e:
            logging.error(f"Error populating audio tracks list: {e}")
            self.target_audio_combo.setEnabled(False)

    def on_target_audio_changed(self, text):
        """Обрабатывает изменение выбранной аудио дорожки."""
        if text == "Не выбрана":
            self.status_bar.showMessage("Выберите целевую аудио дорожку для редактирования")
        else:
            # Извлекаем имя файла из отображаемого текста
            selected_file = self.target_audio_combo.currentData()
            if selected_file:
                self.status_bar.showMessage(f"Выбрана для редактирования: {selected_file}")
                logging.info(f"Target audio track selected: {selected_file}")

    def get_selected_audio_file(self):
        """Возвращает имя выбранного аудио файла."""
        if self.target_audio_combo.currentText() == "Не выбрана":
            return None
        return self.target_audio_combo.currentData()

    def undo(self):
        action = self.history.undo()
        if action:
            # Восстанавливаем предыдущие состояния
            for idx in action.indices:
                if idx < len(self.text_elements):
                    self.text_elements[idx].cut = action.old_states[idx]
            self.update_text_display()
            self.status_bar.showMessage("Отмена последнего действия.")

    def redo(self):
        action = self.history.redo()
        if action:
            # Применяем действие заново
            for idx in action.indices:
                if idx < len(self.text_elements):
                    # Если действие было 'cut', то делаем cut, если 'uncut', то uncut
                    self.text_elements[idx].cut = (action.type == 'cut')
            self.update_text_display()
            self.status_bar.showMessage("Возврат последнего действия.")

    def on_key_press(self, event):
        """Улучшенная обработка клавиш без сброса позиции курсора."""
        if event.key() == Qt.Key.Key_Backspace and self.text_editor.textCursor().hasSelection():
            selected_indices = self.get_selected_word_indices()
            if selected_indices:
                # Определяем, нужно ли "вырезать" или "отменить вырезание"
                is_currently_cut = all(self.text_elements[i].cut for i in selected_indices)
                action_type = 'uncut' if is_currently_cut else 'cut'
                self.apply_action(selected_indices, action_type)
                return # Поглощаем событие
        
        # Для всех остальных клавиш передаем стандартному обработчику
        super(QTextEdit, self.text_editor).keyPressEvent(event)

    # def on_cursor_changed(self): # Полностью удаляем эту функцию
    #     pass

    def get_word_time_from_cursor(self, cursor):
        pos = cursor.position()
        current_pos = 0
        for el in self.text_elements:
            word_len = len(el.value)
            if current_pos <= pos < current_pos + word_len:
                return el.start_time
            current_pos += word_len + 1
        return None

# ---- Вспомогательные классы ----
class Action:
    def __init__(self, type, indices, old_states):
        self.type = type
        self.indices = indices
        self.old_states = old_states # Словарь {индекс: старое_значение_cut}

class History:
    def __init__(self):
        self.undo_stack = []
        self.redo_stack = []

    def add_action(self, action):
        self.undo_stack.append(action)
        self.redo_stack.clear()

    def undo(self):
        if self.undo_stack:
            action = self.undo_stack.pop()
            self.redo_stack.append(action)
            return action
        return None

    def redo(self):
        if self.redo_stack:
            action = self.redo_stack.pop()
            self.undo_stack.append(action)
            return action
        return None