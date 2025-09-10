import re
import difflib # Для сравнения последовательностей

class TextElement:
    def __init__(self, value, type, start_time, end_time, parent_clip=None):
        self.value = value
        self.type = type
        self.start_time = start_time
        self.end_time = end_time
        self.cut = False
        self.is_filler = False
        self.is_repetition = False
        self.marked_for_timeline = False  # Новое поле для маркеров
        self.parent_clip = parent_clip

def parse_srt(file_path):
    elements = []
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()

    blocks = content.strip().split('\n\n')
    for block in blocks:
        lines = block.split('\n')
        if len(lines) < 3:
            continue

        time_str = lines[1]
        start_time_str, end_time_str = time_str.split(' --> ')

        start_time_ms = time_to_ms(start_time_str)
        end_time_ms = time_to_ms(end_time_str)

        text = ' '.join(lines[2:])
        # Удаляем HTML-теги, такие как <b> и </b>
        text = re.sub(r'<[^>]+>', '', text)

        words = text.split()
        num_words = len(words)
        if num_words > 0:
            word_duration_ms = (end_time_ms - start_time_ms) / num_words
            for i, word in enumerate(words):
                word_start_time = (start_time_ms + i * word_duration_ms) / 1000
                word_end_time = (start_time_ms + (i + 1) * word_duration_ms) / 1000
                elements.append(TextElement(word, "text", word_start_time, word_end_time))

    return elements

def time_to_ms(time_str):
    h, m, s_ms = time_str.split(':')
    s, ms = s_ms.split(',')
    return int(h) * 3600000 + int(m) * 60000 + int(s) * 1000 + int(ms)

def normalize_word(word):
    """Нормализует слово для сравнения (аналог normalizeWord из JS)."""
    # Удаляем пунктуацию и приводим к нижнему регистру.
    # Дефис не нужно экранировать в strip().
    return word.lower().strip(".,/#!$%^&*;:{}=-_`~()")

def find_fillers(elements, fillers):
    """Находит и помечает слова-паразиты."""
    for el in elements:
        # Нормализуем слово для сравнения, используя единую функцию
        normalized_word = normalize_word(el.value)
        if normalized_word in fillers:
            el.cut = True
            el.is_filler = True

PUNCTUATIONS_FOR_BREAKING_PATTERNS = ['.', ',', '!', '?']

def break_elements_to_patterns(elements):
    """Разбивает элементы на паттерны (аналог breakElementsToPatterns из JS)."""
    current_pattern_indices = []
    for i, el in enumerate(elements):
        if el.type != 'text':
            # Если это пунктуация, которая должна разбивать паттерны
            if el.value in PUNCTUATIONS_FOR_BREAKING_PATTERNS:
                if current_pattern_indices: # Если есть что отдавать
                    yield current_pattern_indices
                current_pattern_indices = [] # Начинаем новый паттерн
            continue # Пропускаем нетекстовые элементы, если они не разделители
        
        # Возвращаем эту логику, так как она, похоже, была важна для правильного разбиения на паттерны
        word_exist_in_current_pattern = any(elements[j].value == el.value for j in current_pattern_indices)
        if word_exist_in_current_pattern:
            if current_pattern_indices:
                yield current_pattern_indices
            current_pattern_indices = []
        
        current_pattern_indices.append(i)
    
    if current_pattern_indices:
        yield current_pattern_indices

