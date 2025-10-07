import React, { useState, useEffect, useMemo } from 'react';
import { styled } from '@superset-ui/core';
import { Drawer, Input, Spin, Alert, Checkbox, Button, Card, Tag } from 'antd';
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

interface QueryResponse {
  data: Record<string, any>[];
}

const InsightsPanel: React.FC<InsightsPanelProps> = ({ visible, onClose, dashboardId }) => {
  const [inputText, setInputText] = useState('');
  const [messages, setMessages] = useState<string[]>([]);
  const [insights, setInsights] = useState<string[]>([]);
  const [selectedChartIds, setSelectedChartIds] = useState<number[]>([]);
  const [isGeneratingInsights, setIsGeneratingInsights] = useState(false);

  // Redux selector for chart states
  const chartStates = useSelector((state: any) => state.charts);

  // Access dashboard data using Superset hooks
  const { result: charts, error: chartsError } = useDashboardCharts(dashboardId);
  const { result: datasets, error: datasetsError } = useDashboardDatasets(dashboardId);

  // Initialize selected charts (all charts by default)
  useEffect(() => {
    if (charts && selectedChartIds.length === 0) {
      setSelectedChartIds((charts as Chart[]).map(chart => chart.id));
    }
  }, [charts]);

  // Get filtered charts based on selection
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

  // Helper functions for data analysis
  const calculateTrend = (values: number[]) => {
    if (values.length < 2) return 'Insufficient data for trend';
    const first = values[0];
    const last = values[values.length - 1];
    const change = ((last - first) / Math.abs(first)) * 100;

    if (Math.abs(change) < 5) return 'Stable trend';
    if (change > 0) return `Increasing trend (+${change.toFixed(1)}%)`;
    return `Decreasing trend (${change.toFixed(1)}%)`;
  };

  const getMinMax = (values: number[]) => {
    return {
      min: Math.min(...values),
      max: Math.max(...values),
      avg: values.reduce((a, b) => a + b, 0) / values.length,
    };
  };

  const analyzeTimePattern = (data: Record<string, any>[]) => {
    const timestamps = data
      .map(row => new Date(row.__timestamp))
      .sort((a, b) => a.getTime() - b.getTime());
    const start = timestamps[0];
    const end = timestamps[timestamps.length - 1];
    const daysDiff = Math.ceil((end.getTime() - start.getTime()) / (1000 * 60 * 60 * 24));

    return `Data spans ${daysDiff} days (${start.toLocaleDateString()} to ${end.toLocaleDateString()})`;
  };

  const analyzeSelectedChartData = () => {
    const chartInsights: string[] = [];

    selectedCharts.forEach(chart => {
      const chartState: any = chartStates[chart.id];
      const queryResponse: QueryResponse | undefined = chartState?.queriesResponse?.[0];

      if (queryResponse?.data && queryResponse.data.length > 0) {
        const data = queryResponse.data;
        const chartName = chart.slice_name;

        // Basic data analysis
        chartInsights.push(`📊 ${chartName}: Contains ${data.length} data points`);

        // Analyze numeric columns for trends
        const firstRow = data[0];
        const numericColumns = Object.keys(firstRow).filter(
          key => typeof firstRow[key] === 'number' && key !== '__timestamp'
        );

        numericColumns.forEach(column => {
          const values = data.map(row => row[column]).filter(v => v !== null && v !== undefined);
          if (values.length > 1) {
            const trend = calculateTrend(values as number[]);
            const minMax = getMinMax(values as number[]);
            chartInsights.push(
              `📈 ${chartName} - ${column}: ${trend} (Range: ${minMax.min} to ${minMax.max})`
            );
          }
        });

        // Time series analysis if timestamp exists
        if (firstRow.__timestamp) {
          const timeAnalysis = analyzeTimePattern(data);
          chartInsights.push(`📅 ${chartName}: ${timeAnalysis}`);
        }
      } else {
        chartInsights.push(`⚠️ ${chart.slice_name}: No data available or chart not loaded`);
      }
    });

    return chartInsights;
  };

  const generateComprehensiveInsights = () => {
    if (!selectedCharts.length) return;

    setIsGeneratingInsights(true);
    const newInsights: string[] = [];

    try {
      // Basic dashboard insights
      newInsights.push(`📊 Analyzing ${selectedCharts.length} of ${(charts as Chart[])?.length || 0} charts`);

      // Chart type distribution
      const chartTypes = selectedCharts.reduce((acc: Record<string, number>, chart) => {
        const vizType = chart.viz_type || 'unknown';
        acc[vizType] = (acc[vizType] || 0) + 1;
        return acc;
      }, {} as Record<string, number>);

      Object.entries(chartTypes).forEach(([type, count]) => {
        newInsights.push(`📈 ${count} ${type.replace('_', ' ')} chart(s)`);
      });

      // Actual chart data analysis
      const chartDataInsights = analyzeSelectedChartData();
      newInsights.push(...chartDataInsights);

      setInsights(newInsights);
    } catch (error) {
      console.error('Error generating insights:', error);
      newInsights.push('⚠️ Error analyzing some chart data');
      setInsights(newInsights);
    } finally {
      setIsGeneratingInsights(false);
    }
  };

  // Auto-generate insights when selection changes
  useEffect(() => {
    if (selectedCharts.length > 0 && visible) {
      generateComprehensiveInsights();
    }
  }, [selectedCharts, visible, chartStates]);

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
          <Card title="Select Charts to Analyze" size="small" style={{ marginBottom: 16 }}>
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
                <div key={chart.id} style={{ marginBottom: 4 }}>
                  <Checkbox
                    checked={selectedChartIds.includes(chart.id)}
                    onChange={e => handleChartSelection(chart.id, e.target.checked)}
                  >
                    <span style={{ fontSize: '12px' }}>
                      {chart.slice_name}{' '}
                      <Tag style={{ marginLeft: 4 }}>
                        {chart.viz_type}
                      </Tag>
                    </span>
                  </Checkbox>
                </div>
              ))}
            </div>
          </Card>

          <Button
            type="primary"
            onClick={generateComprehensiveInsights}
            loading={isGeneratingInsights}
            style={{ marginBottom: 16, width: '100%' }}
          >
            {isGeneratingInsights ? 'Analyzing...' : 'Generate Insights'}
          </Button>

          <DataSection>
            <h4>Dashboard Insights</h4>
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
