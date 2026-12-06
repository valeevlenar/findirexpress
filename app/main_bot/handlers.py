import logging
import asyncio
from aiogram import F, Router
from aiogram.enums import ParseMode
from aiogram.types import Message, CallbackQuery, FSInputFile
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
import app.main_bot.keyboards as kb
import app.database.requests as rq
import config
from app.bot_access import is_bot_admin
from app.admin.admin_message import send_message_to_admin
from app.app_logic import run_with_semaphore
from app.checks import check_user, check_company, check_api, check_user_companies, check_user_status, check_user_access_to_api_for_user_tg_id
from app.database.api_functions import new_api_key_upload
from app.database.requests import set_company
from app.database.support_functions import delete_company_from_database, delete_one_messages, delete_two_messages, get_company_name_by_seller_id
from app.main_bot.keyboards import create_companies_keyboard
from app.main_bot.main_handler_functions import create_my_companies_str
from app.main_bot.states import Register_user, Register_company, Delete_company, New_api_key, Register_manager_user
from app.managers.managers_functions import process_managers_invite_token, \
    check_manager_access_exist_for_manager_user_tg_id, check_manager_companies

router = Router()

register_user_text=(f'Вы еще не зарегистрированы. '
                            f'\nДля работы с сервисом зайдите в раздел "Профиль" и нажмите "Зарегистрироваться".'
                            f'\nПосле регистрации в качестве пользователя нужно добавить компанию. '
                    f'Для этого в разделе "Профиль" выберите пункт "Добавить компанию".')
register_company_text=(f'Вы еще не добавили ни одну компанию. '
                               f'\nДля работы с сервисом зайдите в раздел "Профиль" и выберите пункт "Добавить компанию".')

@router.message(Command('start'))
async def start (message: Message, command: CommandObject, state:FSMContext):
    await delete_one_messages(message)
    await state.clear()
    try:
        token = command.args
        if token and token.startswith('invite_'):
            invite_token = token.split('_')[1]
            user_tg_id = int(message.from_user.id)

            seller_id, token_process_result = await process_managers_invite_token(user_tg_id=user_tg_id,
                                                                                  invite_token=invite_token)
            if token_process_result == 'owner':
                await message.answer(f'Вы не можете сами воспользоваться этой ссылкой.'
                                     f'\nВыберите пункт меню...', reply_markup=kb.main_kb(message.from_user.id))

            elif token_process_result == 'already_access_granted':
                seller_title = await get_company_name_by_seller_id(seller_id=seller_id)
                await message.answer(f'Вы уже являетесь менеджером компании {seller_title}.'
                               f'\nВыберите пункт меню...', reply_markup=kb.main_kb(message.from_user.id))

            elif token_process_result == 'access_granted':
                seller_title = await get_company_name_by_seller_id(seller_id=seller_id)
                await message.answer(f'Привет! Вы стали менеджером компании {seller_title}!'
                               f'\nВыберите пункт меню...', reply_markup=kb.main_kb(message.from_user.id))

            elif token_process_result == 'no_user':
                await state.update_data(token = str(invite_token))
                await state.set_state(Register_manager_user.user_name)
                await message.answer(f'Привет! Для добавления в качестве менеджера Вам необходимо зарегистрироваться как пользователь.'
                                     f'\nВведите Ваше ФИО в формате "Иванов Иван Иванович"...',
                                     reply_markup=kb.main_kb(message.from_user.id))
            elif token_process_result == 'invalid_token':
                await message.answer(
                    f'Привет! Ссылка недействительна или истек срок ее действия.',
                    reply_markup=kb.main_kb(message.from_user.id))
        else:
            await message.answer('Привет! Добро пожаловать в наш сервис! '
                                 'Выберите пункт меню...', reply_markup=kb.main_kb(message.from_user.id))
    except Exception as e:
        # Запись ошибки в лог
        await send_message_to_admin(f'Ошибка при открытии главного меню'
                                    f'\nОшибка: {e}')
        logging.exception("An error occurred: %s", exc_info=e)