def get_pattern_largest_similarity(elements, pattern_indices, next_pattern_indices):
    """Находит наибольшее сходство между двумя паттернами (аналог getPatternLargestSimilarity из JS)."""
    pattern_words = [normalize_word(elements[idx].value) for idx in pattern_indices]
    next_pattern_words = [normalize_word(elements[idx].value) for idx in next_pattern_indices]

    s = difflib.SequenceMatcher(None, pattern_words, next_pattern_words)
    opcodes = s.get_opcodes()

    longest_match_len = 0
    longest_match_start_in_pattern = 0

    for tag, i1, i2, j1, j2 in opcodes:
        if tag == 'equal':
            length = i2 - i1
            if length > longest_match_len:
                longest_match_len = length
                longest_match_start_in_pattern = i1 # i1 - это начало в первом паттерне

    num_repeating_words = longest_match_len
    percentage_repeating = num_repeating_words / len(pattern_words) if len(pattern_words) > 0 else 0.0
    
    similar_words_indices = pattern_indices[longest_match_start_in_pattern : longest_match_start_in_pattern + longest_match_len]

    is_repetition_at_the_end_of_pattern = (similar_words_indices and similar_words_indices[-1] == pattern_indices[-1])

    is_first_similar_word_is_first_word_in_next_pattern = False
    if similar_words_indices and next_pattern_indices:
        first_similar_word_el = elements[similar_words_indices[0]]
        first_word_in_next_pattern_el = elements[next_pattern_indices[0]]
        is_first_similar_word_is_first_word_in_next_pattern = (first_similar_word_el.value == first_word_in_next_pattern_el.value)

    return {
        "numRepeatingWords": num_repeating_words,
        "percentageRepeating": percentage_repeating,
        "isRepetitionAtTheEndOfPattern": is_repetition_at_the_end_of_pattern,
        "isFirstSimliarWordIsFirstWordInNextPattern": is_first_similar_word_is_first_word_in_next_pattern,
        "similarWordsIndices": similar_words_indices,
    }

class Config:
    def __init__(self, normal_similarity_threshold, definition_of_many_repeating_words):
        self.normalSimilarityThreshold = normal_similarity_threshold
        self.definitionOfManyRepeatingWords = definition_of_many_repeating_words

DEFAULT_CONFIG = Config(
    normal_similarity_threshold=0.4,
    definition_of_many_repeating_words=4
)

def decide_if_repetition_should_be_cut(pattern_comparison_data, config):
    """Решает, нужно ли вырезать повторение (аналог decideIfRepetitionShouldBeCut из JS)."""
    if pattern_comparison_data["numRepeatingWords"] <= 1:
        return False

    is_passing_threshold = pattern_comparison_data["percentageRepeating"] >= config.normalSimilarityThreshold

    condition_A = (
        is_passing_threshold and
        pattern_comparison_data["isRepetitionAtTheEndOfPattern"] and
        pattern_comparison_data["isFirstSimliarWordIsFirstWordInNextPattern"]
    )

    condition_B = pattern_comparison_data["numRepeatingWords"] >= config.definitionOfManyRepeatingWords

    return condition_A or condition_B

