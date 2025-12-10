from superset.commands.base import BaseCommand  
from superset.daos.report import ReportScheduleDAO  
from superset.daos.dashboard import DashboardDAO  
from superset.reports.notifications import create_notification  
from superset.utils.core import override_user  
from superset.tasks.llm import LLMApi  
import logging  
  
logger = logging.getLogger(__name__)  
  
class AsyncExecuteAIInsightsCommand(BaseCommand):  
    def __init__(self, task_id: str, report_schedule_id: int, scheduled_dttm: datetime):  
        self.task_id = task_id  
        self.report_schedule_id = report_schedule_id  
        self.scheduled_dttm = scheduled_dttm  
      
    def run(self) -> None:  
        """Execute AI insights report and send email"""  
        report_schedule = ReportScheduleDAO.find_by_id(self.report_schedule_id)  
        if not report_schedule:  
            raise ValueError(f"Report schedule {self.report_schedule_id} not found")  
          
        dashboard = DashboardDAO.find_by_id(report_schedule.dashboard_id)  
        if not dashboard:  
            raise ValueError(f"Dashboard {report_schedule.dashboard_id} not found")  
          
        # Get dashboard charts data  
        llm_api = LLMApi()  
        charts_data = self._get_dashboard_charts_data(dashboard)  
          
        # Generate AI insights  
        insights = self._generate_ai_insights(llm_api, charts_data)  
          
        # Send email notification  
        self._send_email_notification(report_schedule, dashboard, insights)  
      
    def _get_dashboard_charts_data(self, dashboard) -> list:  
        """Extract chart data from dashboard"""  
        # Use your existing chart data extraction logic  
        # from your InsightsPanel component  
        pass  
      
    def _generate_ai_insights(self, llm_api: LLMApi, charts_data: list) -> str:  
        """Generate AI insights using your LLM API"""  
        processed = llm_api._prepare_dashboard_analytics(charts_data)  
        system_prompt = llm_api._build_system_prompt()  
        user_prompt = llm_api._build_user_prompt(processed)  
        final_prompt = system_prompt + "\n" + user_prompt  
          
        # Generate insights (non-streaming version for reports)  
        return llm_api._call_ollama_sync(final_prompt)  
      
    def _send_email_notification(self, report_schedule, dashboard, insights: str):  
        """Send email with AI insights"""  
        from superset.reports.notifications.email import EmailNotification  
          
        # Create HTML email content  
        html_content = self._format_insights_email(dashboard, insights)  
          
        # Send using existing email system  
        notification = EmailNotification(  
            recipients=report_schedule.recipients,  
            subject=f"AI Insights: {dashboard.dashboard_title}",  
            html_content=html_content  
        )  
        notification.send()  
      
    def _format_insights_email(self, dashboard, insights: str) -> str:  
        """Format insights into HTML email"""  
        return f"""  
        <html>  
        <body>  
            <h2>AI Dashboard Insights</h2>  
            <h3>{dashboard.dashboard_title}</h3>  
            <div style="background-color: #f5f5f5; padding: 20px; border-radius: 5px;">  
                <pre style="white-space: pre-wrap; font-family: Arial, sans-serif;">{insights}</pre>  
            </div>  
            <p><small>Generated on {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</small></p>  
        </body>  
        </html>  
        """