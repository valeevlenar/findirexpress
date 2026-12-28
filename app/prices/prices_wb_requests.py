import logging
import asyncio
import requests
from sqlalchemy import select

from app.admin.admin_message import send_message_to_admin
from app.database.models import PriceApiKeys
from app.prices.price_api_functions import unauthorised_price_api_identified
from app.wrappers import with_session, log_and_notify_admin
from config import goods_and_prices_url, send_new_prices_and_discounts_url, check_price_update_upload_id_status_url, \
    send_new_size_prices_url, send_new_wb_club_discounts_url


async def get_price_response(url, headers, params):
    for attempt in range(3):
        try:
            response = await asyncio.to_thread(
                requests.get, url, headers=headers, params=params, timeout=(8, 30)
            )
            if response.status_code not in (502, 503, 504) or attempt == 2:
                return response
        except (requests.Timeout, requests.ConnectionError):
            if attempt == 2:
                raise
        await asyncio.sleep(3 * (attempt + 1))


# Получаем список товаров с ценами:
@log_and_notify_admin
async def get_goods_and_prices_from_wb(offset, price_api):
    try:
        headers = {'Authorization': price_api}
        params = {'limit': 1000, 'offset': offset}
        res=await get_price_response(goods_and_prices_url, headers, params)
        status_code = res.status_code
        result = res.json()
        return status_code, result
    except Exception as e:
        # Запись ошибки в лог
        logging.exception("An error occurred: %s", exc_info=e)
        # ИСПРАВЛЕНО: Возвращаем два None вместо неявного одного
        return None, None

