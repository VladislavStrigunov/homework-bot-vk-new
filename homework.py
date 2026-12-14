import logging
import os
import random
import sys
import time

import requests
import vk_api
from dotenv import load_dotenv

from exceptions import APIRequestError, APIResponseError, UnexpectedStatusError

load_dotenv()


PRACTICUM_TOKEN = os.getenv('PRACTICUM_TOKEN')
VK_TOKEN = os.getenv('VK_TOKEN')
VK_USER_ID = os.getenv('VK_USER_ID')

RETRY_PERIOD = 600
ENDPOINT = 'https://practicum.yandex.ru/api/user_api/homework_statuses/'
HEADERS = {'Authorization': f'OAuth {PRACTICUM_TOKEN}'}


HOMEWORK_VERDICTS = {
    'approved': 'Работа проверена: ревьюеру всё понравилось. Ура!',
    'reviewing': 'Работа взята на проверку ревьюером.',
    'rejected': 'Работа проверена: у ревьюера есть замечания.'
}


logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)
handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(
    logging.Formatter('%(asctime)s [%(levelname)s] %(message)s')
)
logger.addHandler(handler)


def check_tokens():
    """Проверяет доступность переменных окружения."""
    required = {
        'PRACTICUM_TOKEN': PRACTICUM_TOKEN,
        'VK_TOKEN': VK_TOKEN,
        'VK_USER_ID': VK_USER_ID,
    }
    tokens_ok = True
    for name, value in required.items():
        if not value:
            logger.critical(
                f'Отсутствует обязательная переменная окружения: {name!r}'
            )
            tokens_ok = False
    return tokens_ok


def send_message(vk, message):
    """Отправляет сообщение в VK-чат пользователя."""
    payload = {
        'user_id': VK_USER_ID,
        'message': message,
        'random_id': random.randint(0, 100000),
    }
    try:
        vk.messages.send(**payload)
    except Exception as error:
        logger.error(f'Сбой при отправке сообщения в VK: {error}')
        return False
    logger.debug(f'Бот отправил сообщение "{message}"')
    return True


def get_api_answer(timestamp):
    """Делает запрос к эндпоинту API сервиса Практикум Домашка."""
    payload = {'from_date': timestamp}
    try:
        response = requests.get(ENDPOINT, headers=HEADERS, params=payload)
    except requests.RequestException as error:
        raise APIRequestError(
            f'Ошибка при запросе к эндпоинту {ENDPOINT}: {error}'
        )
    if response.status_code != 200:
        raise APIRequestError(
            f'Эндпоинт {ENDPOINT} недоступен. '
            f'Код ответа API: {response.status_code}'
        )
    return response.json()


def check_response(response):
    """Проверяет ответ API на соответствие документации."""
    if not isinstance(response, dict):
        raise APIResponseError('В ответе API ожидался словарь')
    if 'current_date' not in response:
        raise APIResponseError('Ключ "current_date" отсутствует в ответе API')
    if 'homeworks' not in response:
        raise APIResponseError('Ключ "homeworks" отсутствует в ответе API')
    if not isinstance(response['homeworks'], list):
        raise APIResponseError(
            'Под ключом "homeworks" в ответе API ожидался список'
        )
    return response['homeworks']


def parse_status(homework):
    """Извлекает из информации о домашней работе её статус."""
    if 'status' not in homework:
        logger.error('Ключ "status" отсутствует в ответе API')
        raise KeyError('Ключ "status" отсутствует в ответе API')
    if 'homework_name' not in homework:
        logger.error('Ключ "homework_name" отсутствует в ответе API')
        raise KeyError('Ключ "homework_name" отсутствует в ответе API')

    homework_name = homework['homework_name']
    homework_status = homework['status']

    if homework_status not in HOMEWORK_VERDICTS:
        message = f'Неожиданный статус домашней работы: {homework_status!r}'
        logger.error(message)
        raise UnexpectedStatusError(message)

    verdict = HOMEWORK_VERDICTS[homework_status]
    return f'Изменился статус проверки работы "{homework_name}". {verdict}'


def send_status_update(vk, homework, last_statuses):
    """Отправляет уведомление о статусе одной работы, если статус изменился."""
    homework_name = homework['homework_name']
    current_status = homework['status']
    if last_statuses.get(homework_name) != current_status:
        message = parse_status(homework)
        try:
            send_message(vk, message)
        except Exception as sending_error:
            logger.error(
                f'Не удалось отправить сообщение в VK: {sending_error}'
            )
        last_statuses[homework_name] = current_status


def process_updates(vk, homeworks, last_statuses):
    """Обрабатывает список обновлений статусов домашних работ."""
    if not homeworks:
        logger.debug('В ответе нет новых статусов.')
        return
    for homework in homeworks:
        send_status_update(vk, homework, last_statuses)


def process_error(vk, error, last_error_message):
    """Логирует ошибку и один раз отправляет сообщение о ней в VK."""
    message = f'Сбой в работе программы: {error}'
    if message != last_error_message:
        try:
            send_message(vk, message)
        except Exception as sending_error:
            logger.error(
                f'Не удалось отправить сообщение в VK: {sending_error}'
            )
        last_error_message = message
    logger.error(message)
    return last_error_message


def main():
    """Основная логика работы бота."""
    if not check_tokens():
        logger.critical('Программа принудительно остановлена.')
        sys.exit(1)

    try:
        vk_session = vk_api.VkApi(token=VK_TOKEN)
        vk = vk_session.get_api()
    except Exception as error:
        logger.error(f'Не удалось инициализировать сессию VK: {error}')
        sys.exit(1)

    timestamp = int(time.time())
    last_statuses = {}
    last_error_message = ''

    while True:
        try:
            response = get_api_answer(timestamp)
            homeworks = check_response(response)
            process_updates(vk, homeworks, last_statuses)
            timestamp = response['current_date']
        except Exception as error:
            last_error_message = process_error(vk, error, last_error_message)

        time.sleep(RETRY_PERIOD)


if __name__ == '__main__':
    main()
