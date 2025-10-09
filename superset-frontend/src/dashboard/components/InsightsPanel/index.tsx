import React, { useState, useEffect, useMemo } from 'react';
import { styled, SupersetClient } from '@superset-ui/core';
import { Drawer, Input, Spin, Alert, Checkbox, Button, Card, Tag, message } from 'antd';
import { useSelector } from 'react-redux';
import { useDashboardCharts, useDashboardDatasets } from 'src/hooks/apiResources';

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

interface Chart {
  id: number;
  slice_name: string;
  viz_type: string;
}

const InsightsPanel: React.FC<InsightsPanelProps> = ({ visible, onClose, dashboardId }) => {
  const [inputText, setInputText] = useState('');
  const [messages, setMessages] = useState<string[]>([]);
  const [insights, setInsights] = useState<string[]>([]);
  const [selectedChartIds, setSelectedChartIds] = useState<number[]>([]);
  const [isGeneratingInsights, setIsGeneratingInsights] = useState(false);

  const chartStates = useSelector((state: any) => state.charts);
  const { result: charts, error: chartsError } = useDashboardCharts(dashboardId);
  const { result: datasets, error: datasetsError } = useDashboardDatasets(dashboardId);

  const selectedCharts = useMemo(() => {
    return (charts as Chart[])?.filter(chart => selectedChartIds.includes(chart.id)) || [];
  }, [charts, selectedChartIds]);

  const handleChartSelection = (chartId: number, checked: boolean) => {
    setSelectedChartIds(prev =>
      checked ? [...prev, chartId] : prev.filter(id => id !== chartId)
    );
  };

  const selectAllCharts = () => {
    setSelectedChartIds((charts as Chart[])?.map(chart => chart.id) || []);
  };

  const deselectAllCharts = () => {
    setSelectedChartIds([]);
  };

  const handleGenerateInsights = async () => {
    if (selectedChartIds.length === 0) {
      message.warning('Please select at least one chart to analyze.');
      return;
    }

    setIsGeneratingInsights(true);
    setInsights(['🤖 Analyzing chart data...']);

    try {
      const chartDataForLLM = selectedCharts
        .map(chart => {
          const chartState = chartStates[chart.id];
          const queryResponse = chartState?.queriesResponse?.[0];
          if (queryResponse?.data) {
            return {
              chartName: chart.slice_name,
              chartType: chart.viz_type,
              data: queryResponse.data.slice(0, 100),
              columns: Object.keys(queryResponse.data[0] || {}),
            };
          }
          return null;
        }).filter(Boolean);

      if (chartDataForLLM.length === 0) {
        message.error('No data available for the selected charts.');
        setInsights(['⚠️ No data found for the selected charts.']);
        setIsGeneratingInsights(false);
        return;
      }

      console.log('Sending to LLM API:', { charts: chartDataForLLM });

      const { json } = await SupersetClient.post({
        endpoint: '/api/v1/llm/analyze-charts',
        body: JSON.stringify({
          charts: chartDataForLLM,
          context: `Dashboard analysis for ${selectedCharts.length} charts.`,
        }),
        headers: { 'Content-Type': 'application/json' },
      });

      const llmInsights = json.insights;
      const insightLines = llmInsights
        ? llmInsights.split('\n').filter((line: string) => line.trim())
        : ['No insights were generated.'];
      
      setInsights(insightLines);
      message.success('Insights generated successfully!');

    } catch (error) {
      console.error('Failed to generate insights:', error);
      message.error('Failed to generate insights from the LLM.');
      setInsights(['❌ There was an error generating insights. Check the console for details.']);
    } finally {
      setIsGeneratingInsights(false);
    }
  };

  const handleSendMessage = () => {
    if (inputText.trim()) {
      setMessages(prev => [...prev, `You: ${inputText}`]);
      let response = 'I can analyze your dashboard data. ';
      if (charts && datasets) {
        response += `This dashboard has ${(charts as Chart[]).length} charts using ${(datasets as any[]).length} datasets. `;
        response += 'What specific insights would you like me to analyze?';
      } else {
        response += 'Loading dashboard data...';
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
      width={450}
    >
      {hasError && ( <Alert message="Error" description="Could not load data" type="error" /> )}
      {isLoading && ( <Spin /> )}

      {!isLoading && !hasError && (
        <>
          <Card title="Select Charts to Analyze" size="small">
            <div style={{ marginBottom: 8 }}>
              <Button size="small" onClick={selectAllCharts} style={{ marginRight: 8 }}>
                Select All
              </Button>
              <Button size="small" onClick={deselectAllCharts}>
                Deselect All
              </Button>
            </div>
            <div style={{ maxHeight: 200, overflowY: 'auto' }}>
              {(charts as Chart[])?.map(chart => (
                <div key={chart.id}>
                  <Checkbox
                    checked={selectedChartIds.includes(chart.id)}
                    onChange={e => handleChartSelection(chart.id, e.target.checked)}
                  >
                    <span style={{ fontSize: '12px' }}>
                      {chart.slice_name}{' '}
                      <Tag>{chart.viz_type}</Tag>
                    </span>
                  </Checkbox>
                </div>
              ))}
            </div>
          </Card>

          <Button
            type="primary"
            onClick={handleGenerateInsights}
            loading={isGeneratingInsights}
            style={{ width: '100%' }}
          >
            {isGeneratingInsights ? 'Analyzing...' : 'Generate Insights'}
          </Button>

          <DataSection>
            <h4>Dashboard Insights</h4>
            {insights.map((insight, index) => (
              <div key={index}>{insight}</div>
            ))}
          </DataSection>

          <ChatContainer>
            {messages.length === 0 ? (
              <MessageBox>
                Welcome to Dashboard Insights! I can analyze your dashboard data. Ask me about charts, datasets, or metrics.
              </MessageBox>
            ) : (
              messages.map((message, index) => <MessageBox key={index}>{message}</MessageBox>)
            )}
          </ChatContainer>

          <div>
            <TextArea
              value={inputText}
              onChange={e => setInputText(e.target.value)}
              placeholder="Ask about your dashboard data..."
              rows={3}
              onPressEnter={e => {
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