@router.message(F.text, Register_manager_user.user_name)
async def register_user_name(message:Message, state:FSMContext):
    await delete_one_messages(message)
    await state.update_data(user_name=message.text)
    await state.set_state(Register_manager_user.user_phone_number)
    await message.answer('Введите Ваш номер телефона в формате "+79876543210"...')

@router.message(F.text, Register_manager_user.user_phone_number)
async def register_user_phone_number (message:Message, state:FSMContext):
    await delete_one_messages(message)
    await state.update_data(user_phone_number=message.text)
    data = await state.get_data()
    await state.set_state(Register_manager_user.approve)
    await message.answer(f'Ваше ФИО: {data["user_name"]}'
                         f'\nВаш номер телефона: {data["user_phone_number"]}'
                         f'\nВаш телеграмм: @{message.from_user.username}'
                         f'\nНажимая "Подтвердить" Вы подтверждаете '
                         f'корректность данных и соглашаетесь с условиями '
                         f'публичной оферты, размещенной на сайте =>'
                         f'\n "https://финдирэкспресс.рф/agreement"',reply_markup=kb.user_registration_approve)

@router.callback_query(F.data == 'user_approve_registration', Register_manager_user.approve)
async def user_approve_registration (callback: CallbackQuery, state:FSMContext):
    try:
        await delete_one_messages(callback.message)
        data = await state.get_data()
        await rq.set_user(data=data,
                          tg_id=callback.from_user.id,
                          username=callback.from_user.username)
        seller_id, token_process_result = await process_managers_invite_token(invite_token=data['token'],
                                                                              user_tg_id=int(callback.from_user.id))
        await state.clear()
        if token_process_result == 'access_granted':
            seller_title = await get_company_name_by_seller_id(seller_id=seller_id)
            await callback.message.answer(f'Поздравляем! Вы зарегистрированы как пользователь!'
                                          f'\nВы стали менеджером компании {seller_title}!'
                                          f'\nВыберите пункт меню...', reply_markup=kb.main_kb(callback.message.from_user.id))
        else:
            await send_message_to_admin(f'Что-то пошло не так при добавлении нового пользователя - менеджера')
    except Exception as e:
        await send_message_to_admin(f'Что-то пошло не так при добавлении нового пользователя - менеджера'
                                    f'\nОшибка: {e}')
        # Запись ошибки в лог
        logging.exception("An error occurred: %s", exc_info=e)

@router.callback_query(F.data == 'back_to_main_menu')
async def back_to_main_menu (callback: CallbackQuery, state:FSMContext):
    await delete_one_messages(callback.message)
    await state.clear()
    await callback.message.answer(f'Главное меню:', reply_markup=kb.main_kb(callback.from_user.id))

@router.callback_query(F.data == 'cancel')
async def back_to_main_menu (callback: CallbackQuery, state:FSMContext):
    await delete_one_messages(callback.message)
    await state.clear()
    await callback.message.answer(f'Операция отменена.\nГлавное меню:', reply_markup=kb.main_kb(callback.from_user.id))

@router.message(F.text == '⚙️ Admin menu')
async def admin_menu (message: Message, state:FSMContext):
    await delete_one_messages(message)
    await state.clear()
    if not is_bot_admin(message.from_user.id):
        await message.answer("У вас нет прав доступа к этому разделу меню!", reply_markup=kb.main_kb(message.from_user.id))
    elif is_bot_admin(message.from_user.id):
        await message.answer("Выберите пункт меню:", reply_markup=kb.admin_menu)






@router.message(F.text == '👨🏼‍💼 Профиль')
async def main_menu (message: Message, state: FSMContext):
    await delete_one_messages(message)
    await state.clear()
    await message.answer("Выберите пункт меню:", reply_markup=kb.profile_menu)