async def quarantined_articles(session, seller_id):
    api_key = await get_prices_api_for_seller_id(session=session, seller_id=seller_id)
    articles = set()
    for offset in range(0, 10000, 100):
        response = await get_price_response(
            'https://discounts-prices-api.wildberries.ru/api/v2/quarantine/goods',
            {'Authorization': api_key}, {'limit': 100, 'offset': offset},
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get('error'):
            raise RuntimeError('WB quarantine check failed')
        rows = (payload['data'] or {}).get('quarantineGoods') or []
        articles.update(row['nmID'] for row in rows)
        if len(rows) < 100:
            return articles
        await asyncio.sleep(1)
    raise RuntimeError("WB quarantine list incomplete")


async def price_upload_errors(api_key, upload_id):
    response = await get_price_response(
        'https://discounts-prices-api.wildberries.ru/api/v2/history/goods/task',
        {'Authorization': api_key},
        {'uploadID': upload_id, 'limit': 1000, 'offset': 0},
    )
    response.raise_for_status()
    rows = (response.json().get('data') or {}).get('historyGoods')
    if not rows:
        logging.warning("WB returned no price details for upload %s", upload_id)
        return None
    return {row['nmID']: row['errorText'] for row in rows if row.get('errorText')}


@log_and_notify_admin
async def send_new_prices_and_discounts_to_wb(session, seller_id, products_for_price_and_discounts_update):
    try:
        active_api = await get_prices_api_for_seller_id(session, seller_id)
        headers = {'Authorization': active_api}
        params = []
        for product in products_for_price_and_discounts_update:
            params.append(product)
        # print('мы в функции обновления:', params)
        data = {"data": params}
        res=await asyncio.to_thread(requests.post, send_new_prices_and_discounts_url, headers=headers, json=data, timeout=(10, 60))
        # print(res.status_code)
        # print(res.text)

        if res.status_code == 200:
            result = res.json()
            upload_id = result['data']['id']
            if upload_id:
                # print(upload_id)
                await asyncio.sleep(1)
                for _ in range(12):
                    upload_id_status = await check_price_update_upload_id_status(session=session,
                                                                                 seller_id=seller_id,
                                                                                 upload_id=upload_id)
                    # === ДОБАВЬ ВОТ ЭТИ ДВЕ СТРОЧКИ ===
                    if upload_id_status is False or upload_id_status is None:
                        return False  # Прерываем цикл, так как произошел сбой
                    # ====================================

                    if int(upload_id_status) in (3, 4, 5, 6):
                        errors = await price_upload_errors(active_api, upload_id)
                        if errors:
                            logging.warning("WB seller %s upload %s: %s", seller_id, upload_id, errors)
                            return False
                        return int(upload_id_status) == 3 and errors is not None
                    await asyncio.sleep(10)
                return False
            else:
                await send_message_to_admin(f'Ошибка в функции обновления цен на ВБ'
                                            f'\nSeller_id: {seller_id}')

        elif res.status_code == 429:
            logging.warning("WB price rate limit for seller %s", seller_id)
            return False

        elif res.status_code == 401:
            await unauthorised_price_api_identified(session=session,
                                                    seller_id=seller_id,
                                                    wb_api=active_api)
            return False

    except Exception as e:
        # Запись ошибки в лог
        await send_message_to_admin(f'Ошибка в функции обновления цен на ВБ'
                                    f'\nSeller_id: {seller_id}'
                                    f'\nОшибка: {e}')
        logging.exception("An error occurred: %s", exc_info=e)

@log_and_notify_admin
async def send_new_size_prices_to_wb(session, seller_id, products_for_size_price_update):
    try:
        active_api = await get_prices_api_for_seller_id(session=session,
                                                        seller_id=seller_id)
        headers = {'Authorization': active_api}
        params = []
        for product in products_for_size_price_update:
            params.append(product)

        data = {"data": params}
        res=await asyncio.to_thread(requests.post, send_new_size_prices_url, headers=headers, json=data, timeout=(10, 60))

        if res.status_code == 200:
            result = res.json()
            upload_id = result['data']['id']
            if upload_id:
                # print(upload_id)
                await asyncio.sleep(1)
                for _ in range(12):
                    upload_id_status = await check_price_update_upload_id_status(session=session,
                                                                                 seller_id=seller_id,
                                                                                 upload_id=upload_id)
                    # === ДОБАВЬ ВОТ ЭТИ ДВЕ СТРОЧКИ ===
                    if upload_id_status is False or upload_id_status is None:
                        return False  # Прерываем цикл, так как произошел сбой
                    # ====================================

                    if int(upload_id_status) == 3:
                        return True
                    elif int(upload_id_status) == 4 or int(upload_id_status) == 5 or int(upload_id_status) == 6:
                        return False
                    elif int(upload_id_status) != 3 and int(upload_id_status) != 4 and int(upload_id_status) != 5 and int(upload_id_status) != 6:
                        await asyncio.sleep(10)
                return False
            else:
                await send_message_to_admin(f'Ошибка в функции цен для размера на ВБ'
                                            f'\nSeller_id: {seller_id}')

        elif res.status_code == 429:
            logging.warning("WB price rate limit for seller %s", seller_id)
            return False

        elif res.status_code == 401:
            await unauthorised_price_api_identified(session=session,
                                                    seller_id=seller_id,
                                                    wb_api=active_api)
            return False

    except Exception as e:
        # Запись ошибки в лог
        await send_message_to_admin(f'Ошибка в функции обновления цен на ВБ'
                                    f'\nSeller_id: {seller_id}'
                                    f'\nОшибка: {e}')
        logging.exception("An error occurred: %s", exc_info=e)

@log_and_notify_admin
async def send_new_wb_club_discounts_to_wb (session, seller_id, products_for_wb_club_discount_update):
    try:
        active_api = await get_prices_api_for_seller_id(session=session,
                                                        seller_id=seller_id)
        headers = {'Authorization': active_api}
        params = []
        for product in products_for_wb_club_discount_update:
            params.append(product)

        # print(params)
        data = {"data": params}
        res=await asyncio.to_thread(requests.post, send_new_wb_club_discounts_url, headers=headers, json=data, timeout=(10, 60))
        # print(res.status_code)
        # print(res.text)
        if res.status_code == 200:
            result = res.json()
            upload_id = result['data']['id']
            if upload_id:
                await asyncio.sleep(1)
                for _ in range(12):
                    upload_id_status = await check_price_update_upload_id_status(session=session,
                                                                                 seller_id=seller_id,
                                                                                 upload_id=upload_id)
                    # === ДОБАВЬ ВОТ ЭТИ ДВЕ СТРОЧКИ ===
                    if upload_id_status is False or upload_id_status is None:
                        return False  # Прерываем цикл, так как произошел сбой
                    # ====================================

                    if int(upload_id_status) == 3:
                        return True
                    elif int(upload_id_status) == 4 or int(upload_id_status) == 5 or int(upload_id_status) == 6:
                        return False
                    elif int(upload_id_status) != 3 and int(upload_id_status) != 4 and int(upload_id_status) != 5 and int(upload_id_status) != 6:
                        await asyncio.sleep(10)
                return False
            else:
                await send_message_to_admin(f'Ошибка в функции цен для размера на ВБ'
                                            f'\nSeller_id: {seller_id}')

        elif res.status_code == 429:
            logging.warning("WB price rate limit for seller %s", seller_id)
            return False

        elif res.status_code == 401:
            await unauthorised_price_api_identified(session=session,
                                                    seller_id=seller_id,
                                                    wb_api=active_api)
            return False

    except Exception as e:
        # Запись ошибки в лог
        await send_message_to_admin(f'Ошибка в функции обновления цен на ВБ'
                                    f'\nSeller_id: {seller_id}'
                                    f'\nОшибка: {e}')
        logging.exception("An error occurred: %s", exc_info=e)

@log_and_notify_admin
async def get_prices_api_for_seller_id(session, seller_id):
    api = await session.scalar(select(PriceApiKeys.price_wb_api).where(PriceApiKeys.seller_id==seller_id))
    if not api:
        return False
    else:
        return api

@log_and_notify_admin
async def check_price_update_upload_id_status(session, seller_id, upload_id):
    try:
        active_api = await get_prices_api_for_seller_id(session=session,
                                                        seller_id=seller_id)
        headers = {'Authorization': active_api}
        params = {'uploadID': upload_id}
        res = await get_price_response(check_price_update_upload_id_status_url, headers, params)
        # print(res.status_code)
        # print(res.text)
        if res.status_code == 200:
            result = res.json() or {}
            upload_id_status = (result.get('data') or {}).get('status')
            if upload_id_status is not None:
                await asyncio.sleep(1)
                # print(upload_id_status)
                return upload_id_status
            else:
                await send_message_to_admin(f'Ошибка при проверке статуса загрузки цен')
                return False  # Возвращаем False, чтобы код не падал на None

        elif res.status_code == 429:
            logging.warning("WB price rate limit for seller %s", seller_id)
            return False

        elif res.status_code == 401:
            await unauthorised_price_api_identified(session=session,
                                                    seller_id=seller_id,
                                                    wb_api=active_api)
            return False
        return False  # Резервный выход

    except Exception as e:
        # Запись ошибки в лог
        logging.exception("An error occurred: %s", exc_info=e)
        return False  # Возвращаем False вместо None при падении

@log_and_notify_admin
async def get_detailed_status_price_update_upload_id(session, seller_id, upload_id):
    try:
        get_detailed_status_price_update_upload_id_url = 'https://discounts-prices-api.wildberries.ru/api/v2/history/goods/task'
        active_api = await get_prices_api_for_seller_id(session=session,
                                                        seller_id=seller_id)
        headers = {'Authorization': active_api}
        params = {'limit':10,'uploadID': upload_id}
        res = await get_price_response(get_detailed_status_price_update_upload_id_url, headers, params)
        print(res.status_code)
        print(res.text)
        if res.status_code == 200:
            result = res.json()
            upload_id_status = result['data']['status']
            if upload_id_status:
                await asyncio.sleep(1)
                # print(upload_id_status)
                return upload_id_status
            else:
                await send_message_to_admin(f'Ошибка при проверке статуса загрузки цен')

        elif res.status_code == 429:
            logging.warning("WB price rate limit for seller %s", seller_id)
            return False

        elif res.status_code == 401:
            await unauthorised_price_api_identified(seller_id=seller_id, wb_api=active_api)
            return False

    except Exception as e:
        # Запись ошибки в лог
        logging.exception("An error occurred: %s", exc_info=e)