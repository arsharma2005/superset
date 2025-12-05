import React, { useState, useMemo } from 'react';  
import { styled, SupersetClient } from '@superset-ui/core';  
import { Drawer, Input, Spin, Alert, Checkbox, Button, Card, Tag, message } from 'antd';  
import { useSelector } from 'react-redux';  
import { useDashboardCharts } from 'src/hooks/apiResources';  
import ReactMarkdown from 'react-markdown';  
  
const { TextArea } = Input;  
  
const StyledDrawer = styled(Drawer)`  
  .ant-drawer-content-wrapper {  
    width: 450px !important;  
  }  
  .ant-drawer-body {  
    padding: 16px;  
    display: flex;  
    flex-direction: column;  
    gap: 16px;  
    overflow-y: auto;  
  }  
`;  
  
const PanelBody = styled.div`  
  display: flex;  
  flex-direction: column;  
  gap: 16px;  
  flex: 1;  
`;  
  
const ChatWrapper = styled.div`  
  display: flex;  
  flex-direction: column;  
  gap: 8px;  
  min-height: 300px;  
  flex: 1;  
`;  
  
const ChatContainer = styled.div`  
  flex: 1;  
  display: flex;  
  flex-direction: column;  
  gap: 12px;  
  overflow-y: auto;  
  padding: 8px;  
  border: 1px solid #e8e8e8;  
  border-radius: 6px;  
  background-color: #fafafa;  
  min-height: 200px;  
  max-height: 400px;  
`;  
  
const MessageBox = styled.div<{ sender: 'user' | 'bot' }>`  
  padding: 8px 12px;  
  border-radius: 8px;  
  max-width: 85%;  
  align-self: ${({ sender }) => (sender === 'user' ? 'flex-end' : 'flex-start')};  
  background-color: ${({ sender }) => (sender === 'user' ? '#1890ff' : '#f0f0f0')};  
  color: ${({ sender }) => (sender === 'user' ? '#fff' : '#000')};  
  border: 1px solid #d9d9d9;  
`;  
  
const DataSection = styled.div`  
  margin-bottom: 16px;  
  padding: 12px;  
  background-color: #fafafa;  
  border-radius: 6px;  
  border: 1px solid #e8e8e8;  
  max-height: 300px;  
  overflow-y: auto;  
`;  
  
interface InsightsPanelProps {  
  visible: boolean;  
  onClose: () => void;  
  dashboardId: string | number;  
}  
  
interface Chart {  
  id: number;  
  slice_name: string;  
  viz_type: string;  
  form_data?: any;  
}  
  
interface Message {  
  id: string;  
  text: string;  
  sender: 'user' | 'bot';  
  isLoading?: boolean;  
}  
  