def find_improved_repetitions(elements, 
                            min_similarity_threshold=0.7,
                            min_repetition_length=3,
                            context_window=8,
                            gap_tolerance=2):
    """
    Оптимизированный алгоритм поиска повторов.
    
    Args:
        elements: Список текстовых элементов
        min_similarity_threshold: Минимальный порог схожести (0.0-1.0)
        min_repetition_length: Минимальная длина повторяющейся фразы в словах
        context_window: Размер окна контекста для анализа
        gap_tolerance: Допустимое количество "чужих" слов между повторами
    """
    
    # Создаем список нормализованных слов с их индексами
    normalized_words = []
    word_indices = []
    
    for i, el in enumerate(elements):
        if el.type == 'text':
            normalized_word = normalize_word(el.value)
            if normalized_word:  # Пропускаем пустые слова
                normalized_words.append(normalized_word)
                word_indices.append(i)
    
    if len(normalized_words) < min_repetition_length * 2:
        return
    
    # Ищем повторяющиеся последовательности (оптимизированно)
    found_repetitions = []
    processed_starts = set()  # Избегаем дублирования
    
    # Ограничиваем поиск для производительности
    max_search_length = min(len(normalized_words), 200)  # Ограничиваем область поиска
    
    for start_idx in range(min(len(normalized_words) - min_repetition_length, max_search_length)):
        if start_idx in processed_starts:
            continue
            
        # Ограничиваем длину паттерна для быстроты
        max_length = min(context_window, len(normalized_words) - start_idx, 6)  # Максимум 6 слов
        
        for length in range(min_repetition_length, max_length + 1):
            pattern = normalized_words[start_idx:start_idx + length]
            
            # Ищем только точные совпадения для быстроты
            pattern_str = ' '.join(pattern)
            
            # Ищем повторения этого паттерна дальше по тексту
            search_limit = min(len(normalized_words) - length + 1, start_idx + 100)  # Ограничиваем область поиска
            
            for search_start in range(start_idx + length, search_limit):
                candidate = normalized_words[search_start:search_start + length]
                candidate_str = ' '.join(candidate)
                
                # Проверяем точное совпадение
                if pattern_str == candidate_str:
                    # Нашли точное повторение
                    original_start = word_indices[start_idx]
                    original_end = word_indices[start_idx + length - 1]
                    repeat_start = word_indices[search_start]
                    repeat_end = word_indices[search_start + length - 1]
                    
                    found_repetitions.append({
                        'original_range': (original_start, original_end),
                        'repeat_range': (repeat_start, repeat_end),
                        'length': length,
                        'similarity': 1.0,
                        'pattern': pattern
                    })
                    
                    # Помечаем как обработанные
                    processed_starts.add(start_idx)
                    processed_starts.add(search_start)
                    break  # Найден повтор, переходим к следующему паттерну
    
    # Применяем найденные повторения
    _apply_best_repetitions(elements, found_repetitions)

def _calculate_fuzzy_similarity(pattern1, pattern2, gap_tolerance):
    """Вычисляет схожесть двух паттернов с учетом возможных пропусков."""
    if len(pattern1) != len(pattern2):
        return 0.0
    
    matches = 0
    gaps = 0
    
    for i in range(len(pattern1)):
        if pattern1[i] == pattern2[i]:
            matches += 1
        else:
            gaps += 1
            if gaps > gap_tolerance:
                break
    
    return matches / len(pattern1) if len(pattern1) > 0 else 0.0

def _apply_best_repetitions(elements, repetitions):
    """Применяет найденные повторения, выбирая лучшие варианты."""
    # Сортируем по качеству: сначала по схожести, потом по длине
    repetitions.sort(key=lambda x: (x['similarity'], x['length']), reverse=True)
    
    # Отслеживаем уже обработанные элементы
    processed_indices = set()
    
    for rep in repetitions:
        original_start, original_end = rep['original_range']
        repeat_start, repeat_end = rep['repeat_range']
        
        # Проверяем, не пересекаются ли с уже обработанными
        original_indices = set(range(original_start, original_end + 1))
        repeat_indices = set(range(repeat_start, repeat_end + 1))
        
        if original_indices.intersection(processed_indices) or repeat_indices.intersection(processed_indices):
            continue
        
        # Определяем, какую часть вырезать (обычно более раннюю)
        if _should_cut_original(elements, rep):
            # Вырезаем оригинал
            for i in range(original_start, original_end + 1):
                if i < len(elements):
                    elements[i].cut = True
                    elements[i].is_repetition = True
            processed_indices.update(original_indices)
        else:
            # Вырезаем повтор
            for i in range(repeat_start, repeat_end + 1):
                if i < len(elements):
                    elements[i].cut = True
                    elements[i].is_repetition = True
            processed_indices.update(repeat_indices)

def _should_cut_original(elements, repetition):
    """Определяет, следует ли вырезать оригинал или повтор."""
    original_start, original_end = repetition['original_range']
    repeat_start, repeat_end = repetition['repeat_range']
    
    # Анализируем контекст вокруг повторений
    original_context_quality = _analyze_context_quality(elements, original_start, original_end)
    repeat_context_quality = _analyze_context_quality(elements, repeat_start, repeat_end)
    
    # Если контекст повтора лучше, вырезаем оригинал
    if repeat_context_quality > original_context_quality:
        return True
    
    # По умолчанию вырезаем более ранний фрагмент (оригинал)
    return True

