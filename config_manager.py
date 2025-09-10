import yaml
import os
import logging
from typing import List, Dict, Any

class ConfigManager:
    """Менеджер конфигурационных файлов для AutoTranscriber."""
    
    def __init__(self):
        self.fillers_config_path = "config_fillers.yaml"
        self.anchors_config_path = "config_anchors.yaml"
    
    def load_fillers_config(self) -> List[str]:
        """Загружает список слов-паразитов из YAML файла."""
        try:
            if not os.path.exists(self.fillers_config_path):
                self._create_default_fillers_config()
            
            with open(self.fillers_config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
                return config.get('fillers', [])
        except Exception as e:
            logging.error(f"Ошибка загрузки конфигурации филлеров: {e}")
            return self._get_default_fillers()
    
    def save_fillers_config(self, fillers: List[str]) -> bool:
        """Сохраняет список слов-паразитов в YAML файл."""
        try:
            config = {'fillers': fillers}
            with open(self.fillers_config_path, 'w', encoding='utf-8') as f:
                yaml.dump(config, f, default_flow_style=False, allow_unicode=True, 
                         sort_keys=False, indent=2)
            return True
        except Exception as e:
            logging.error(f"Ошибка сохранения конфигурации филлеров: {e}")
            return False
    
    def load_anchors_config(self) -> Dict[str, Any]:
        """Загружает конфигурацию якорных слов из YAML файла."""
        try:
            if not os.path.exists(self.anchors_config_path):
                self._create_default_anchors_config()
            
            with open(self.anchors_config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
                return config
        except Exception as e:
            logging.error(f"Ошибка загрузки конфигурации якорей: {e}")
            return self._get_default_anchors_config()
    
    def save_anchors_config(self, config: Dict[str, Any]) -> bool:
        """Сохраняет конфигурацию якорных слов в YAML файл."""
        try:
            with open(self.anchors_config_path, 'w', encoding='utf-8') as f:
                yaml.dump(config, f, default_flow_style=False, allow_unicode=True, 
                         sort_keys=False, indent=2)
            return True
        except Exception as e:
            logging.error(f"Ошибка сохранения конфигурации якорей: {e}")
            return False
    
    def _create_default_fillers_config(self):
        """Создает файл конфигурации филлеров по умолчанию."""
        default_fillers = self._get_default_fillers()
        self.save_fillers_config(default_fillers)
    
    def _create_default_anchors_config(self):
        """Создает файл конфигурации якорей по умолчанию."""
        default_config = self._get_default_anchors_config()
        self.save_anchors_config(default_config)
    
    def _get_default_fillers(self) -> List[str]:
        """Возвращает список филлеров по умолчанию."""
        return [
            "ну", "эээ", "ээ", "э", "типа", "как бы", "короче", 
            "значит", "вот", "это", "там", "блин", "мм", "ммм", 
            "хм", "хмм", "ага", "угу", "в общем", "в принципе", 
            "собственно", "кстати"
        ]
    
    def _get_default_anchors_config(self) -> Dict[str, Any]:
        """Возвращает конфигурацию якорей по умолчанию."""
        return {
            'anchor_words': {
                'restart_markers': [
                    "заново", "еще раз", "повторю", "снова", "опять",
                    "давайте еще раз", "начнем сначала", "попробуем еще раз"
                ],
                'pause_markers': [
                    "стоп", "подождите", "секунду", "минуту", "извините",
                    "простите", "ой", "блин", "черт"
                ],
                'return_markers': [
                    "вернемся", "продолжим", "итак", "так", "ладно",
                    "хорошо", "теперь", "дальше"
                ]
            },
            'search_settings': {
                'search_window': 20,
                'similarity_threshold': 0.7,
                'min_repetition_length': 3
            }
        }
    
    def open_fillers_config_in_editor(self):
        """Открывает файл конфигурации филлеров в системном редакторе."""
        try:
            if not os.path.exists(self.fillers_config_path):
                self._create_default_fillers_config()
            
            import subprocess
            import platform
            
            if platform.system() == 'Windows':
                os.startfile(self.fillers_config_path)
            elif platform.system() == 'Darwin':  # macOS
                subprocess.call(['open', self.fillers_config_path])
            else:  # Linux
                subprocess.call(['xdg-open', self.fillers_config_path])
        except Exception as e:
            logging.error(f"Ошибка открытия файла конфигурации: {e}")
    
    def open_anchors_config_in_editor(self):
        """Открывает файл конфигурации якорей в системном редакторе."""
        try:
            if not os.path.exists(self.anchors_config_path):
                self._create_default_anchors_config()
            
            import subprocess
            import platform
            
            if platform.system() == 'Windows':
                os.startfile(self.anchors_config_path)
            elif platform.system() == 'Darwin':  # macOS
                subprocess.call(['open', self.anchors_config_path])
            else:  # Linux
                subprocess.call(['xdg-open', self.anchors_config_path])
        except Exception as e:
            logging.error(f"Ошибка открытия файла конфигурации: {e}")