import React, { useState, useEffect } from 'react';  
import { styled } from '@superset-ui/core';  
import { Drawer, Input, Spin, Alert } from 'antd';  
import { useDashboardCharts, useDashboardDatasets } from 'src/hooks/apiResources';  
  
const { TextArea } = Input;  
  
const StyledDrawer = styled(Drawer)`  
  .ant-drawer-content-wrapper {  
    width: 400px !important;  
  }  
    
  .ant-drawer-body {  
    padding: 16px;  
    display: flex;  
    flex-direction: column;  
    gap: 16px;  
  }  
`;  
  
const ChatContainer = styled.div`  
  flex: 1;  
  display: flex;  
  flex-direction: column;  
  gap: 12px;  
  max-height: calc(100vh - 200px);  
  overflow-y: auto;  
`;  
  
const MessageBox = styled.div`  
  padding: 8px 12px;  
  border-radius: 8px;  
  background-color: #f5f5f5;  
  border: 1px solid #d9d9d9;  
`;  
  
const DataSection = styled.div`  
  margin-bottom: 16px;  
  padding: 12px;  
  background-color: #fafafa;  
  border-radius: 6px;  
  border: 1px solid #e8e8e8;  
`;  
  
interface InsightsPanelProps {  
  visible: boolean;  
  onClose: () => void;  
  dashboardId: string | number;  
}  
  
const InsightsPanel: React.FC<InsightsPanelProps> = ({ visible, onClose, dashboardId }) => {  
  const [inputText, setInputText] = useState('');  
  const [messages, setMessages] = useState<string[]>([]);  
  const [insights, setInsights] = useState<string[]>([]);  
  
  // Access dashboard data using Superset's hooks  
  const { result: charts, error: chartsError } = useDashboardCharts(dashboardId);  
  const { result: datasets, error: datasetsError } = useDashboardDatasets(dashboardId);  
  
  useEffect(() => {  
    if (charts && datasets && visible) {  
      generateInsights();  
    }  
  }, [charts, datasets, visible]);  
  
  const generateInsights = () => {  
    const newInsights = [];  
      
    if (charts) {  
      newInsights.push(`📊 Dashboard contains ${charts.length} charts`);  
        
      // Analyze chart types  
      const chartTypes = charts.reduce((acc, chart) => {  
        const vizType = chart.viz_type || 'unknown';  
        acc[vizType] = (acc[vizType] || 0) + 1;  
        return acc;  
      }, {} as Record<string, number>);  
        
      Object.entries(chartTypes).forEach(([type, count]) => {  
        newInsights.push(`📈 ${count} ${type} chart(s)`);  
      });  
    }  
  
    if (datasets) {  
      newInsights.push(`🗃️ Dashboard uses ${datasets.length} dataset(s)`);  
        
      // Analyze metrics  
      const totalMetrics = datasets.reduce((acc, dataset) => {  
        return acc + (dataset.metrics?.length || 0);  
      }, 0);  
        
      if (totalMetrics > 0) {  
        newInsights.push(`📏 Total metrics available: ${totalMetrics}`);  
      }  
    }  
  
    setInsights(newInsights);  
  };  
  
  const handleSendMessage = () => {  
    if (inputText.trim()) {  
      setMessages(prev => [...prev, `You: ${inputText}`]);  
        
      // Simple response based on available data  
      let response = "I can see your dashboard data. ";  
      if (charts && datasets) {  
        response += `This dashboard has ${charts.length} charts using ${datasets.length} datasets. `;  
        response += "What specific insights would you like me to analyze?";  
      } else {  
        response += "Loading dashboard data...";  
      }  
        
      setTimeout(() => {  
        setMessages(prev => [...prev, `Bot: ${response}`]);  
      }, 500);  
        
      setInputText('');  
    }  
  };  
  
  const isLoading = !charts || !datasets;  
  const hasError = chartsError || datasetsError;  
  
  return (  
    <StyledDrawer  
      title="Dashboard Insights"  
      placement="right"  
      onClose={onClose}  
      visible={visible}  
      width={400}  
    >  
      {hasError && (  
        <Alert  
          message="Error loading dashboard data"  
          description="Unable to fetch charts or datasets"  
          type="error"  
          style={{ marginBottom: 16 }}  
        />  
      )}  
        
      {isLoading && (  
        <div style={{ textAlign: 'center', padding: '20px' }}>  
          <Spin size="large" />  
          <p>Loading dashboard data...</p>  
        </div>  
      )}  
  
      {!isLoading && !hasError && (  
        <>  
          <DataSection>  
            <h4>Dashboard Overview</h4>  
            {insights.map((insight, index) => (  
              <div key={index} style={{ marginBottom: '4px' }}>  
                {insight}  
              </div>  
            ))}  
          </DataSection>  
  
          <ChatContainer>  
            {messages.length === 0 ? (  
              <MessageBox>  
                Welcome to Dashboard Insights! I can analyze your dashboard data. Ask me about charts, datasets, or metrics.  
              </MessageBox>  
            ) : (  
              messages.map((message, index) => (  
                <MessageBox key={index}>  
                  {message}  
                </MessageBox>  
              ))  
            )}  
          </ChatContainer>  
            
          <div>  
            <TextArea  
              value={inputText}  
              onChange={(e) => setInputText(e.target.value)}  
              placeholder="Ask about your dashboard data..."  
              rows={3}  
              onPressEnter={(e) => {  
                if (!e.shiftKey) {  
                  e.preventDefault();  
                  handleSendMessage();  
                }  
              }}  
            />  
          </div>  
        </>  
      )}  
    </StyledDrawer>  
  );  
};  
  
export default InsightsPanel;