def _analyze_context_quality(elements, start, end, window=3):
    """Анализирует качество контекста вокруг фрагмента."""
    quality_score = 0.0
    
    # Проверяем контекст до фрагмента
    before_start = max(0, start - window)
    before_context = elements[before_start:start]
    
    # Проверяем контекст после фрагмента
    after_end = min(len(elements), end + 1 + window)
    after_context = elements[end + 1:after_end]
    
    # Оцениваем связность контекста
    for context in [before_context, after_context]:
        if len(context) > 0:
            # Проверяем наличие знаков препинания (указывают на завершенность мысли)
            punctuation_count = sum(1 for el in context if any(p in el.value for p in '.!?'))
            quality_score += punctuation_count * 0.3
            
            # Проверяем длину контекста
            quality_score += len(context) * 0.1
    
    return quality_score

def find_repetitions_with_gaps(elements, max_gap_duration=3.0, min_similarity=0.7):
    """
    Находит повторения с учетом длинных пауз между фразами.
    
    Args:
        elements: Список текстовых элементов
        max_gap_duration: Максимальная длительность паузы в секундах
        min_similarity: Минимальная схожесть для считания повтором
    """
    
    # Находим большие паузы в тексте
    gap_positions = []
    for i in range(len(elements) - 1):
        if elements[i].type == 'text' and elements[i + 1].type == 'text':
            gap_duration = elements[i + 1].start_time - elements[i].end_time
            if gap_duration > max_gap_duration:
                gap_positions.append(i + 1)
    
    if not gap_positions:
        return
    
    # Анализируем фрагменты до и после каждой паузы
    for gap_pos in gap_positions:
        # Берем фрагмент до паузы (последние 10-15 слов)
        before_start = max(0, gap_pos - 15)
        before_fragment = elements[before_start:gap_pos]
        
        # Берем фрагмент после паузы (первые 10-15 слов)
        after_end = min(len(elements), gap_pos + 15)
        after_fragment = elements[gap_pos:after_end]
        
        # Ищем схожесть между фрагментами
        similarity = _compare_fragments_with_insertions(before_fragment, after_fragment)
        
        if similarity >= min_similarity:
            # Помечаем более ранний фрагмент для вырезания
            for el in before_fragment:
                if el.type == 'text':
                    el.cut = True
                    el.is_repetition = True

def _compare_fragments_with_insertions(fragment1, fragment2):
    """Сравнивает два фрагмента с учетом возможных вставок."""
    words1 = [normalize_word(el.value) for el in fragment1 if el.type == 'text']
    words2 = [normalize_word(el.value) for el in fragment2 if el.type == 'text']
    
    if not words1 or not words2:
        return 0.0
    
    # Используем алгоритм поиска наибольшей общей подпоследовательности
    matcher = difflib.SequenceMatcher(None, words1, words2)
    
    # Находим все совпадающие блоки
    matching_blocks = matcher.get_matching_blocks()
    
    # Вычисляем общую длину совпадений
    total_matches = sum(block.size for block in matching_blocks)
    
    # Возвращаем отношение совпадений к длине более короткого фрагмента
    return total_matches / min(len(words1), len(words2))

def find_inner_take_repetitions_original(elements):
    """Оригинальный быстрый алгоритм поиска повторений."""
    all_patterns = []
    
    # Создаем нормализованные элементы для сравнения, как в JS
    normalized_elements = [TextElement(normalize_word(el.value), el.type, el.start_time, el.end_time) for el in elements]
    
    for pattern_indices in break_elements_to_patterns(normalized_elements): # Используем нормализованные элементы
        all_patterns.append(pattern_indices)

        if len(all_patterns) < 2:
            continue

        prev_pattern_indices = all_patterns[-2]
        
        # Передаем нормализованные элементы для сравнения
        comparison_data = get_pattern_largest_similarity(normalized_elements, prev_pattern_indices, pattern_indices)

        should_cut = decide_if_repetition_should_be_cut(comparison_data, DEFAULT_CONFIG)

        if should_cut:
            for el_index in prev_pattern_indices:
                elements[el_index].cut = True # Но помечаем оригинальные элементы