const InsightsPanel: React.FC<InsightsPanelProps> = ({ visible, onClose, dashboardId }) => {  
  const [selectedCharts, setSelectedCharts] = useState<Chart[]>([]);  
  const [insights, setInsights] = useState<string>('');  
  const [messages, setMessages] = useState<Message[]>([]);  
  const [inputText, setInputText] = useState('');  
  const [loading, setLoading] = useState(false);  
  
  const { result: chartsResult } = useDashboardCharts(dashboardId);  
   
    
  const chartStates = useSelector((state: any) => state.charts);  
  
  const charts = useMemo(() => {  
    if (!chartsResult) return [];  
    return Object.values(chartsResult).filter((chart: any) => chart?.slice_name);  
  }, [chartsResult]);  
  
  const handleChartSelection = (chart: Chart, checked: boolean) => {  
    setSelectedCharts(prev =>  
      checked ? [...prev, chart] : prev.filter(c => c.id !== chart.id)  
    );  
  };  

  // âœ… NEW: Helper function to get human-readable column descriptions
  const getColumnDescription = (colName: string, formData: any): string => {
    const lowerCol = colName.toLowerCase();
    
    const commonMappings: Record<string, string> = {
      '__timestamp': 'Date/Time',
      'ds': 'Date',
      'num': 'Count',
      'count': 'Count',
      'sum': 'Total',
      'avg': 'Average',
      'state': 'State',
      'gender': 'Gender',
      'name': 'Name',
      'year': 'Year',
      'month': 'Month',
      'day': 'Day',
      'category': 'Category',
      'type': 'Type',
      'status': 'Status',
      'value': 'Value',
      'amount': 'Amount',
      'price': 'Price',
      'quantity': 'Quantity',
      'revenue': 'Revenue',
      'sales': 'Sales',
      'profit': 'Profit',
      'cost': 'Cost',
    };
    
    if (commonMappings[lowerCol]) {
      return commonMappings[lowerCol];
    }
    
    for (const [key, value] of Object.entries(commonMappings)) {
      if (lowerCol.includes(key)) {
        return value;
      }
    }
    
    return colName
      .split('_')
      .map(word => word.charAt(0).toUpperCase() + word.slice(1))
      .join(' ');
  };

  // âœ… NEW: Get readable metric name from metric object or string
  const getReadableMetricName = (metric: any): string => {
    if (typeof metric === 'object' && metric?.label) {
      return metric.label;
    }
    
    if (typeof metric === 'string') {
      const aggregationMatch = metric.match(/^(SUM|COUNT|AVG|MAX|MIN|MEDIAN)\s*\((.*?)\)/i);
      if (aggregationMatch) {
        const func = aggregationMatch[1].toUpperCase();
        const col = aggregationMatch[2].replace('*', 'rows');
        
        const funcMap: Record<string, string> = {
          'SUM': 'Total',
          'COUNT': 'Count of',
          'AVG': 'Average',
          'MAX': 'Maximum',
          'MIN': 'Minimum',
          'MEDIAN': 'Median',
        };
        
        return `${funcMap[func] || func} ${getColumnDescription(col, {})}`;
      }
    }
    
    return String(metric);
  };
  
  // âœ… ENHANCED: Get chart data with metadata
  const getSelectedChartData = () => {  
    return selectedCharts  
      .map(chart => {  
        const chartState = chartStates[chart.id];  
        if (!chartState) {  
          console.log(`No chart state found for chart ${chart.id}`);  
          return null;  
        }  
  
        const queryResponse = chartState?.queriesResponse?.[0];  
        if (!queryResponse?.data) {  
          console.log(`No query response data for chart ${chart.id}`);  
          return null;  
        }  
  
        const formData = chartState.form_data || chart.form_data || {};  
        const timeGrain = formData.time_grain_sqla;  
        const metrics = formData.metrics || [];  
        const dimensions = formData.groupby || [];  
        const vizData = queryResponse.data;  

        // âœ… Extract column metadata from queryResponse
        const colNames = queryResponse.colnames || [];
        const colTypes = queryResponse.coltypes || [];
        
        const columnMeanings: Record<string, any> = {};
        colNames.forEach((colName: string, idx: number) => {
          columnMeanings[colName] = {
            description: getColumnDescription(colName, formData),
            type: colTypes[idx] || 'unknown',
          };
        });

        // âœ… Get readable metric names
        const readableMetrics = metrics.map((m: any) => getReadableMetricName(m));

        // âœ… Get readable chart type
        const chartTypeMap: Record<string, string> = {
          'echarts_timeseries': 'Time Series Chart',
          'table': 'Table',
          'pie': 'Pie Chart',
          'bar': 'Bar Chart',
          'line': 'Line Chart',
          'area': 'Area Chart',
          'big_number': 'Big Number',
          'big_number_total': 'Big Number (Total)',
          'dist_bar': 'Distribution Bar Chart',
          'histogram': 'Histogram',
          'box_plot': 'Box Plot',
          'sunburst': 'Sunburst Chart',
        };
        const chartTypeReadable = chartTypeMap[chart.viz_type] || chart.viz_type;

        // âœ… Get readable time grain
        const timeGrainMap: Record<string, string> = {
          'PT1S': 'Second',
          'PT1M': 'Minute',
          'PT5M': '5 Minutes',
          'PT10M': '10 Minutes',
          'PT15M': '15 Minutes',
          'PT30M': '30 Minutes',
          'PT1H': 'Hour',
          'P1D': 'Day',
          'P1W': 'Week',
          'P1M': 'Month',
          'P3M': 'Quarter',
          'P1Y': 'Year',
        };
        const timeGrainReadable = timeGrain ? timeGrainMap[timeGrain] || timeGrain : null;
  
        let dateRange = null;  
        if (vizData.length > 0 && vizData[0].__timestamp) {
          const fromDate = new Date(vizData[0].__timestamp);
          const toDate = new Date(vizData[vizData.length - 1].__timestamp);
          
          dateRange = {  
            from: vizData[0].__timestamp,  
            to: vizData[vizData.length - 1].__timestamp,
            fromReadable: fromDate.toISOString().split('T')[0],
            toReadable: toDate.toISOString().split('T')[0],
          };  
        }  
  
        return {  
          chartName: chart.slice_name,  
          chartType: chart.viz_type,
          chartTypeReadable: chartTypeReadable,
          timeGrain: timeGrain,
          timeGrainReadable: timeGrainReadable,
          metrics: metrics,
          readableMetrics: readableMetrics,
          dimensions: dimensions,
          columnMeanings: columnMeanings,
          visualizationData: vizData,
          summary: {  
            totalDataPoints: vizData.length,  
            dateRange: dateRange  
          }  
        };  
      })  
      .filter(Boolean);  
  };  
  
  const getSelectedDatasourceInfo = () => {  
    const datasourceIds = new Set<number>();  
      
    selectedCharts.forEach(chart => {  
      const chartState = chartStates[chart.id];  
        
      let datasourceId = null;  
        
      if (chart.form_data?.datasource) {  
        const ds = chart.form_data.datasource;  
        if (typeof ds === 'string' && ds.includes('__')) {  
          datasourceId = parseInt(ds.split('__')[0], 10);  
        } else if (typeof ds === 'number') {  
          datasourceId = ds;  
        }  
      }  
        
      if (!datasourceId && chartState?.form_data?.datasource) {  
        const ds = chartState.form_data.datasource;  
        if (typeof ds === 'string' && ds.includes('__')) {  
          datasourceId = parseInt(ds.split('__')[0], 10);  
        } else if (typeof ds === 'number') {  
          datasourceId = ds;  
        }  
      }  
        
      if (!datasourceId && chartState?.latestQueryFormData?.datasource) {  
        const ds = chartState.latestQueryFormData.datasource;  
        if (typeof ds === 'string' && ds.includes('__')) {  
          datasourceId = parseInt(ds.split('__')[0], 10);  
        } else if (typeof ds === 'number') {  
          datasourceId = ds;  
        }  
      }  
        
      if (datasourceId && !isNaN(datasourceId)) {  
        datasourceIds.add(datasourceId);  
      } else {  
        console.warn(`Could not extract datasource ID for chart ${chart.id} (${chart.slice_name})`);  
        console.warn('Chart data:', { chart, chartState });
      }  
    });  
    
    const datasourceArray = Array.from(datasourceIds);
    console.log('Extracted datasource IDs:', datasourceArray);
    return datasourceArray;  
  };  
  
  const handleGenerateInsights = async () => {  
    if (selectedCharts.length === 0) {  
      message.warning('Please select at least one chart');  
      return;  
    }  
  
    setLoading(true);  
    setInsights('');  
  
    try {  
      const chartDataForLLM = getSelectedChartData();  
        
      if (chartDataForLLM.length === 0) {  
        message.error('No chart data available. Please ensure charts have loaded.');  
        setLoading(false);  
        return;  
      }  
  
      console.log('Sending to LLM API (Feature 1) with metadata:', { charts: chartDataForLLM });  
  
      const response = await fetch('/api/v1/llm/analyze-charts', {  
        method: 'POST',  
        headers: {  
          'Content-Type': 'application/json',  
        },  
        body: JSON.stringify({ charts: chartDataForLLM }),  
      });  
  
      if (!response.ok) {  
        const errorText = await response.text();
        throw new Error(`HTTP ${response.status}: ${errorText}`);  
      }  
  
      const reader = response.body?.getReader();  
      const decoder = new TextDecoder();  
      let accumulatedText = '';  
  
      if (reader) {  
        while (true) {  
          const { done, value } = await reader.read();  
          if (done) break;  
            
          const chunk = decoder.decode(value, { stream: true });  
          accumulatedText += chunk;  
          setInsights(accumulatedText);  
        }  
      }  
  
      message.success('Insights generated successfully!');  
    } catch (error: any) {  
      console.error('Error generating insights:', error);  
      message.error(`Failed to generate insights: ${error.message}`);  
    } finally {  
      setLoading(false);  
    }  
  };  
  
  // âœ… UPDATED: Hybrid Q&A handler
  const handleSendMessage = async () => {  
    const trimmedInput = inputText.trim();  
    if (!trimmedInput) {  
      message.warning('Please enter a question');  
      return;  
    }
    
    if (selectedCharts.length === 0) {  
      message.warning('Please select at least one chart first');  
      return;  
    }  
  
    const userMessage: Message = {  
      id: Date.now().toString(),  
      text: trimmedInput,  
      sender: 'user',  
    };  
  
    const loadingMessage: Message = {  
      id: (Date.now() + 1).toString(),  
      text: '',  
      sender: 'bot',  
      isLoading: true,  
    };  
  
    setMessages(prev => [...prev, userMessage, loadingMessage]);  
    setInputText('');  
  
    try {  
      const chartDataForLLM = getSelectedChartData();
      const datasourceIds = getSelectedDatasourceInfo();  
      
      const datasourceId = datasourceIds.length > 0 ? datasourceIds[0] : null;
      
      console.log('Sending to Hybrid Q&A API:', {
        question: trimmedInput,
        has_chart_data: chartDataForLLM.length > 0,
        has_datasource: !!datasourceId
      });

      // âœ… Call NEW hybrid endpoint
      const response = await SupersetClient.post({
        endpoint: '/api/v1/llm/ask-chart-question',
        jsonPayload: {
          question: trimmedInput,
          chart: chartDataForLLM[0],
          datasource_id: datasourceId
        },
      });

      const answer = response.json?.answer || 'No answer received';
      const sql = response.json?.sql || null;
      const method = response.json?.method || 'unknown';

      let formattedAnswer = answer;
      
      if (sql) {
        formattedAnswer += `\n\n**SQL Query:**\n\`\`\`sql\n${sql}\n\`\`\``;
      }
      
      if (method === 'chart_analysis') {
        formattedAnswer += `\n\n*âœ¨ Answered using chart data analysis*`;
      } else if (method === 'sql_query') {
        formattedAnswer += `\n\n*ðŸ“Š Answered using database query*`;
      }

      setMessages(prev =>
        prev.map(msg =>
          msg.id === loadingMessage.id
            ? { ...msg, text: formattedAnswer, isLoading: false }
            : msg
        )
      );
    } catch (error: any) {
      console.error('Error asking question:', error);
      
      let errorMessage = 'Failed to get answer. Please try again.';
      
      try {
        if (error?.json?.message) {
          errorMessage = error.json.message;
        } else if (error?.message) {
          errorMessage = error.message;
        } else if (error?.statusText) {
          errorMessage = `${error.status || ''}: ${error.statusText}`;
        } else if (typeof error === 'string') {
          errorMessage = error;
        }
      } catch (parseError) {
        console.error('Error parsing error message:', parseError);
      }
      
      setMessages(prev =>
        prev.map(msg =>
          msg.id === loadingMessage.id
            ? { 
                ...msg, 
                text: `**Error:** ${errorMessage}\n\n**Troubleshooting:**\n- Ensure charts are fully loaded\n- Try rephrasing your question\n- Check browser console for details`, 
                isLoading: false 
              }
            : msg
        )
      );
    }
  };

  const handleKeyPress = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSendMessage();
    }
  };

  return (
    <StyledDrawer
      title="Dashboard Insights"
      placement="right"
      onClose={onClose}
      visible={visible}
      destroyOnClose
    >
      {loading ? (
        <Spin tip="Generating insights..." />
      ) : (
        <PanelBody>
          <Card title="1. Select Charts" size="small">
            {charts.length === 0 ? (
              <Alert message="No charts available" type="info" />
            ) : (
              charts.map((chart: Chart) => (
                <div key={chart.id} style={{ marginBottom: 8 }}>
                  <Checkbox
                    checked={selectedCharts.some(c => c.id === chart.id)}
                    onChange={e => handleChartSelection(chart, e.target.checked)}
                  >
                    {chart.slice_name} <Tag>{chart.viz_type}</Tag>
                  </Checkbox>
                </div>
              ))
            )}
          </Card>

          <Button
            type="primary"
            onClick={handleGenerateInsights}
            disabled={selectedCharts.length === 0 || loading}
            block
          >
            2. Generate Insights
          </Button>

          {insights && (
            <DataSection>
              <h4>Generated Insights</h4>
              <ReactMarkdown
                components={{
                  h4: ({ node, ...props }) => <h4 style={{ marginTop: '8px', marginBottom: '4px' }} {...props} />,
                  h2: ({ node, ...props }) => <h3 style={{ marginTop: '12px', marginBottom: '6px', fontSize: '16px', fontWeight: 'bold' }} {...props} />,
                }}
              >
                {insights}
              </ReactMarkdown>
            </DataSection>
          )}

          <ChatWrapper>
            <h4 style={{ margin: 0 }}>3. Ask Questions About the Data</h4>
            <p style={{ fontSize: '12px', color: '#666', margin: '0 0 8px 0' }}>
              Ask any question about trends, patterns, statistics, or comparisons
            </p>
            <ChatContainer>
              {messages.length === 0 && (
                <div style={{ color: '#999', textAlign: 'center', padding: '20px' }}>
                  No messages yet. Ask a question about the selected charts!
                </div>
              )}
              {messages.map((message) => (
                <MessageBox key={message.id} sender={message.sender}>
                  {message.isLoading ? (
                    <Spin size="small" />
                  ) : (
                    <ReactMarkdown
                      components={{
                        code: ({ node, inline, ...props }) => 
                          inline ? (
                            <code style={{ backgroundColor: 'rgba(0,0,0,0.1)', padding: '2px 4px', borderRadius: '3px' }} {...props} />
                          ) : (
                            <code style={{ display: 'block', backgroundColor: 'rgba(0,0,0,0.1)', padding: '8px', borderRadius: '4px', overflow: 'auto' }} {...props} />
                          )
                      }}
                    >
                      {message.text}
                    </ReactMarkdown>
                  )}
                </MessageBox>
              ))}
            </ChatContainer>

            <TextArea
              value={inputText}
              onChange={e => setInputText(e.target.value)}
              placeholder="e.g., 'Is the ratio changing over time?' or 'What's the total count?'"
              rows={2}
              onKeyPress={handleKeyPress}
              disabled={selectedCharts.length === 0}
            />
            <Button
              type="primary"
              onClick={handleSendMessage}
              disabled={selectedCharts.length === 0 || !inputText.trim()}
              block
            >
              Send Question
            </Button>
          </ChatWrapper>
        </PanelBody>
      )}
    </StyledDrawer>
  );
};

export default InsightsPanel;