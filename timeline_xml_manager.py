import xml.etree.ElementTree as ET
import os
import logging
from typing import List, Dict, Optional, Tuple
import text_analyzer

class TimelineClip:
    """Представляет клип в таймлайне с временными метками."""
    def __init__(self, clip_element: ET.Element, fps: float):
        self.element = clip_element
        self.fps = fps
        self.id = clip_element.get('id', '')
        self.name = clip_element.find('name').text if clip_element.find('name') is not None else ''
        
        # Временные метки в кадрах
        self.start_frame = int(clip_element.find('start').text) if clip_element.find('start') is not None else 0
        self.end_frame = int(clip_element.find('end').text) if clip_element.find('end') is not None else 0
        self.in_frame = int(clip_element.find('in').text) if clip_element.find('in') is not None else 0
        self.out_frame = int(clip_element.find('out').text) if clip_element.find('out') is not None else 0
        
        # Временные метки в секундах
        self.start_time = self.start_frame / fps
        self.end_time = self.end_frame / fps
        self.in_time = self.in_frame / fps
        self.out_time = self.out_frame / fps
        
        # Состояние активности
        enabled_elem = clip_element.find('enabled')
        self.enabled = enabled_elem.text == 'TRUE' if enabled_elem is not None else True
        
        # Путь к файлу
        file_elem = clip_element.find('file')
        if file_elem is not None:
            pathurl_elem = file_elem.find('pathurl')
            self.file_path = pathurl_elem.text if pathurl_elem is not None else ''
        else:
            self.file_path = ''

    def get_duration_seconds(self) -> float:
        """Возвращает длительность клипа в секундах."""
        return (self.end_frame - self.start_frame) / self.fps

    def set_enabled(self, enabled: bool):
        """Устанавливает состояние активности клипа."""
        self.enabled = enabled
        enabled_elem = self.element.find('enabled')
        if enabled_elem is not None:
            enabled_elem.text = 'TRUE' if enabled else 'FALSE'