def find_inner_take_repetitions(elements):
    """Быстрый и эффективный поиск повторений."""
    if len(elements) < 6:  # Минимум для поиска повторений
        return
    
    # Используем быстрый алгоритм для больших текстов
    if len(elements) > 300:
        find_fast_repetitions(elements)
    elif len(elements) > 100:
        # Для средних текстов используем оригинальный алгоритм
        find_inner_take_repetitions_original(elements)
    else:
        # Для небольших текстов используем более точный алгоритм
        find_improved_repetitions(elements, 
                                min_similarity_threshold=0.7, 
                                min_repetition_length=3,
                                context_window=6,  # Еще больше уменьшили
                                gap_tolerance=1)   # Еще больше уменьшили

def find_fast_repetitions(elements):
    """Быстрый алгоритм поиска повторений для больших текстов."""
    # Создаем словарь нормализованных слов
    word_positions = {}
    normalized_words = []
    
    for i, el in enumerate(elements):
        if el.type == 'text':
            normalized_word = normalize_word(el.value)
            if normalized_word:
                normalized_words.append((normalized_word, i))
                if normalized_word not in word_positions:
                    word_positions[normalized_word] = []
                word_positions[normalized_word].append(i)
    
    # Ищем последовательности из 3-5 слов
    for start_idx in range(len(normalized_words) - 3):
        # Берем короткие последовательности для быстроты
        for seq_len in [3, 4, 5]:
            if start_idx + seq_len > len(normalized_words):
                break
                
            # Создаем паттерн
            pattern = [normalized_words[start_idx + j][0] for j in range(seq_len)]
            pattern_indices = [normalized_words[start_idx + j][1] for j in range(seq_len)]
            
            # Ищем точные совпадения этого паттерна дальше по тексту
            for search_start in range(start_idx + seq_len, len(normalized_words) - seq_len + 1):
                candidate = [normalized_words[search_start + j][0] for j in range(seq_len)]
                
                if pattern == candidate:
                    # Нашли точное повторение
                    candidate_indices = [normalized_words[search_start + j][1] for j in range(seq_len)]
                    
                    # Помечаем первое вхождение для удаления
                    for idx in pattern_indices:
                        if idx < len(elements):
                            elements[idx].cut = True
                            elements[idx].is_repetition = True
                    
                    # Переходим к следующему паттерну
                    break

def find_cross_take_repetitions(last_take_elements, previous_take_elements, params):
    """Находит и помечает повторения между дублями (аналог cutCrossTakesRepetitions из JS)."""
    def get_first_word_index(els):
        for i, el in enumerate(els):
            if el.type == 'text':
                return i
        return -1

    def get_word_idx_first_word_in_prev_take(last_els, prev_els):
        first_word_idx_in_last_take = get_first_word_index(last_els)
        if first_word_idx_in_last_take == -1:
            return -1
        
        last_take_first_word = normalize_word(last_els[first_word_idx_in_last_take].value)

        for i in range(len(prev_els) - 1, -1, -1):
            el = prev_els[i]
            if el.type == 'text' and normalize_word(el.value) == last_take_first_word:
                return i
        return -1

    word_idx_prev_take = get_word_idx_first_word_in_prev_take(last_take_elements, previous_take_elements)

    if word_idx_prev_take == -1:
        return

    prev_take_sentence = [normalize_word(el.value) for el in previous_take_elements[word_idx_prev_take:] if el.type == 'text']

    similarity_counter = 0
    seeing_words = 0

    for i in range(len(last_take_elements)):
        if seeing_words >= len(prev_take_sentence):
            break
        if last_take_elements[i].type == 'text':
            seeing_words += 1
            if normalize_word(last_take_elements[i].value) in prev_take_sentence:
                similarity_counter += 1
    
    if len(prev_take_sentence) > 0 and (similarity_counter / len(prev_take_sentence)) >= params.crossTakesSimilarityThreshold:
        for i in range(word_idx_prev_take, len(previous_take_elements)):
            if previous_take_elements[i].type == 'text':
                previous_take_elements[i].cut = True

