"""
Семантический анализатор для поиска повторений на основе смысла, а не точного совпадения.
Использует sentence-transformers для создания эмбеддингов предложений.
"""

import logging
from typing import List, Tuple, Optional
import numpy as np

# Безопасный импорт sentence-transformers
try:
    from sentence_transformers import SentenceTransformer
    import torch
    SEMANTIC_AVAILABLE = True
    logging.info("Семантический анализ доступен (sentence-transformers установлен)")
except ImportError as e:
    SEMANTIC_AVAILABLE = False
    logging.warning(f"Семантический анализ недоступен: {e}")
    SentenceTransformer = None

class SemanticAnalyzer:
    """Класс для семантического анализа текста."""
    
    def __init__(self, model_name: str = "paraphrase-multilingual-MiniLM-L12-v2"):
        """
        Инициализация семантического анализатора.
        
        Args:
            model_name: Название модели sentence-transformers
        """
        self.model = None
        self.model_name = model_name
        self.is_available = SEMANTIC_AVAILABLE
        
        if SEMANTIC_AVAILABLE:
            try:
                logging.info(f"Загрузка модели {model_name}...")
                self.model = SentenceTransformer(model_name)
                logging.info("Модель загружена успешно")
            except Exception as e:
                logging.error(f"Ошибка загрузки модели: {e}")
                self.is_available = False
    
    def get_sentence_embedding(self, text: str) -> Optional[np.ndarray]:
        """
        Получает эмбеддинг для предложения.
        
        Args:
            text: Текст для анализа
            
        Returns:
            Numpy array с эмбеддингом или None при ошибке
        """
        if not self.is_available or not self.model:
            return None
            
        try:
            embedding = self.model.encode([text])
            return embedding[0]
        except Exception as e:
            logging.error(f"Ошибка создания эмбеддинга: {e}")
            return None
    
    def calculate_semantic_similarity(self, text1: str, text2: str) -> float:
        """
        Вычисляет семантическую схожесть между двумя текстами.
        
        Args:
            text1: Первый текст
            text2: Второй текст
            
        Returns:
            Коэффициент схожести от 0.0 до 1.0
        """
        if not self.is_available or not self.model:
            return 0.0
            
        try:
            embeddings = self.model.encode([text1, text2])
            
            # Вычисляем косинусное сходство
            similarity = np.dot(embeddings[0], embeddings[1]) / (
                np.linalg.norm(embeddings[0]) * np.linalg.norm(embeddings[1])
            )
            
            # Преобразуем в диапазон 0-1
            return max(0.0, min(1.0, (similarity + 1) / 2))
            
        except Exception as e:
            logging.error(f"Ошибка вычисления схожести: {e}")
            return 0.0
    
    def find_semantic_repetitions(self, elements, similarity_threshold: float = 0.85, 
                                min_words: int = 5, max_distance: int = 50) -> List[Tuple[int, int, float]]:
        """
        Находит семантически схожие фрагменты в тексте.
        
        Args:
            elements: Список текстовых элементов
            similarity_threshold: Минимальный порог схожести (0.0-1.0)
            min_words: Минимальное количество слов во фрагменте
            max_distance: Максимальное расстояние между фрагментами
            
        Returns:
            Список кортежей (start1, start2, similarity) найденных повторений
        """
        if not self.is_available:
            return []
        
        # Извлекаем только текстовые элементы
        text_elements = [(i, el) for i, el in enumerate(elements) if el.type == 'text']
        
        if len(text_elements) < min_words * 2:
            return []
        
        repetitions = []
        
        # Создаем фрагменты текста для анализа
        for i in range(len(text_elements) - min_words + 1):
            # Берем фрагмент из min_words слов
            fragment1_indices = [text_elements[i + j][0] for j in range(min_words)]
            fragment1_text = ' '.join([elements[idx].value for idx in fragment1_indices])
            
            # Ищем схожие фрагменты дальше по тексту
            for j in range(i + min_words, min(i + max_distance, len(text_elements) - min_words + 1)):
                fragment2_indices = [text_elements[j + k][0] for k in range(min_words)]
                fragment2_text = ' '.join([elements[idx].value for idx in fragment2_indices])
                
                # Вычисляем семантическую схожесть
                similarity = self.calculate_semantic_similarity(fragment1_text, fragment2_text)
                
                if similarity >= similarity_threshold:
                    repetitions.append((fragment1_indices[0], fragment2_indices[0], similarity))
                    logging.info(f"Найден семантический повтор (схожесть: {similarity:.2f}):")
                    logging.info(f"  1: {fragment1_text}")
                    logging.info(f"  2: {fragment2_text}")
        
        return repetitions
    
    def apply_semantic_cuts(self, elements, repetitions: List[Tuple[int, int, float]], 
                          min_words: int = 5):
        """
        Применяет вырезания на основе найденных семантических повторений.
        
        Args:
            elements: Список текстовых элементов
            repetitions: Список найденных повторений
            min_words: Длина фрагмента для вырезания
        """
        # Сортируем по схожести (сначала самые схожие)
        repetitions.sort(key=lambda x: x[2], reverse=True)
        
        processed_indices = set()
        
        for start1, start2, similarity in repetitions:
            # Проверяем, не пересекаются ли с уже обработанными
            fragment1_indices = set(range(start1, start1 + min_words))
            fragment2_indices = set(range(start2, start2 + min_words))
            
            if fragment1_indices.intersection(processed_indices) or \
               fragment2_indices.intersection(processed_indices):
                continue
            
            # Помечаем первый фрагмент для удаления
            for idx in range(start1, min(start1 + min_words, len(elements))):
                if elements[idx].type == 'text':
                    elements[idx].cut = True
                    elements[idx].is_repetition = True
            
            processed_indices.update(fragment1_indices)
            
            logging.info(f"Применено семантическое вырезание: индексы {start1}-{start1+min_words-1}")

# Глобальный экземпляр анализатора
_semantic_analyzer = None

def get_semantic_analyzer() -> Optional[SemanticAnalyzer]:
    """Получает глобальный экземпляр семантического анализатора."""
    global _semantic_analyzer
    if _semantic_analyzer is None and SEMANTIC_AVAILABLE:
        _semantic_analyzer = SemanticAnalyzer()
    return _semantic_analyzer

def find_semantic_repetitions(elements, similarity_threshold: float = 0.85):
    """
    Находит и помечает семантические повторения в тексте.
    
    Args:
        elements: Список текстовых элементов
        similarity_threshold: Порог семантической схожести
    """
    analyzer = get_semantic_analyzer()
    if not analyzer or not analyzer.is_available:
        logging.warning("Семантический анализ недоступен")
        return
    
    try:
        repetitions = analyzer.find_semantic_repetitions(
            elements, 
            similarity_threshold=similarity_threshold,
            min_words=5,
            max_distance=100
        )
        
        if repetitions:
            analyzer.apply_semantic_cuts(elements, repetitions)
            logging.info(f"Найдено и обработано {len(repetitions)} семантических повторений")
        else:
            logging.info("Семантические повторения не найдены")
            
    except Exception as e:
        logging.error(f"Ошибка семантического анализа: {e}")

def is_semantic_analysis_available() -> bool:
    """Проверяет, доступен ли семантический анализ."""
    return SEMANTIC_AVAILABLE