@router.callback_query(F.data == 'my_companies')
async def my_companies (callback: CallbackQuery):
    await delete_one_messages(callback.message)
    if await check_user_status(tg_id=callback.from_user.id):
        if await check_user_companies(tg_id=callback.from_user.id) or await check_manager_access_exist_for_manager_user_tg_id(user_tg_id=callback.from_user.id):
            try:
                my_companies_str = await create_my_companies_str(callback.from_user.id)
                await callback.message.answer(text=my_companies_str,
                                              reply_markup=kb.main_kb(callback.from_user.id))
            except Exception as e:
                # Запись ошибки в лог
                logging.exception("An error occurred: %s", exc_info=e)
        else: await callback.message.answer(register_company_text, reply_markup=kb.main_kb(callback.from_user.id))
    else:await callback.message.answer(register_user_text, reply_markup=kb.main_kb(callback.from_user.id))

@router.callback_query(F.data == 'delete_company')
async def delete_company (callback: CallbackQuery, state:FSMContext):
    await delete_one_messages(callback.message)
    if await check_user_status(tg_id=callback.from_user.id):
        if await check_user_companies(tg_id=callback.from_user.id) or await check_manager_companies(tg_id=callback.from_user.id):
            try:
                if await check_user_companies(tg_id=callback.from_user.id):
                    companies_list_buttons = await create_companies_keyboard(tg_id=callback.from_user.id)
                    if companies_list_buttons:
                        await state.set_state(Delete_company.select_company)
                        await callback.message.answer("Выберите компанию, которую хотите удалить:",reply_markup=companies_list_buttons.as_markup())
                else:
                    await state.clear()
                    await callback.message.answer("У Вас нет компаний, которые Вы можете удалить.",
                                                  reply_markup=kb.main_kb(callback.from_user.id))
            except Exception as e:
                # Запись ошибки в лог
                logging.exception("An error occurred: %s", exc_info=e)
        else: await callback.message.answer(register_company_text, reply_markup=kb.main_kb(callback.from_user.id))
    else:await callback.message.answer(register_user_text, reply_markup=kb.main_kb(callback.from_user.id))

@router.callback_query(F.data, Delete_company.select_company)
async def delete_company_confirmation (callback: CallbackQuery, state:FSMContext):
    await delete_one_messages(callback.message)
    await state.update_data(user_tg_id=callback.from_user.id)
    await state.update_data(seller_id=int(callback.data))
    await state.set_state(Delete_company.delete_company_confirmation)
    company_name = await get_company_name_by_seller_id(seller_id=int(callback.data))
    await callback.message.answer(f'Подтвердите удаление компании {company_name}', reply_markup=kb.company_deletion)

@router.callback_query(F.data == 'delete', Delete_company.delete_company_confirmation)
async def delete_company (callback: CallbackQuery, state:FSMContext):
    await delete_one_messages(callback.message)
    try:
        data=await state.get_data()
        print(data["seller_id"])
        company_name = await get_company_name_by_seller_id(seller_id=int(data["seller_id"]))
        await delete_company_from_database(tg_id=data["user_tg_id"],seller_id=int(data["seller_id"]))
        await state.clear()
        await callback.message.answer(f'Компания {company_name} удалена и больше не обслуживается', reply_markup=kb.main_kb(callback.from_user.id))
    except Exception as e:
        # Запись ошибки в лог
        logging.exception("An error occurred: %s", exc_info=e)

@router.callback_query(F.data == 'add_user')
async def add_user (callback: CallbackQuery, state:FSMContext):
    await delete_one_messages(callback.message)
    if await check_user(tg_id=callback.from_user.id):
        await state.set_state(Register_user.user_name)
        await callback.message.answer('Привет! Мы очень рады, что Вы решили воспользоваться нашим сервисом! '
                         'Для того, чтобы начать получать отчеты мы зарегистрируем Вас как пользователя и добавим данные по Вашей Компании. '
                         '\nВведите Ваше ФИО в формате "Иванов Иван Иванович"...')
    else: await callback.message.answer('Вы уже зарегистрированы. Выберите пункт меню...', reply_markup=kb.main_kb(callback.from_user.id))