def parse_subtitles_from_dvr(subtitle_items, timeline_fps):
    elements = []
    for item in subtitle_items:
        text = item.GetText()
        text = re.sub(r'<[^>]+>', '', text)
        start_frame = item.GetStart()
        end_frame = item.GetEnd()
        start_time_sec = start_frame / timeline_fps
        end_time_sec = end_frame / timeline_fps

        words = text.split()
        num_words = len(words)
        if num_words > 0:
            word_duration = (end_time_sec - start_time_sec) / num_words
            for i, word in enumerate(words):
                word_start_time = start_time_sec + i * word_duration
                word_end_time = start_time_sec + (i + 1) * word_duration
                elements.append(TextElement(word, "text", word_start_time, word_end_time))
    return elements

def get_cut_ranges(elements):
    cut_ranges = []
    current_cut_range = None

    for el in elements:
        if el.cut:
            if current_cut_range is None:
                current_cut_range = {'start': el.start_time, 'end': el.end_time}
            else:
                current_cut_range['end'] = el.end_time
        else:
            if current_cut_range is not None:
                cut_ranges.append(current_cut_range)
                current_cut_range = None

    if current_cut_range is not None:
        cut_ranges.append(current_cut_range)

    return cut_ranges

def find_repetitions_by_anchors(elements, anchors_config):
    """
    Находит повторения используя якорные слова как точки интереса.
    
    Якорные слова - это маркеры, вокруг которых часто происходят повторения:
    - "заново", "еще раз" - указывают на перезапуск фразы
    - "стоп", "подождите" - места пауз и сбоев
    - "вернемся", "итак" - возврат к теме после отвлечения
    
    Алгоритм ищет похожие предложения до и после каждого якорного слова.
    
    Args:
        elements: Список текстовых элементов
        anchors_config: Конфигурация якорных слов из YAML
    """
    try:
        if not anchors_config or not elements:
            return
        
        anchor_words = anchors_config.get('anchor_words', {})
        settings = anchors_config.get('search_settings', {})
        
        # Получаем настройки
        search_window = settings.get('search_window', 20)
        similarity_threshold = settings.get('similarity_threshold', 0.7)
        min_repetition_length = settings.get('min_repetition_length', 3)
        
        # Собираем все якорные слова
        all_anchors = []
        for category, words in anchor_words.items():
            all_anchors.extend([normalize_word(word) for word in words])
        
        # Находим позиции якорных слов
        anchor_positions = []
        for i, el in enumerate(elements):
            if el.type == 'text':
                normalized_word = normalize_word(el.value)
                if normalized_word in all_anchors:
                    anchor_positions.append(i)
        
        # Анализируем области между якорными словами
        for i in range(len(anchor_positions) - 1):
            current_anchor = anchor_positions[i]
            next_anchor = anchor_positions[i + 1]
            
            # Берем текст после первого якоря до второго якоря
            first_segment_start = current_anchor + 1
            first_segment_end = min(current_anchor + search_window, next_anchor)
            
            # Берем текст после второго якоря
            second_segment_start = next_anchor + 1
            second_segment_end = min(next_anchor + search_window, len(elements))
            
            # Сравниваем эти два сегмента
            _compare_segments_after_anchors(elements, 
                                          first_segment_start, first_segment_end,
                                          second_segment_start, second_segment_end,
                                          similarity_threshold, min_repetition_length)
    
    except Exception as e:
        import logging
        logging.error(f"Ошибка в find_repetitions_by_anchors: {e}")
        # Не прерываем выполнение, просто логируем ошибку

