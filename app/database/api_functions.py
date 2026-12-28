from datetime import datetime, timezone
from app.database.token_expiry import expiry_date
import logging
import sqlalchemy
from sqlalchemy import select

from app.admin.admin_message import send_message_to_admin
from app.database.models import Seller, ApiKeys
from app.database.support_functions import get_chat_id_by_seller_id, get_company_name_by_seller_id
from app.main_bot.main_bot import bot
from app.wrappers import with_session


@with_session
async def unauthorised_api_identified(session, seller_id, wb_api):
    async with session.begin_nested():
        query = (sqlalchemy.update(ApiKeys).
                 where(ApiKeys.seller_id == seller_id,
                       ApiKeys.wb_api==wb_api).
                 values(api_status='unauthorised'))
        await session.execute(query)
    await session.commit()
    await unauthorised_api_notification(session=session, seller_id=seller_id)

@with_session
async def new_api_key_upload(session, seller_id, new_api_key):
    try:
        prior_api = await session.scalar(select(ApiKeys.wb_api).
                                         where(ApiKeys.seller_id == seller_id,
                                               ApiKeys.api_status=='active'))
        if not prior_api:
            pass
        else:
            async with session.begin_nested():
                query = (sqlalchemy.update(ApiKeys).
                         where(ApiKeys.seller_id == seller_id,
                               ApiKeys.wb_api == prior_api).
                         values(api_status='unauthorised'))
                await session.execute(query)
            await session.commit()
        async with session.begin_nested():
            session.add(ApiKeys(seller_id=seller_id,
                            wb_api=new_api_key,
                            api_date_created=datetime.now(),
                            api_status='active'))
        await session.commit()
    except Exception as e:
        await send_message_to_admin(text=f'Ошибка при загрузке нового API'
                                         f'\nSeller_id = {seller_id}'
                                         f'\n{e}')
        # Запись ошибки в лог
        logging.exception("An error occurred: %s", exc_info=e)

# Проверка апи кода по дате истечения срока годности:
@with_session
async def daily_check_api(session):
    # Получаем список селлеров для проверки API:
    query = select(Seller.id).where(Seller.status == 'Active', Seller.service_status == True)
    companies = await session.execute(query)

    # Последовательно для каждого селлера
    for row in companies:
        seller_id = row[0]
        api_to_check = await session.execute(select(ApiKeys.id, ApiKeys.wb_api,
                                                     ApiKeys.api_date_created).
                                              where(ApiKeys.seller_id==seller_id,
                                                    ApiKeys.api_status=='active').
                                             order_by(ApiKeys.api_date_created.desc()))
        api_to_check = api_to_check.mappings().first()
        if api_to_check is None:
            logging.info("Seller_id: %s. Нет активного ключа WB для проверки срока", seller_id)
            continue
        expiry = expiry_date(api_to_check['wb_api'], api_to_check['api_date_created'])
        if expiry is None:
            continue
        api_days_left = (expiry - datetime.now(timezone.utc)).days
        if api_days_left<10:
            chat_id=await get_chat_id_by_seller_id(session=session, seller_id=seller_id)
            seller_title = await get_company_name_by_seller_id(session=session, seller_id=seller_id)
            await bot.send_message(chat_id=chat_id,
                                   text=f'❗️ Внимание ❗️ '
                                        f'\n\nСрок действия API-ключа по {seller_title} истекает '
                                        f'{expiry.strftime("%d.%m.%Y %H:%M")} UTC.'
                                        f'\n\nЧтобы продолжать без перебоев пользоваться '
                                        f'сервисом выгрузите новый API-ключ в личном кабинете ВБ '
                                        f'и загрузите его в разделе "🔑 API".')
        else: pass

# Уведомление о неавторизованном API:
@with_session
async def unauthorised_api_notification (session, seller_id):
    chat_id = await get_chat_id_by_seller_id(session=session, seller_id=seller_id)
    seller_title = await get_company_name_by_seller_id(session=session, seller_id=seller_id)
    logging.info(f'Seller_id: {seller_id}. Не авторизован api-ключ')
    await bot.send_message(chat_id=chat_id,text=f'Ваш API-ключ по {seller_title} не авторизован, возможно истек срок действия.'
                                                    f'\n\nЧтобы продолжать пользоваться '
                                                    f'сервисом выгрузите новый API-ключ в личном кабинете ВБ '
                                            f'и загрузите его в разделе "🔑 API".')