@router.message(Register_user.user_name)
async def register_user_name(message:Message, state:FSMContext):
    await delete_one_messages(message)
    await state.update_data(user_name=message.text)
    await state.set_state(Register_user.user_phone_number)
    await message.answer('Введите Ваш номер телефона в формате "+79876543210"...')

@router.message(Register_user.user_phone_number)
async def register_user_phone_number (message:Message, state:FSMContext):
    await delete_one_messages(message)
    await state.update_data(user_phone_number=message.text)
    data = await state.get_data()
    await message.answer(f'Ваше ФИО: {data["user_name"]}'
                         f'\nВаш номер телефона: {data["user_phone_number"]}'
                         f'\nВаш телеграмм: @{message.from_user.username}'
                         f'\nНажимая "Подтвердить" Вы подтверждаете '
                         f'корректность данных и соглашаетесь с условиями '
                         f'публичной оферты, размещенной на сайте =>'
                         f'\n "https://финдирэкспресс.рф/agreement"',reply_markup=kb.user_registration_approve)

@router.callback_query(F.data == 'user_approve_registration')
async def user_approve_registration (callback: CallbackQuery, state:FSMContext):
    await delete_one_messages(callback.message)
    data = await state.get_data()
    await rq.set_user(data=data,
                      tg_id=callback.from_user.id,
                      username=callback.from_user.username)
    await state.clear()
    await callback.message.answer('Поздравляем! Вы зарегистрированы как пользователь! '
                                      'Зайдите в "Главное меню " и нажмите "Добавить компанию" ')

@router.message(Command('help'))
async def cmd_help (message: Message):
    await delete_one_messages(message)
    await message.answer("У тебя все получится!!!")

@router.message(F.text == '🔑 API')
async def main_menu (message: Message, state:FSMContext):
    await delete_one_messages(message)
    await state.clear()
    if await check_user_status(tg_id=message.from_user.id):
        if await check_user_companies(tg_id=message.from_user.id) or await check_manager_companies(tg_id=message.from_user.id):
            try:
                companies_list_buttons = await create_companies_keyboard(tg_id=message.from_user.id)
                await state.set_state(New_api_key.select_company)
                await message.answer("Выберите компанию, по которой хотите загрузить новый API ключ:",reply_markup=companies_list_buttons.as_markup())
            except Exception as e:
                # Запись ошибки в лог
                logging.exception("An error occurred: %s", exc_info=e)
        else: await message.answer(register_company_text, reply_markup=kb.main_kb(message.from_user.id))
    else:await message.answer(register_user_text, reply_markup=kb.main_kb(message.from_user.id))

@router.callback_query(F.data, New_api_key.select_company)
async def new_api_key(callback: CallbackQuery, state: FSMContext):
        await delete_one_messages(callback.message)
        if await check_user_access_to_api_for_user_tg_id(seller_id=int(callback.data),user_tg_id=int(callback.from_user.id)):
            await state.update_data(seller_id=int(callback.data))
            await state.set_state(New_api_key.new_api_await)
            path = config.templates_path + 'Как выгрузить API.pdf'
            file_to_send = FSInputFile(filename='Как выгрузить API.pdf', path=path)
            await callback.message.answer_document(document=file_to_send,
                                                   caption=f'Выгрузите новый ключ API из кабинета WB.'
                                                           f'\nКак это сделать смотрите в прилагаемой инструкции =>'
                                                           f'\nПосле получения нового ключа нажмите кнопку "Загрузить новый ключ API".',
                                                   reply_markup=kb.new_api)
        else:
            seller_title = await get_company_name_by_seller_id(seller_id=int(callback.data))
            await state.clear()
            await callback.message.answer(text=f'У Вас нет доступа к api по {seller_title}.',
                                          reply_markup=kb.main_kb(callback.from_user.id))

