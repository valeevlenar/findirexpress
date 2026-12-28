from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.admin.admin_reports import admin_system_status_daily
from app.app_logic import main_regular_reporting_function
from app.get_data.get_stocks import daily_get_stocks_data
from apscheduler.triggers.cron import CronTrigger
from app.database.api_functions import daily_check_api


from app.prices.price_api_functions import daily_check_price_api
from app.prices.price_control_functions import main_prices_check_function

scheduler = AsyncIOScheduler()

# Основная отчетная функция - каждые 4 часа
# main_reporting_function_trigger = CronTrigger(hour='08', minute='15') #сделать каждые 4 часа!
main_reporting_function_trigger_2 = CronTrigger(hour='12', minute='00') #сделать каждые 4 часа!
# main_reporting_function_trigger_3 = CronTrigger(hour='16', minute='00') #сделать каждые 4 часа!
# main_reporting_function_trigger_4 = CronTrigger(hour='20', minute='00') #сделать каждые 4 часа!
# main_reporting_function_trigger_5 = CronTrigger(hour='22', minute='00') #сделать каждые 4 часа!

# Выгрузки и проверки 1 раз в день
daily_stock_trigger = CronTrigger(hour='00', minute='02') #1 раз в день
daily_api_check_trigger = CronTrigger(hour='08', minute='00') #1 раз в день
daily_price_api_check_trigger = CronTrigger(hour='08', minute='00') #1 раз в день
daily_admin_report_trigger = CronTrigger(hour='00', minute='20') #1 раз в день
# daily_orders_download_trigger = CronTrigger(hour='10', minute='00') #1 раз в день
# daily_storage_download_trigger = CronTrigger(hour='10', minute='30') #1 раз в день
# daily_paid_acceptance_download_trigger = CronTrigger(hour='11', minute='00') #1 раз в день
# daily_get_marketing_costs_trigger = CronTrigger(hour='11', minute='30') #1 раз в день

#Проверка подписок и счетов


# 1 раз в месяц

main_prices_check_function_trigger = CronTrigger(minute='*/15')


# Запуск функций
# Запланировано ежедневная выгрузка остатков с ВБ:
scheduler.add_job(daily_get_stocks_data, trigger=daily_stock_trigger)

# # Запланировано ежедневная выгрузка заказов за вчера с ВБ:
# scheduler.add_job(daily_get_orders_data, trigger=daily_orders_download_trigger)
#
# # Запланировано ежедневная выгрузка расходов на хранение за вчера с ВБ:
# scheduler.add_job(daily_get_storage_data, trigger=daily_storage_download_trigger)
#
# # Запланировано ежедневная выгрузка приемки и платной приемки за вчера с ВБ:
# scheduler.add_job(daily_get_paid_acceptance_data, trigger=daily_paid_acceptance_download_trigger)
#
# # Запланировано ежедневная выгрузка и обработка маркетинговых расходов:
# scheduler.add_job(daily_get_marketing_costs, trigger=daily_get_marketing_costs_trigger)

# Запланирована основная отчетная функиция:
# scheduler.add_job(main_regular_reporting_function, trigger=main_reporting_function_trigger)
scheduler.add_job(main_regular_reporting_function, trigger=main_reporting_function_trigger_2)
# scheduler.add_job(main_regular_reporting_function, trigger=main_reporting_function_trigger_3)
# scheduler.add_job(main_regular_reporting_function, trigger=main_reporting_function_trigger_4)
# scheduler.add_job(main_regular_reporting_function, trigger=main_reporting_function_trigger_5)

# Запланировано ежедневная проверка API-ключей:
scheduler.add_job(daily_check_api, trigger=daily_api_check_trigger)
scheduler.add_job(daily_check_price_api, trigger=daily_price_api_check_trigger)

scheduler.add_job(admin_system_status_daily, trigger=daily_admin_report_trigger)

# Запланирована основная функиция по проверке цен:
scheduler.add_job(main_prices_check_function, trigger=main_prices_check_function_trigger)
