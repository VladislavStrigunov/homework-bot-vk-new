class HomeworkBotError(Exception):
    """Базовое исключение бота."""


class APIRequestError(HomeworkBotError, ConnectionError):
    """Сбой при запросе к API сервиса Практикум Домашка."""


class APIResponseError(HomeworkBotError, TypeError):
    """Ответ API не соответствует ожидаемой структуре."""


class UnexpectedStatusError(HomeworkBotError, ValueError):
    """Неожиданный статус домашней работы в ответе API."""


class MissingTokenError(HomeworkBotError):
    """Отсутствует обязательная переменная окружения."""
