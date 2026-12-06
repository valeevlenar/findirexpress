import logging
from app.admin.admin_message import send_message_to_admin
from app.database.support_functions import get_companies_list
from app.managers.managers_functions import create_companies_list_for_manager_user_tg_id
from app.wrappers import with_session

@with_session
async def create_my_companies_str(session, user_tg_id):
    try:
        companies_list = await get_companies_list(session, user_tg_id)
        companies_list_str = f'Ваши компании:\n'
        if companies_list:
            i = 1
            for company in companies_list:
                companies_list_str += f'{str(i)}. {company['seller_title']}\n'
                i += 1
        else:
            companies_list_str += f'У Вас нет своих компаний.\n'

        manager_companies = await create_companies_list_for_manager_user_tg_id(session, user_tg_id)
        if manager_companies:
            m = 1
            companies_list_str += f'\nКомпании, в которых вы менеджер:\n'
            for manager_company in manager_companies:
                companies_list_str += f'{str(m)}. {manager_company['seller_title']}\n'
                m += 1
        return companies_list_str

    except Exception as e:
        await send_message_to_admin(f'Ошибка в подготовке списка моих компаний'
                            f'\nОшибка: {e}')
        # Запись ошибки в лог
        logging.exception("An error occurred: %s", exc_info=e)
        return False