@router.callback_query(F.data == 'new_api_key')
async def new_api_key (callback: CallbackQuery, state:FSMContext):
    await delete_one_messages(callback.message)
    await state.set_state(New_api_key.new_api_await)
    await callback.message.answer('Отправьте новый ключ API ответным сообщением.',reply_markup=kb.cancel_operation, show_alert=False)

@router.message(F.text, New_api_key.new_api_await)
async def new_api_key (message: Message, state:FSMContext):
    await delete_one_messages(message)
    await state.update_data(new_api_await=message.text)
    data = await state.get_data()
    new_api_key_str = data["new_api_await"]
    seller_id = int(data["seller_id"])
    if await check_api(api_key=new_api_key_str):
        await new_api_key_upload(seller_id=seller_id, new_api_key=new_api_key_str)
        await state.clear()
        await message.answer('Новый API ключ загружен.', reply_markup=kb.main_kb(message.from_user.id),
                             show_alert=False)
    else:
        await state.clear()
        await message.answer('Данный API-ключ уже используется. Скачайте новый API-ключ и повторите операцию',
                         reply_markup=kb.main_kb(message.from_user.id))



@router.callback_query(F.data == 'add_company')
async def add_company (callback: CallbackQuery, state:FSMContext):
    await delete_one_messages(callback.message)
    if await check_user_status(tg_id=callback.from_user.id):
        await state.set_state(Register_company.company_name)
        await callback.message.answer('Введите название юр. лица/ИП в формате ООО "Продажник" '
                                      'или ИП Иванов Петр Сергеевич',reply_markup=kb.cancel_operation, show_alert=False)
    else:
        await callback.message.answer(register_user_text, reply_markup=kb.main_kb(callback.from_user.id))

@router.message(F.text, Register_company.company_name)
async def register_company_name(message:Message, state:FSMContext):
    await delete_two_messages(message)
    await state.update_data(company_name=message.text)
    await state.set_state(Register_company.inn)
    await message.answer('Введите ИНН юр. лица/ИП', reply_markup=kb.cancel_operation)

@router.message(F.text, Register_company.inn)
async def register_inn(message:Message, state:FSMContext):
    await delete_two_messages(message)
    if await check_company(seller_inn=message.text):
        await state.update_data(inn=message.text)
        await state.set_state(Register_company.e_mail)
        await message.answer('Введите e-mail для связи и отправки документов',reply_markup=kb.cancel_operation)
    else:
        await state.clear()
        await message.answer('Компания c таким ИНН уже зарегистрирована. Выберите пункт меню...', reply_markup=kb.main_kb(message.from_user.id))

@router.message(F.text, Register_company.e_mail)
async def register_inn(message:Message, state:FSMContext):
    await delete_two_messages(message)
    try:
        await state.update_data(e_mail=message.text)
        await state.set_state(Register_company.tax_base)
        await message.answer('Выберите Вашу систему налогообложения:',reply_markup=kb.tax_regime)
    except Exception as e:
        # Запись ошибки в лог
        logging.exception("An error occurred: %s", exc_info=e)

@router.callback_query(F.data == 'usn_6', Register_company.tax_base)
async def register_tax_system (callback: CallbackQuery, state:FSMContext):
    await delete_one_messages(callback.message)
    await state.update_data(tax_base='income')
    await state.update_data(tax_system_str='УСНО')
    await state.update_data(tax_object='Доходы')
    await state.update_data(tax_rate=6)
    await state.update_data(tax_rate_str='6%')
    await state.set_state(Register_company.wb_api)
    path = config.templates_path + 'Как выгрузить API.pdf'
    file_to_send = FSInputFile(filename='Как выгрузить API.pdf',path=path)
    await callback.message.answer_document(document=file_to_send,
                                           caption=f'Выгрузите ключ API из кабинета WB и загрузите ключ здесь ответным сообщением.'
                                            f'\nКак это сделать смотрите в прилагаемой инструкции =>',
                                           reply_markup=kb.cancel_operation)

