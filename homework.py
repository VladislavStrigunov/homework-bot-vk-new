import logging
import os
import random
import sys
import time
from http import HTTPStatus

import requests
import vk_api
from dotenv import load_dotenv

from exceptions import (APIRequestError, APIResponseError, MissingTokenError,
                        UnexpectedStatusError)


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
    for name, value in required.items():
        if not value:
            message = (
                f'Отсутствует обязательная переменная окружения: {name!r}'
            )
            logger.critical(message)
            raise MissingTokenError(message)


def send_message(vk, message):
    """Отправляет сообщение в VK-чат пользователя."""
    logger.info(f'Начата отправка сообщения в VK: "{message}"')
    payload = {
        'user_id': VK_USER_ID,
        'message': message,
        'random_id': random.randint(0, 100000),
    }
    try:
        vk.messages.send(**payload)
    except (vk_api.exceptions.ApiError, requests.RequestException) as error:
        logger.error(f'Сбой при отправке сообщения в VK: {error}')
        return False
    except Exception as error:
        logger.error(
            f'Неизвестная ошибка при отправке сообщения в VK: {error}'
        )
        return False
    logger.debug(f'Бот отправил сообщение "{message}"')
    return True


def get_api_answer(timestamp):
    """Делает запрос к эндпоинту API сервиса Практикум Домашка."""
    payload = {'from_date': timestamp}
    logger.info(
        f'Запрос к API: адрес {ENDPOINT}, заголовки {HEADERS}, '
        f'параметры {payload}'
    )
    try:
        response = requests.get(ENDPOINT, headers=HEADERS, params=payload)
    except requests.RequestException as error:
        raise APIRequestError(
            f'Ошибка при запросе к эндпоинту {ENDPOINT}: {error}'
        )
    if response.status_code != HTTPStatus.OK:
        raise APIRequestError(
            f'Эндпоинт {ENDPOINT} вернул код ответа API: '
            f'{response.status_code}, ожидался: {HTTPStatus.OK}'
        )
    return response.json()


def check_response(response):
    """Проверяет ответ API на соответствие документации."""
    if not isinstance(response, dict):
        raise APIResponseError(
            f'В ответе API ожидался словарь, получен {type(response)}'
        )
    homeworks = response.get('homeworks')
    if homeworks is None:
        raise APIResponseError('Ключ "homeworks" отсутствует в ответе API')
    if not isinstance(homeworks, list):
        raise APIResponseError(
            f'Под ключом "homeworks" в ответе API ожидался список, '
            f'получен {type(homeworks)}'
        )
    if response.get('current_date') is None:
        logger.warning('Ключ "current_date" отсутствует в ответе API')
    return homeworks


def parse_status(homework):
    """Извлекает из информации о домашней работе её статус."""
    if 'status' not in homework:
        raise KeyError('Ключ "status" отсутствует в ответе API')
    if 'homework_name' not in homework:
        raise KeyError('Ключ "homework_name" отсутствует в ответе API')

    homework_name = homework['homework_name']
    homework_status = homework['status']

    if homework_status not in HOMEWORK_VERDICTS:
        raise UnexpectedStatusError(
            f'Неожиданный статус домашней работы: {homework_status!r}'
        )

    verdict = HOMEWORK_VERDICTS[homework_status]
    return f'Изменился статус проверки работы "{homework_name}". {verdict}'


def send_status_update(vk, homework):
    """Отправляет уведомление о статусе одной домашней работы."""
    message = parse_status(homework)
    return send_message(vk, message)


def process_updates(vk, homeworks):
    """Обрабатывает список обновлений статусов домашних работ."""
    if not homeworks:
        logger.debug('В ответе нет новых статусов.')
        return
    for homework in homeworks:
        send_status_update(vk, homework)


def process_error(vk, error, last_error_message):
    """Логирует ошибку и один раз отправляет сообщение о ней в VK."""
    message = f'Сбой в работе программы: {error}'
    if message != last_error_message:
        send_message(vk, message)
        last_error_message = message
    logger.error(message)
    return last_error_message


def main():
    """Основная логика работы бота."""
    check_tokens()

    vk_session = vk_api.VkApi(token=VK_TOKEN)
    vk = vk_session.get_api()

    timestamp = int(time.time())
    last_error_message = ''

    while True:
        try:
            response = get_api_answer(timestamp)
            homeworks = check_response(response)
            if process_updates(vk, homeworks):
                timestamp = response.get('current_date', timestamp)
        except Exception as error:
            last_error_message = process_error(vk, error, last_error_message)
        finally:
            time.sleep(RETRY_PERIOD)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        logger.info('Работа бота остановлена по требованию пользователя.')
        sys.exit(0)
    except Exception as error:
        logger.critical(f'Программа аварийно завершилась: {error}')
        sys.exit(1)