class TimelineXMLManager:
    """Менеджер для работы с XML файлами таймлайна DaVinci Resolve."""
    
    def __init__(self, xml_path: str = None):
        self.xml_path = xml_path
        self.tree = None
        self.root = None
        self.fps = 25.0  # По умолчанию
        self.clips = []
        self.timeline_start_time = 0.0  # Стартовое время таймлайна в секундах
        
        if xml_path and os.path.exists(xml_path):
            self.load_timeline(xml_path)

    def load_timeline(self, xml_path: str) -> bool:
        """Загружает XML файл таймлайна."""
        try:
            self.xml_path = xml_path
            self.tree = ET.parse(xml_path)
            self.root = self.tree.getroot()
            
            # Получаем FPS из XML
            sequence = self.root.find('sequence')
            if sequence is not None:
                rate = sequence.find('rate')
                if rate is not None:
                    timebase = rate.find('timebase')
                    if timebase is not None:
                        self.fps = float(timebase.text)
            
            # Получаем стартовое время таймлайна
            self.timeline_start_time = self._get_timeline_start_time()
            
            # Парсим клипы
            self._parse_clips()
            
            logging.info(f"Timeline loaded: {xml_path}, FPS: {self.fps}, Clips: {len(self.clips)}")
            return True
            
        except Exception as e:
            logging.error(f"Error loading timeline XML: {e}")
            return False

    def _parse_clips(self):
        """Парсит все клипы из XML."""
        self.clips = []
        
        # Ищем все clipitem элементы в видео и аудио дорожках
        for track in self.root.findall('.//track'):
            for clipitem in track.findall('clipitem'):
                clip = TimelineClip(clipitem, self.fps)
                self.clips.append(clip)

    def get_clips_by_type(self, media_type: str) -> List[TimelineClip]:
        """Возвращает клипы определенного типа (video/audio)."""
        clips = []
        
        if media_type == 'video':
            xpath = './/video/track/clipitem'
        elif media_type == 'audio':
            xpath = './/audio/track/clipitem'
        else:
            return clips
            
        for clipitem in self.root.findall(xpath):
            clip = TimelineClip(clipitem, self.fps)
            clips.append(clip)
            
        return clips

    def find_audio_clip_for_srt(self, srt_elements: List[text_analyzer.TextElement]) -> Optional[TimelineClip]:
        """Находит аудио клип, который лучше всего соответствует SRT файлу по времени."""
        if not srt_elements:
            return None
            
        # Получаем временной диапазон SRT
        srt_start = min(el.start_time for el in srt_elements)
        srt_end = max(el.end_time for el in srt_elements)
        srt_duration = srt_end - srt_start
        
        audio_clips = self.get_clips_by_type('audio')
        
        best_clip = None
        best_overlap = 0
        
        for clip in audio_clips:
            # Вычисляем пересечение временных диапазонов
            overlap_start = max(srt_start, clip.start_time)
            overlap_end = min(srt_end, clip.end_time)
            overlap_duration = max(0, overlap_end - overlap_start)
            
            # Процент пересечения
            overlap_ratio = overlap_duration / srt_duration if srt_duration > 0 else 0
            
            if overlap_ratio > best_overlap:
                best_overlap = overlap_ratio
                best_clip = clip
                
        logging.info(f"Best audio clip match: {best_clip.name if best_clip else 'None'}, overlap: {best_overlap:.2%}")
        return best_clip

    def create_cut_clips_from_ranges(self, base_clip: TimelineClip, cut_ranges: List[Dict], track_index: int = 2) -> List[ET.Element]:
        """Создает новые clipitem элементы для вырезанных фрагментов."""
        cut_clips = []
        
        for i, cut_range in enumerate(cut_ranges):
            # Конвертируем время в кадры
            cut_start_frame = int(cut_range['start'] * self.fps) + base_clip.start_frame
            cut_end_frame = int(cut_range['end'] * self.fps) + base_clip.start_frame
            cut_duration_frames = cut_end_frame - cut_start_frame
            
            if cut_duration_frames <= 0:
                logging.warning(f"Invalid cut duration: {cut_duration_frames} frames - skipping")
                continue
                
            # Создаем новый clipitem элемент
            new_clip = ET.Element('clipitem')
            new_clip.set('id', f"{base_clip.id}_cut_{i}")
            
            # Основные свойства
            ET.SubElement(new_clip, 'name').text = f"{base_clip.name}_cut_{i}"
            ET.SubElement(new_clip, 'duration').text = str(cut_duration_frames)
            
            # Rate
            rate = ET.SubElement(new_clip, 'rate')
            ET.SubElement(rate, 'timebase').text = str(int(self.fps))
            ET.SubElement(rate, 'ntsc').text = 'FALSE'
            
            # Временные метки
            ET.SubElement(new_clip, 'start').text = str(cut_start_frame)
            ET.SubElement(new_clip, 'end').text = str(cut_end_frame)
            ET.SubElement(new_clip, 'enabled').text = 'FALSE'  # Деактивированный
            
            # Source timing (относительно оригинального файла)
            source_in = int(cut_range['start'] * self.fps) + base_clip.in_frame
            source_out = int(cut_range['end'] * self.fps) + base_clip.in_frame
            ET.SubElement(new_clip, 'in').text = str(source_in)
            ET.SubElement(new_clip, 'out').text = str(source_out)
            
            # Ссылка на тот же файл
            file_ref = ET.SubElement(new_clip, 'file')
            file_ref.set('id', base_clip.element.find('file').get('id'))
            
            # Source track (для аудио)
            if base_clip.element.find('sourcetrack') is not None:
                sourcetrack = ET.SubElement(new_clip, 'sourcetrack')
                ET.SubElement(sourcetrack, 'mediatype').text = 'audio'
                ET.SubElement(sourcetrack, 'trackindex').text = '1'
            
            # Копируем фильтры (Audio Levels, Pan)
            for filter_elem in base_clip.element.findall('filter'):
                new_filter = ET.SubElement(new_clip, 'filter')
                new_filter.text = filter_elem.text
                new_filter.tail = filter_elem.tail
                for child in filter_elem:
                    new_filter.append(child)
                # Обновляем временные метки фильтра
                new_filter.find('start').text = '0'
                new_filter.find('end').text = str(cut_duration_frames)
            
            ET.SubElement(new_clip, 'comments')
            cut_clips.append(new_clip)
            
        return cut_clips

    def apply_cuts_to_timeline_with_track_splitting(self, cut_ranges: List[Dict], base_clip_name: str = None) -> bool:
        """Применяет вырезания к таймлайну, разрезая аудио дорожку и перемещая куски на нижнюю дорожку."""
        try:
            if not cut_ranges:
                logging.info("No cut ranges to apply")
                return False
            
            # Находим целевую аудио дорожку (21.08.2025.mp3)
            target_track, target_clip = self._find_target_audio_track(base_clip_name)
            if not target_track or not target_clip:
                logging.error("Target audio track not found")
                return False
            
            # Перед созданием cut_clips
            logging.info(f"Processing {len(cut_ranges)} cut ranges for clip '{base_clip_name}'")
            for i, r in enumerate(cut_ranges[:5]):  # Показываем первые 5
                logging.info(f"Cut range {i+1}: {r['start']:.2f}s - {r['end']:.2f}s")
            
            logging.info(f"Applying cuts to track with clip: {target_clip.name}")
            logging.info(f"Cut ranges: {len(cut_ranges)} ranges")
            
            # Сортируем диапазоны по времени (от конца к началу для корректного разрезания)
            sorted_ranges = sorted(cut_ranges, key=lambda r: r['start'], reverse=True)
            
            # Разрезаем основную дорожку и создаем фрагменты
            active_clips, disabled_clips = self._split_audio_track(target_track, target_clip, sorted_ranges)
            
            # После create_cut_clips_from_ranges
            logging.info(f"Created {len(active_clips)} active clips and {len(disabled_clips)} disabled clips")
            
            logging.info(f"=== TRACK MODIFICATION ===")
            
            # Сохраняем все остальные клипы на дорожке (не целевые)
            other_clips = []
            original_clips_count = 0
            for clipitem in target_track.findall('clipitem'):
                clip = TimelineClip(clipitem, self.fps)
                if target_clip.name not in clip.name:
                    other_clips.append(clipitem)
                    logging.info(f"Preserving other clip: '{clip.name}'")
                else:
                    original_clips_count += 1
            
            logging.info(f"Found {original_clips_count} clips to replace, {len(other_clips)} clips to preserve")
            
            # Очищаем дорожку полностью
            for clipitem in target_track.findall('clipitem'):
                target_track.remove(clipitem)
            
            # Добавляем обратно остальные клипы
            for clip in other_clips:
                target_track.insert(-2, clip)
            
            # Добавляем активные клипы на основную дорожку
            logging.info(f"Adding {len(active_clips)} active clips to main track")
            for i, clip in enumerate(active_clips):
                target_track.insert(-2, clip)
                logging.info(f"  Added active clip {i+1}: {clip.get('id')}")
            
            # Находим или создаем дорожку для деактивированных клипов
            disabled_track = self._find_or_create_disabled_track()
            logging.info(f"Disabled track found/created: {ET.tostring(disabled_track, encoding='unicode')[:100]}...")  # Короткий дамп
            
            # Добавляем деактивированные клипы на нижнюю дорожку
            logging.info(f"Adding {len(disabled_clips)} disabled clips to disabled track")
            if len(disabled_clips) == 0:
                logging.warning("⚠️  NO DISABLED CLIPS CREATED! Check cut ranges and logic.")
            
            for i, clip in enumerate(disabled_clips):
                # Проверяем, что клип корректно создан
                clip_id = clip.get('id', 'unknown')
                enabled = clip.find('enabled')
                enabled_text = enabled.text if enabled is not None else 'missing'
                
                logging.info(f"  Adding disabled clip {i+1}: {clip_id} (enabled={enabled_text})")
                
                # Вставляем перед enabled/locked элементами дорожки
                disabled_track.insert(-2, clip)
                
                # Дополнительная проверка
                if enabled_text != 'FALSE':
                    logging.error(f"❌ Clip {clip_id} is not properly disabled!")
            
            logging.info(f"Added {len(disabled_clips)} cut clips to disabled track")
            
            # Проверяем финальное состояние дорожки
            final_clips = disabled_track.findall('clipitem')
            logging.info(f"✅ Disabled track now has {len(final_clips)} clips total")
            
            return True
            
        except Exception as e:
            logging.error(f"Error applying cuts to timeline: {e}")
            return False

    def save_timeline(self, output_path: str = None) -> bool:
        """Сохраняет измененный XML файл."""
        try:
            if not output_path:
                output_path = self.xml_path
                
            # Форматируем XML для читаемости
            self._indent_xml(self.root)
            
            self.tree.write(output_path, encoding='utf-8', xml_declaration=True)
            logging.info(f"Timeline saved to: {output_path}")
            return True
            
        except Exception as e:
            logging.error(f"Error saving timeline: {e}")
            return False

    def _indent_xml(self, elem, level=0):
        """Добавляет отступы для читаемости XML."""
        i = "\n" + level * "    "
        if len(elem):
            if not elem.text or not elem.text.strip():
                elem.text = i + "    "
            if not elem.tail or not elem.tail.strip():
                elem.tail = i
            for elem in elem:
                self._indent_xml(elem, level + 1)
            if not elem.tail or not elem.tail.strip():
                elem.tail = i
        else:
            if level and (not elem.tail or not elem.tail.strip()):
                elem.tail = i

    def export_timeline_and_subtitles_via_resolve_api(self, resolve_instance, timeline_name: str = None) -> tuple:
        """Экспортирует текущий таймлайн и субтитры через DaVinci Resolve API."""
        try:
            if not resolve_instance:
                logging.error("Resolve instance not available")
                return False, None, None
                
            project_manager = resolve_instance.GetProjectManager()
            project = project_manager.GetCurrentProject()
            timeline = project.GetCurrentTimeline()
            
            if not timeline:
                logging.error("No active timeline in Resolve")
                return False, None, None
                
            if not timeline_name:
                timeline_name = timeline.GetName()
            
            # Создаем локальную папку для экспорта (в рабочей директории)
            current_dir = os.getcwd()
            export_dir = os.path.join(current_dir, "exported_data")
            os.makedirs(export_dir, exist_ok=True)
            
            logging.info(f"Export directory: {export_dir}")
            
            # Пути для экспорта
            xml_export_path = os.path.join(export_dir, f"{timeline_name}_exported.xml")
            srt_export_path = os.path.join(export_dir, f"{timeline_name}_subtitles.srt")
            
            # 1. Экспортируем XML таймлайн (приоритет FCP 7 XML V5)
            xml_success = False
            try:
                # Сначала пытаемся экспортировать как FCP 7 XML (V5 формат)
                xml_success = timeline.Export(xml_export_path, resolve_instance.EXPORT_FCP_7_XML, resolve_instance.EXPORT_NONE)
                
                if not xml_success:
                    # Fallback на FCPXML форматы
                    xml_success = timeline.Export(xml_export_path, resolve_instance.EXPORT_FCPXML_1_10, resolve_instance.EXPORT_NONE)
                
                if not xml_success:
                    xml_success = timeline.Export(xml_export_path, resolve_instance.EXPORT_FCPXML_1_9, resolve_instance.EXPORT_NONE)
                
            except AttributeError as e:
                logging.warning(f"Export constants not available: {e}")
                try:
                    # Приоритет FCP 7 XML (V5)
                    xml_success = timeline.Export(xml_export_path, 797, 0)  # FCP_7_XML
                    if not xml_success:
                        xml_success = timeline.Export(xml_export_path, 799, 0)  # FCPXML_1_10
                    if not xml_success:
                        xml_success = timeline.Export(xml_export_path, 798, 0)  # FCPXML_1_9
                except Exception as inner_e:
                    logging.error(f"Numeric export failed: {inner_e}")
                    xml_success = False
            
            # 2. Экспортируем субтитры (если есть)
            srt_data = None
            try:
                subtitle_tracks_count = timeline.GetTrackCount("subtitle")
                if subtitle_tracks_count > 0:
                    logging.info(f"Found {subtitle_tracks_count} subtitle tracks")
                    
                    # Получаем элементы с первой субтитровой дорожки
                    subtitle_items = timeline.GetItemListInTrack("subtitle", 1)
                    if subtitle_items:
                        logging.info(f"Found {len(subtitle_items)} subtitle items")
                        
                        # Создаем SRT контент
                        srt_content = self._create_srt_from_subtitle_items(subtitle_items, timeline)
                        
                        if srt_content:
                            with open(srt_export_path, 'w', encoding='utf-8') as f:
                                f.write(srt_content)
                            srt_data = srt_export_path
                            logging.info(f"Subtitles exported to: {srt_export_path}")
                        else:
                            logging.warning("No subtitle content found")
                    else:
                        logging.warning("No subtitle items found on track 1")
                else:
                    logging.info("No subtitle tracks found in timeline")
                    
            except Exception as e:
                logging.warning(f"Error exporting subtitles: {e}")
            
            # 3. Возвращаем результаты
            if xml_success:
                logging.info(f"Timeline exported successfully to: {xml_export_path}")
                self.xml_path = xml_export_path
                return True, xml_export_path, srt_data
            else:
                # Проверяем, был ли файл создан после ручного сохранения
                import time
                logging.info("Checking if XML file was created manually...")
                
                # Ждем несколько секунд для завершения ручного сохранения
                for i in range(10):  # Ждем до 10 секунд
                    if os.path.exists(xml_export_path):
                        logging.info(f"XML file found after manual save: {xml_export_path}")
                        self.xml_path = xml_export_path
                        return True, xml_export_path, srt_data
                    time.sleep(1)
                
                logging.warning("XML export requires manual confirmation:")
                logging.warning(f"Please save to: {xml_export_path}")
                # Возвращаем путь для ручного сохранения, но success=False
                return False, xml_export_path, srt_data
                
        except Exception as e:
            logging.error(f"Error exporting timeline and subtitles: {e}")
            return False, None, None

    def _create_srt_from_subtitle_items(self, subtitle_items, timeline):
        """Создает SRT контент из элементов субтитров."""
        try:
            fps = float(timeline.GetSetting("timelineFrameRate") or 25.0)
            srt_entries = []
            
            for i, item in enumerate(subtitle_items, 1):
                # Получаем временные метки
                start_frame = item.GetStart()
                end_frame = item.GetEnd()
                
                # Конвертируем в секунды
                start_seconds = start_frame / fps
                end_seconds = end_frame / fps
                
                # Форматируем время для SRT
                start_time = self._seconds_to_srt_time(start_seconds)
                end_time = self._seconds_to_srt_time(end_seconds)
                
                # Получаем текст субтитра
                text = f"Subtitle {i}"  # По умолчанию
                
                # Пытаемся получить реальный текст разными способами
                try:
                    # Метод 1: Прямой вызов GetText()
                    if hasattr(item, 'GetText') and callable(getattr(item, 'GetText')):
                        subtitle_text = item.GetText()
                        if subtitle_text and isinstance(subtitle_text, str) and subtitle_text.strip():
                            text = subtitle_text.strip()
                            logging.debug(f"Got text via GetText(): {text[:50]}...")
                    
                    # Метод 2: GetProperty с разными ключами
                    elif hasattr(item, 'GetProperty'):
                        for prop_key in ['Text', 'text', 'content', 'subtitle', 'caption']:
                            try:
                                subtitle_text = item.GetProperty(prop_key)
                                if subtitle_text and isinstance(subtitle_text, str) and subtitle_text.strip():
                                    text = subtitle_text.strip()
                                    logging.debug(f"Got text via GetProperty('{prop_key}'): {text[:50]}...")
                                    break
                            except:
                                continue
                    
                    # Метод 3: Проверяем все доступные свойства
                    elif hasattr(item, 'GetProperty'):
                        try:
                            # Получаем все свойства без параметра
                            all_props = item.GetProperty()
                            if isinstance(all_props, dict):
                                for key, value in all_props.items():
                                    if isinstance(value, str) and value.strip() and len(value) > 3:
                                        text = value.strip()
                                        logging.debug(f"Got text from property '{key}': {text[:50]}...")
                                        break
                        except:
                            pass
                    
                    # Метод 4: GetName как последний fallback
                    if text == f"Subtitle {i}" and hasattr(item, 'GetName'):
                        try:
                            subtitle_text = item.GetName()
                            if subtitle_text and isinstance(subtitle_text, str) and subtitle_text.strip():
                                name_text = subtitle_text.strip()
                                if name_text != f"Subtitle {i}" and len(name_text) > 3:
                                    text = name_text
                                    logging.debug(f"Got text via GetName(): {text[:50]}...")
                        except:
                            pass
                            
                except Exception as e:
                    logging.warning(f"Error getting text for subtitle item {i}: {e}")
                
                # Логируем результат для первых нескольких элементов
                if i <= 5:
                    logging.info(f"Subtitle {i}: '{text}' ({start_time} --> {end_time})")
                
                # Создаем SRT запись
                srt_entry = f"{i}\n{start_time} --> {end_time}\n{text}\n\n"
                srt_entries.append(srt_entry)
            
            return ''.join(srt_entries)
            
        except Exception as e:
            logging.error(f"Error creating SRT from subtitle items: {e}")
            return None

    def _seconds_to_srt_time(self, seconds):
        """Конвертирует секунды в формат времени SRT."""
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millisecs = int((seconds % 1) * 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{millisecs:03d}"

    def _get_timeline_start_time(self):
        """Получает стартовое время таймлайна из XML."""
        try:
            # Ищем timecode в sequence
            sequence = self.root.find('sequence')
            if sequence is not None:
                timecode = sequence.find('timecode')
                if timecode is not None:
                    # Ищем string элемент с таймкодом
                    timecode_string = timecode.find('string')
                    if timecode_string is not None:
                        timecode_str = timecode_string.text
                        logging.info(f"Found timeline timecode: {timecode_str}")
                        
                        # Парсим таймкод формата HH:MM:SS:FF
                        return self._parse_timecode_to_seconds(timecode_str)
            
            logging.warning("Timeline timecode not found, using 0.0")
            return 0.0
            
        except Exception as e:
            logging.error(f"Error getting timeline start time: {e}")
            return 0.0

    def _parse_timecode_to_seconds(self, timecode_str):
        """Конвертирует таймкод HH:MM:SS:FF в секунды."""
        try:
            # Разбираем таймкод формата "01:00:00:00"
            parts = timecode_str.split(':')
            if len(parts) == 4:
                hours = int(parts[0])
                minutes = int(parts[1])
                seconds = int(parts[2])
                frames = int(parts[3])
                
                # Конвертируем в секунды
                total_seconds = hours * 3600 + minutes * 60 + seconds + frames / self.fps
                
                logging.info(f"Parsed timecode {timecode_str} = {total_seconds:.2f} seconds")
                return total_seconds
            else:
                logging.warning(f"Invalid timecode format: {timecode_str}")
                return 0.0
                
        except Exception as e:
            logging.error(f"Error parsing timecode {timecode_str}: {e}")
            return 0.0

    def _find_target_audio_track(self, base_clip_name: str = None):
        """Находит целевую аудио дорожку и клип для разрезания."""
        audio_tracks = self.root.findall('.//audio/track')
        
        logging.info(f"=== SEARCHING FOR TARGET AUDIO TRACK ===")
        logging.info(f"Looking for clip name: {base_clip_name}")
        logging.info(f"Found {len(audio_tracks)} audio tracks")
        
        # Сначала ищем точное совпадение по имени
        for track_idx, track in enumerate(audio_tracks):
            clipitems = track.findall('clipitem')
            logging.info(f"Track {track_idx + 1}: {len(clipitems)} clips")
            
            for clip_idx, clipitem in enumerate(clipitems):
                clip = TimelineClip(clipitem, self.fps)
                logging.info(f"  Clip {clip_idx + 1}: '{clip.name}' ({clip.start_time:.2f}s - {clip.end_time:.2f}s, duration: {clip.get_duration_seconds():.2f}s)")
                
                # Ищем клип по имени
                if base_clip_name and base_clip_name in clip.name:
                    logging.info(f"✅ Found target clip by name: '{clip.name}' on track {track_idx + 1}")
                    return track, clip
        
        # Если не найден по имени, ищем по ключевым словам
        for track_idx, track in enumerate(audio_tracks):
            for clipitem in track.findall('clipitem'):
                clip = TimelineClip(clipitem, self.fps)
                if any(keyword in clip.name.lower() for keyword in ["21.08.2025", "audio", "main"]):
                    logging.info(f"✅ Found target clip by keyword: '{clip.name}' on track {track_idx + 1}")
                    return track, clip
        
        # Если не найден, берем самый длинный аудио клип
        longest_clip = None
        longest_track = None
        max_duration = 0
        
        for track in audio_tracks:
            for clipitem in track.findall('clipitem'):
                clip = TimelineClip(clipitem, self.fps)
                if clip.get_duration_seconds() > max_duration:
                    max_duration = clip.get_duration_seconds()
                    longest_clip = clip
                    longest_track = track
        
        if longest_clip:
            logging.info(f"✅ Using longest clip as fallback: '{longest_clip.name}' (duration: {max_duration:.2f}s)")
        else:
            logging.error("❌ No audio clips found!")
        
        return longest_track, longest_clip

    def _split_audio_track(self, track, original_clip, cut_ranges):
        """Разрезает аудио дорожку на активные и деактивированные части."""
        active_clips = []
        disabled_clips = []
        
        # Конвертируем cut_ranges в абсолютные временные метки (секунды от начала таймлайна)
        cut_times = []
        for cut_range in cut_ranges:
            # cut_range уже содержит время с учетом timeline offset после синхронизации
            cut_times.append((cut_range['start'], cut_range['end']))
        
        logging.info("=== AUDIO TRACK SPLITTING DEBUG ===")
        logging.info(f"Timeline start time: {self.timeline_start_time:.2f}s")
        logging.info(f"Processing {len(cut_times)} cut ranges:")
        for i, (start, end) in enumerate(cut_times[:5]):  # Показываем первые 5
            logging.info(f"  Cut range {i+1}: {start:.2f}s - {end:.2f}s")
        
        # Получаем границы оригинального клипа в секундах
        clip_start_time = original_clip.start_time
        clip_end_time = original_clip.end_time
        clip_duration = clip_end_time - clip_start_time
        
        logging.info(f"=== TARGET CLIP ANALYSIS ===")
        logging.info(f"Target clip: '{original_clip.name}'")
        logging.info(f"Timeline position: {clip_start_time:.2f}s - {clip_end_time:.2f}s")
        logging.info(f"Duration: {clip_duration:.2f}s")
        logging.info(f"Source timing: {original_clip.in_frame} - {original_clip.out_frame} frames")
        
        # Создаем список всех точек разреза в секундах
        cut_points = [clip_start_time]  # Начало клипа
        
        logging.info(f"=== CUT POINTS ANALYSIS ===")
        logging.info(f"Clip boundaries: {clip_start_time:.2f}s - {clip_end_time:.2f}s")
        
        points_added = 0
        for start_time, end_time in cut_times:
            # Проверяем, попадают ли точки разреза в границы клипа
            if clip_start_time <= start_time <= clip_end_time:
                cut_points.append(start_time)
                points_added += 1
                logging.info(f"  Added cut start: {start_time:.2f}s")
            else:
                logging.warning(f"  Cut start {start_time:.2f}s is outside clip boundaries")
                
            if clip_start_time <= end_time <= clip_end_time:
                cut_points.append(end_time)
                points_added += 1
                logging.info(f"  Added cut end: {end_time:.2f}s")
            else:
                logging.warning(f"  Cut end {end_time:.2f}s is outside clip boundaries")
        
        cut_points.append(clip_end_time)  # Конец клипа
        cut_points = sorted(list(set(cut_points)))  # Убираем дубликаты и сортируем
        
        logging.info(f"Total cut points: {len(cut_points)} (added {points_added} from cut ranges)")
        logging.info(f"Cut points: {[f'{p:.2f}s' for p in cut_points]}")
        
        if len(cut_points) <= 2:
            logging.warning("⚠️  Only start/end points - no actual cuts will be made!")
        
        # Создаем клипы между точками разреза
        clip_id_counter = 0
        
        for i in range(len(cut_points) - 1):
            segment_start_time = cut_points[i]
            segment_end_time = cut_points[i + 1]
            
            if segment_start_time >= segment_end_time:
                continue
            
            # Определяем, является ли этот сегмент вырезанным
            is_cut = False
            for start_time, end_time in cut_times:
                # Проверяем пересечение сегмента с диапазоном вырезания
                # Сегмент считается вырезанным, если он ПОЛНОСТЬЮ попадает в диапазон
                segment_center = (segment_start_time + segment_end_time) / 2
                if start_time <= segment_center <= end_time:
                    is_cut = True
                    logging.info(f"  Segment {segment_start_time:.2f}-{segment_end_time:.2f} marked as CUT (center {segment_center:.2f} in range {start_time:.2f}-{end_time:.2f})")
                    break
            
            if not is_cut:
                logging.info(f"  Segment {segment_start_time:.2f}-{segment_end_time:.2f} marked as ACTIVE")
            
            # Создаем новый клип для этого сегмента
            new_clip = self._create_clip_segment_from_time(
                original_clip, segment_start_time, segment_end_time, clip_id_counter, is_cut
            )
            
            if is_cut:
                disabled_clips.append(new_clip)
                logging.info(f"🔴 Disabled segment {clip_id_counter}: {segment_start_time:.2f}s - {segment_end_time:.2f}s (duration: {segment_end_time - segment_start_time:.2f}s)")
            else:
                active_clips.append(new_clip)
                logging.info(f"🟢 Active segment {clip_id_counter}: {segment_start_time:.2f}s - {segment_end_time:.2f}s (duration: {segment_end_time - segment_start_time:.2f}s)")
            
            clip_id_counter += 1
        
        return active_clips, disabled_clips

    def _create_clip_segment(self, original_clip, start_frame, end_frame, clip_id, is_disabled):
        """Создает новый сегмент клипа."""
        # Создаем новый clipitem элемент
        new_clip = ET.Element('clipitem')
        new_clip.set('id', f"{original_clip.id}_segment_{clip_id}")
        
        # Копируем основные свойства
        ET.SubElement(new_clip, 'name').text = original_clip.name
        ET.SubElement(new_clip, 'duration').text = str(end_frame - start_frame)
        
        # Rate
        rate = ET.SubElement(new_clip, 'rate')
        ET.SubElement(rate, 'timebase').text = str(int(self.fps))
        ET.SubElement(rate, 'ntsc').text = 'FALSE'
        
        # Временные метки на таймлайне
        ET.SubElement(new_clip, 'start').text = str(start_frame)
        ET.SubElement(new_clip, 'end').text = str(end_frame)
        ET.SubElement(new_clip, 'enabled').text = 'FALSE' if is_disabled else 'TRUE'
        
        # Source timing (относительно оригинального файла)
        source_offset = start_frame - original_clip.start_frame
        source_in = original_clip.in_frame + source_offset
        source_out = source_in + (end_frame - start_frame)
        ET.SubElement(new_clip, 'in').text = str(source_in)
        ET.SubElement(new_clip, 'out').text = str(source_out)
        
        # Ссылка на тот же файл
        file_ref = ET.SubElement(new_clip, 'file')
        file_ref.set('id', original_clip.element.find('file').get('id'))
        
        # Source track
        if original_clip.element.find('sourcetrack') is not None:
            sourcetrack = ET.SubElement(new_clip, 'sourcetrack')
            ET.SubElement(sourcetrack, 'mediatype').text = 'audio'
            ET.SubElement(sourcetrack, 'trackindex').text = '1'
        
        # Копируем фильтры
        for filter_elem in original_clip.element.findall('filter'):
            new_filter = ET.Element('filter')
            # Копируем все атрибуты и дочерние элементы
            for child in filter_elem:
                new_filter.append(child)
            new_clip.append(new_filter)
        
        ET.SubElement(new_clip, 'comments')
        
        return new_clip

    def _create_clip_segment_from_time(self, original_clip, start_time, end_time, clip_id, is_disabled):
        """Создает новый сегмент клипа из временных меток в секундах."""
        # Конвертируем время в кадры
        start_frame = int(start_time * self.fps)
        end_frame = int(end_time * self.fps)
        
        # Создаем новый clipitem элемент
        new_clip = ET.Element('clipitem')
        new_clip.set('id', f"{original_clip.id}_segment_{clip_id}")
        
        # Копируем основные свойства
        ET.SubElement(new_clip, 'name').text = original_clip.name
        ET.SubElement(new_clip, 'duration').text = str(end_frame - start_frame)
        
        # Rate - копируем из оригинала
        original_rate = original_clip.element.find('rate')
        if original_rate is not None:
            rate = ET.SubElement(new_clip, 'rate')
            for child in original_rate:
                rate.append(child)
        else:
            rate = ET.SubElement(new_clip, 'rate')
            ET.SubElement(rate, 'timebase').text = str(int(self.fps))
            ET.SubElement(rate, 'ntsc').text = 'FALSE'
        
        # Временные метки на таймлайне
        ET.SubElement(new_clip, 'start').text = str(start_frame)
        ET.SubElement(new_clip, 'end').text = str(end_frame)
        ET.SubElement(new_clip, 'enabled').text = 'FALSE' if is_disabled else 'TRUE'
        
        # Source timing (относительно оригинального файла)
        # Вычисляем смещение от начала оригинального клипа
        time_offset = start_time - original_clip.start_time
        source_in = original_clip.in_frame + int(time_offset * self.fps)
        source_out = source_in + (end_frame - start_frame)
        ET.SubElement(new_clip, 'in').text = str(source_in)
        ET.SubElement(new_clip, 'out').text = str(source_out)
        
        # Ссылка на тот же файл - копируем полностью
        original_file = original_clip.element.find('file')
        if original_file is not None:
            file_ref = ET.SubElement(new_clip, 'file')
            file_ref.set('id', original_file.get('id'))
            # Копируем все дочерние элементы файла
            for child in original_file:
                # Создаем копию элемента
                new_child = ET.Element(child.tag)
                new_child.text = child.text
                new_child.tail = child.tail
                for attr, value in child.attrib.items():
                    new_child.set(attr, value)
                # Копируем дочерние элементы
                for grandchild in child:
                    new_grandchild = ET.Element(grandchild.tag)
                    new_grandchild.text = grandchild.text
                    new_grandchild.tail = grandchild.tail
                    for attr, value in grandchild.attrib.items():
                        new_grandchild.set(attr, value)
                    new_child.append(new_grandchild)
                file_ref.append(new_child)
        
        # Source track - копируем из оригинала
        original_sourcetrack = original_clip.element.find('sourcetrack')
        if original_sourcetrack is not None:
            sourcetrack = ET.SubElement(new_clip, 'sourcetrack')
            for child in original_sourcetrack:
                new_child = ET.Element(child.tag)
                new_child.text = child.text
                new_child.tail = child.tail
                for attr, value in child.attrib.items():
                    new_child.set(attr, value)
                sourcetrack.append(new_child)
        
        # Копируем все фильтры с корректировкой временных меток
        for filter_elem in original_clip.element.findall('filter'):
            new_filter = ET.Element('filter')
            # Копируем все атрибуты
            for attr, value in filter_elem.attrib.items():
                new_filter.set(attr, value)
            
            # Копируем все дочерние элементы
            for child in filter_elem:
                new_child = ET.Element(child.tag)
                new_child.text = child.text
                new_child.tail = child.tail
                for attr, value in child.attrib.items():
                    new_child.set(attr, value)
                
                # Корректируем временные метки фильтра
                if child.tag == 'start':
                    new_child.text = '0'
                elif child.tag == 'end':
                    new_child.text = str(end_frame - start_frame)
                
                # Копируем дочерние элементы
                for grandchild in child:
                    new_child.append(grandchild)
                
                new_filter.append(new_child)
            
            new_clip.append(new_filter)
        
        # Добавляем пустой comments элемент
        ET.SubElement(new_clip, 'comments')
        
        return new_clip

    def _clear_track_clips(self, track, clip_name):
        """Удаляет все клипы с указанным именем из дорожки."""
        clips_to_remove = []
        for clipitem in track.findall('clipitem'):
            name_elem = clipitem.find('name')
            if name_elem is not None and clip_name in name_elem.text:
                clips_to_remove.append(clipitem)
        
        for clip in clips_to_remove:
            track.remove(clip)

    def _find_or_create_disabled_track(self):
        """Находит пустую аудио дорожку или создает новую для деактивированных клипов."""
        audio_section = self.root.find('.//audio')
        audio_tracks = audio_section.findall('track')
        
        logging.info(f"=== DISABLED TRACK SEARCH ===")
        logging.info(f"Found {len(audio_tracks)} existing audio tracks")
        
        # Ищем пустую дорожку
        for i, track in enumerate(audio_tracks):
            clipitems = track.findall('clipitem')
            logging.info(f"Track {i+1}: {len(clipitems)} clips")
            if len(clipitems) == 0:
                logging.info(f"✅ Using empty track {i+1} for disabled clips")
                return track
        
        # Создаем новую дорожку
        logging.info("🆕 Creating new track for disabled clips")
        new_track = ET.SubElement(audio_section, 'track')
        ET.SubElement(new_track, 'enabled').text = 'TRUE'
        ET.SubElement(new_track, 'locked').text = 'FALSE'
        
        logging.info(f"✅ Created new track (total tracks now: {len(audio_tracks) + 1})")
        return new_track

    def import_timeline_via_resolve_api(self, resolve_instance, xml_path: str = None) -> bool:
        """Импортирует XML таймлайн через DaVinci Resolve API."""
        try:
            if not resolve_instance:
                logging.error("Resolve instance not available")
                return False
                
            if not xml_path:
                xml_path = self.xml_path
                
            if not os.path.exists(xml_path):
                logging.error(f"XML file not found: {xml_path}")
                return False
                
            project_manager = resolve_instance.GetProjectManager()
            project = project_manager.GetCurrentProject()
            media_pool = project.GetMediaPool()
            
            # Используем правильный метод из документации:
            # ImportTimelineFromFile(filePath, {importOptions}) --> Timeline
            # Создает таймлайн на основе параметров в файле (AAF/EDL/XML/FCPXML/DRT/ADL/OTIO)
            
            import_options = {
                "timelineName": os.path.basename(xml_path).replace('.xml', '_imported'),
                "importSourceClips": True,
                "sourceClipsPath": os.path.dirname(xml_path)
            }
            
            try:
                # Основной метод импорта из документации
                imported_timeline = media_pool.ImportTimelineFromFile(xml_path, import_options)
                
                if imported_timeline:
                    logging.info(f"Timeline imported successfully: {imported_timeline.GetName()}")
                    return True
                else:
                    logging.warning("ImportTimelineFromFile returned None")
                    
            except Exception as e:
                logging.warning(f"ImportTimelineFromFile failed: {e}")
            
            # Альтернативный метод: ImportIntoTimeline для существующего таймлайна
            try:
                current_timeline = project.GetCurrentTimeline()
                if current_timeline:
                    success = current_timeline.ImportIntoTimeline(xml_path, import_options)
                    if success:
                        logging.info(f"Timeline content imported into existing timeline")
                        return True
                    else:
                        logging.warning("ImportIntoTimeline returned False")
            except Exception as e:
                logging.warning(f"ImportIntoTimeline failed: {e}")
            
            # Если автоматический импорт не сработал
            logging.warning("Automatic import failed. Please import timeline manually:")
            logging.warning(f"File -> Import -> Timeline -> {xml_path}")
            logging.warning("Or drag and drop the XML file into the Media Pool")
            return False
                
        except Exception as e:
            logging.error(f"Error importing timeline via Resolve API: {e}")
            return False

def sync_srt_with_timeline(srt_elements: List[text_analyzer.TextElement], 
                          timeline_manager: TimelineXMLManager, 
                          target_audio_name: str = None) -> List[text_analyzer.TextElement]:
    """Синхронизирует SRT элементы с таймлайном, корректируя временные метки."""
    
    logging.info("=== SRT SYNCHRONIZATION DEBUG ===")
    logging.info(f"Timeline start time: {timeline_manager.timeline_start_time:.2f}s")
    logging.info(f"Target audio name: {target_audio_name}")
    
    if srt_elements:
        srt_start = min(el.start_time for el in srt_elements)
        srt_end = max(el.end_time for el in srt_elements)
        logging.info(f"SRT time range: {srt_start:.2f}s - {srt_end:.2f}s")
    
    timeline_offset = timeline_manager.timeline_start_time  # 3600 сек для 01:00:00:00
    
    synced_elements = []
    for element in srt_elements:
        # Вычитаем offset, чтобы получить время относительно кадра 0
        adjusted_start = element.start_time - timeline_offset
        adjusted_end = element.end_time - timeline_offset
        
        # Проверяем на отрицательные значения (на всякий случай)
        if adjusted_start < 0 or adjusted_end < 0:
            logging.warning(f"Negative time after offset: {element.value} ({adjusted_start:.2f}-{adjusted_end:.2f}) - skipping")
            continue
        
        synced_element = text_analyzer.TextElement(
            element.value,
            element.type,
            adjusted_start,
            adjusted_end,
            parent_clip=None
        )
        synced_element.cut = element.cut
        synced_element.is_filler = element.is_filler
        synced_element.is_repetition = element.is_repetition
        synced_elements.append(synced_element)
    
    logging.info(f"Applied timeline offset: -{timeline_offset:.2f}s (SRT now relative to timeline frame 0)")
    
    if synced_elements:
        synced_start = min(el.start_time for el in synced_elements)
        synced_end = max(el.end_time for el in synced_elements)
        logging.info(f"Final time range: {synced_start:.2f}s - {synced_end:.2f}s")
        
        # Конвертируем в таймкод для проверки
        start_hours = int(synced_start // 3600)
        start_minutes = int((synced_start % 3600) // 60)
        start_secs = synced_start % 60
        logging.info(f"Start timecode (relative): 00:{start_minutes:02d}:{start_secs:05.2f} (should map to 01:xx:xx in Resolve)")
    
    return synced_elements