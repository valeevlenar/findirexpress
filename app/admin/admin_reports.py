from datetime import datetime, timedelta
from sqlalchemy import select, func
import logging

from app.admin.admin_message import send_message_to_admin
from app.database.models import async_session, Seller, Reports
from app.database.classes.stocks import Stock
from app.dates import today_str_func, start_of_yesterday_func, end_of_yesterday_func, start_of_today_func


# Отчет admin-status
async def admin_system_status_daily():
    async with async_session() as session:
        try:
            system_status = await system_status_prep('daily')
            await send_message_to_admin(system_status)
        except Exception as e:
            # Запись ошибки в лог
            await send_message_to_admin(text=f'Ошибка при отправке admin_отчета!'
                                             f'\nОшибка: {e}')
            logging.error("An error occurred: %s", str(e))

# Отчет по загрузке остатков Stock
async def admin_stocks_download_status():
    async with async_session() as session:
        active_companies = await session.scalar(select(func.count(Seller.id)).
                                                 where(Seller.status=='Active',
                                                       Seller.service_status==True))
        today_str = await today_str_func()
        stock_companies = await session.scalar(select(func.count()).
                                               select_from(select(Stock.seller_id).
                                                           where(Stock.date_in_stock_str == today_str).
                                                           group_by(Stock.seller_id).subquery()))
        stock_rows = await session.scalar(select(func.count(Stock.id)).
                                               where(Stock.date_in_stock_str == today_str))
        download_report = (f'Отчет по загрузке остатков за {today_str}:'
                         f'\nВсего активных компаний: {active_companies}'
                        f'\nЗагружено остатков по компаниям: {stock_companies}'
                         f'\nЗагружено строк: {stock_rows}')
        await send_message_to_admin(download_report)

# Общий отчет по системе
async def system_status_prep(report_type):
    async with async_session() as session:
        if report_type == 'daily':
            start_of_yesterday = await start_of_yesterday_func()
            date_from = start_of_yesterday
            end_of_yesterday = await end_of_yesterday_func()
            date_to = end_of_yesterday
        elif report_type == 'now':
            start_of_today = await start_of_today_func()
            date_from = start_of_today
            date_to = datetime.now()
        start_of_month = date_from.replace(day=1, hour=00, minute=00, second=00, microsecond=00)
        start_of_prior_month = (start_of_month - timedelta(days=1)).replace(day=1, hour=00, minute=00, second=00, microsecond=00)
        date_to_prior_month = start_of_prior_month + timedelta(days=datetime.now().day)
        total_companies = await session.scalar(select(func.count(Seller.id)))
        active_companies = await session.scalar(select(func.count(Seller.id)).
                                                 where(Seller.status=='Active',
                                                       Seller.service_status==True))
        new_companies = await session.scalar(select(func.count(Seller.id)).
                                                where(Seller.status == 'Active',
                                                      Seller.service_status == True,
                                                      Seller.date_created>=date_from,
                                                      Seller.date_created<=date_to))
        blocked_companies = await session.scalar(select(func.count(Seller.id)).
                                                where(Seller.status == 'Blocked'))
        deleted_companies = await session.scalar(select(func.count(Seller.id)).
                                                 where(Seller.status == 'Deleted'))
        monthly_reports_sent = await session.scalar(select(func.count(Reports.id)).
                                                 where(Reports.report_type == 'monthly',
                                                       Reports.report_status=='sent',
                                                       Reports.created_at>=date_from,
                                                       Reports.created_at<=date_to))
        monthly_reports_sent_auto = await session.scalar(select(func.count(Reports.id)).
                                                    where(Reports.report_type == 'monthly',
                                                          Reports.report_status == 'sent',
                                                          Reports.report_creation_type == 'auto',
                                                          Reports.created_at >= date_from,
                                                          Reports.created_at<=date_to))
        monthly_reports_sent_on_demand = await session.scalar(select(func.count(Reports.id)).
                                                         where(Reports.report_type == 'monthly',
                                                               Reports.report_status == 'sent',
                                                               Reports.report_creation_type == 'on_demand',
                                                               Reports.created_at >= date_from,
                                                               Reports.created_at <= date_to))
        weekly_reports_sent = await session.scalar(select(func.count(Reports.id)).
                                                 where(Reports.report_type == 'weekly',
                                                       Reports.report_status=='sent',
                                                       Reports.created_at>=date_from,
                                                       Reports.created_at<=date_to))
        weekly_reports_sent_auto = await session.scalar(select(func.count(Reports.id)).
                                                 where(Reports.report_type == 'weekly',
                                                       Reports.report_status=='sent',
                                                       Reports.report_creation_type == 'auto',
                                                       Reports.created_at>=date_from,
                                                       Reports.created_at<=date_to))
        weekly_reports_sent_on_demand = await session.scalar(select(func.count(Reports.id)).
                                                 where(Reports.report_type == 'weekly',
                                                       Reports.report_status=='sent',
                                                       Reports.report_creation_type == 'on_demand',
                                                       Reports.created_at>=date_from,
                                                       Reports.created_at<=date_to))
        system_status = (f'<b>ФиндирЭкспресс</b>'
                         f'\n\n<b>Статус системы за {date_to.strftime('%Y-%m-%d')}:</b>'
                         f'\nВсего компаний: {total_companies}'
                         f'\nАктивных компаний: {active_companies}'
                         f'\nНовых компаний: {new_companies}'
                         f'\nЗаблокировано/удалено: {blocked_companies+deleted_companies}'
                         f'\n'
                         f'\n<b>Отчеты</b>'
                         f'\nОтправлено месячных отчетов: {monthly_reports_sent}'
                         f'\n - автоматически: {monthly_reports_sent_auto}'
                         f'\n - по требованию: {monthly_reports_sent_on_demand}'
                         f'\nОтправлено недельных отчетов: {weekly_reports_sent}'
                         f'\n - автоматически: {weekly_reports_sent_auto}'
                         f'\n - по требованию: {weekly_reports_sent_on_demand}')
        return system_status