def _find_repetitions_in_window(elements, start_pos, end_pos, anchor_pos, 
                               similarity_threshold, min_repetition_length):
    """Ищет повторения в заданном окне вокруг якорного слова."""
    
    # Разделяем область на "до якоря" и "после якоря"
    before_anchor = elements[start_pos:anchor_pos]
    after_anchor = elements[anchor_pos + 1:end_pos]
    
    # Извлекаем только текстовые элементы
    before_words = [(i + start_pos, el) for i, el in enumerate(before_anchor) if el.type == 'text']
    after_words = [(i + anchor_pos + 1, el) for i, el in enumerate(after_anchor) if el.type == 'text']
    
    if len(before_words) < min_repetition_length or len(after_words) < min_repetition_length:
        return
    
    # Ищем схожие последовательности
    for i in range(len(before_words) - min_repetition_length + 1):
        for length in range(min_repetition_length, min(len(before_words) - i, len(after_words)) + 1):
            
            # Берем последовательность из "до якоря"
            before_sequence = [normalize_word(before_words[i + j][1].value) for j in range(length)]
            
            # Ищем похожую последовательность в "после якоря"
            for k in range(len(after_words) - length + 1):
                after_sequence = [normalize_word(after_words[k + j][1].value) for j in range(length)]
                
                # Вычисляем схожесть
                similarity = _calculate_sequence_similarity(before_sequence, after_sequence)
                
                if similarity >= similarity_threshold:
                    # Помечаем первую последовательность (до якоря) для удаления
                    for j in range(length):
                        idx = before_words[i + j][0]
                        if idx < len(elements):
                            elements[idx].cut = True
                            elements[idx].is_repetition = True
                    return  # Найден повтор, выходим

def _compare_segments_after_anchors(elements, start1, end1, start2, end2, 
                                   similarity_threshold, min_repetition_length):
    """Сравнивает два сегмента текста после якорных слов."""
    
    # Извлекаем текстовые элементы из обоих сегментов
    segment1_words = [(i, el) for i in range(start1, end1) if i < len(elements) and elements[i].type == 'text']
    segment2_words = [(i, el) for i in range(start2, end2) if i < len(elements) and elements[i].type == 'text']
    
    if len(segment1_words) < min_repetition_length or len(segment2_words) < min_repetition_length:
        return
    
    # Ищем наибольшую схожую последовательность с начала каждого сегмента
    max_similarity = 0.0
    best_match_length = 0
    best_match_start1 = 0
    
    # Проверяем последовательности разной длины, начиная с начала сегментов
    max_check_length = min(len(segment1_words), len(segment2_words), 15)  # Ограничиваем для производительности
    
    for length in range(min_repetition_length, max_check_length + 1):
        # Берем последовательности с начала каждого сегмента
        seq1 = [normalize_word(segment1_words[j][1].value) for j in range(length)]
        seq2 = [normalize_word(segment2_words[j][1].value) for j in range(length)]
        
        # Вычисляем схожесть
        similarity = _calculate_sequence_similarity(seq1, seq2)
        
        if similarity > max_similarity and similarity >= similarity_threshold:
            max_similarity = similarity
            best_match_length = length
            best_match_start1 = 0
    
    # Если найдено достаточно схожее совпадение, помечаем первый сегмент для удаления
    if max_similarity >= similarity_threshold and best_match_length >= min_repetition_length:
        for j in range(best_match_length):
            idx = segment1_words[best_match_start1 + j][0]
            if idx < len(elements):
                elements[idx].cut = True
                elements[idx].is_repetition = True

def _calculate_sequence_similarity(seq1, seq2):
    """Вычисляет схожесть двух последовательностей слов."""
    if len(seq1) != len(seq2):
        return 0.0
    
    matches = sum(1 for a, b in zip(seq1, seq2) if a == b)
    return matches / len(seq1) if len(seq1) > 0 else 0.0