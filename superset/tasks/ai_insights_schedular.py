from celery import Task  
from datetime import datetime, timezone  
from superset.extensions import celery_app  
from superset.tasks.scheduler import cron_schedule_window  
from superset.daos.report import ReportScheduleDAO  
from superset import is_feature_enabled  
  
@celery_app.task(name="ai_insights.scheduler")  
def ai_insights_scheduler() -> None:  
    """Scheduler for AI-powered insights reports"""  
    if not is_feature_enabled("AI_INSIGHTS_REPORTS"):  
        return  
      
    active_schedules = ReportScheduleDAO.find_active().filter_by(  
        report_type="ai_insights"  
    )  
      
    triggered_at = datetime.now(tz=timezone.utc)  
      
    for schedule in active_schedules:  
        for schedule_time in cron_schedule_window(  
            triggered_at, schedule.crontab, schedule.timezone  
        ):  
            ai_insights_execute.apply_async(  
                (schedule.id,),   
                eta=schedule_time  
            )  
  
@celery_app.task(name="ai_insights.execute", bind=True)  
def ai_insights_execute(self: Task, report_schedule_id: int) -> None:  
    """Execute AI insights report"""  
    from superset.commands.report.ai_insights_execute import (  
        AsyncExecuteAIInsightsCommand  
    )  
      
    try:  
        AsyncExecuteAIInsightsCommand(  
            self.request.id,  
            report_schedule_id,  
            self.request.eta,  
        ).run()  
    except Exception as e:  
        logger.exception(f"AI insights execution failed: {e}")  
        self.update_state(state="FAILURE")