@router.callback_query(F.data == 'usn_lgot', Register_company.tax_base)
async def register_tax_system (callback: CallbackQuery, state:FSMContext):
    await delete_one_messages(callback.message)
    await state.update_data(tax_base='income')
    await state.update_data(tax_system_str='УСНО')
    await state.update_data(tax_object='Доходы')
    await state.set_state(Register_company.tax_rate)
    await callback.message.answer('Укажите льготную ставку налога в формате "1.5%" (без кавычек)', reply_markup=kb.cancel_operation)

@router.callback_query(F.data == 'usn_income_less_exp', Register_company.tax_base)
async def register_tax_system (callback: CallbackQuery, state:FSMContext):
    await delete_one_messages(callback.message)
    await state.update_data(tax_base='income_less_exp')
    await state.update_data(tax_system_str='УСНО')
    await state.update_data(tax_object='Доходы минус расходы')
    await state.set_state(Register_company.tax_rate)
    await callback.message.answer('Укажите ставку налога в Вашем регионе в формате "15%" (без кавычек)..', reply_markup=kb.cancel_operation)

@router.message(F.text, Register_company.tax_rate)
async def register_tax_rate (message:Message, state:FSMContext):
    await delete_one_messages(message)
    await state.update_data(tax_rate=message.text)
    await state.update_data(tax_rate_str=message.text)
    await state.set_state(Register_company.wb_api)
    path = config.templates_path + 'Как выгрузить API.pdf'
    file_to_send = FSInputFile(filename='Как выгрузить API.pdf',path=path)
    await message.answer_document(document=file_to_send,
                                           caption=f'Выгрузите ключ API из кабинета WB и загрузите ключ здесь ответным сообщением.'
                                            f'\nКак это сделать смотрите в прилагаемой инструкции =>',
                                           reply_markup=kb.cancel_operation)

@router.message(F.text, Register_company.wb_api)
async def register_api(message:Message, state:FSMContext):
    await delete_two_messages(message)
    if await check_api(api_key=message.text):
        await state.update_data(wb_api=message.text)
        data = await state.get_data()
        await message.answer(f'Ваша компания: {data["company_name"]}'
                             f'\nВаш ИНН: {data["inn"]}'
                             f'\nВаша система налогообложения: {data["tax_system_str"]}'
                             f'\nВаша база налогообложения: {data["tax_object"]}'
                             f'\nВаша ставка налогообложения: {data["tax_rate_str"]}'
                             ,reply_markup=kb.registration_approve)
    else:
        await state.clear()
        await message.answer('Данный api-ключ уже используется. Выберите пункт меню...', reply_markup=kb.main_kb(message.from_user.id))

@router.callback_query(F.data == 'approve_registration')
async def approve_registration (callback: CallbackQuery, state:FSMContext):
    await delete_one_messages(callback.message)
    data = await state.get_data()
    seller_id = await set_company(data=data,
                                  tg_id=callback.from_user.id)
    await state.clear()
    await callback.message.answer(f'<b>Поздравляем! Компания добавлена!</b>'
                                  f'\n\nОсталось загрузить себестоимость товаров и '
                                  f'Вы будете получать автоматические отчеты!'
                                  f'\nВ скором времени мы пришлем Вам шаблон '
                                  f'для заполнения себестоимости по Вашим товарам.', reply_markup=kb.main_kb(callback.from_user.id), parse_mode=ParseMode.HTML)
    await asyncio.sleep(1)
    await callback.message.answer(f'Первая выгрузка всех данных с ВБ может занять до 40 минут.'
                                  f'\nМы выгружаем полную детализацию за 3 месяца по продажам, заказам, маркетингу, приемке, хранению и пр. Каждая выгрузка с ВБ содержит свои ограничения по количеству транзакций и количеству запросов в минуту. Поэтому первая большая выгрузка может занимать продолжительное время.'
                                  f'\nПоследующие выгрузки мы делаем ежедневно, поэтому вы будете оперативно получать все отчеты!',
                                  reply_markup=kb.main_kb(callback.from_user.id), parse_mode=ParseMode.HTML)
    await run_with_semaphore(seller_id=seller_id)
