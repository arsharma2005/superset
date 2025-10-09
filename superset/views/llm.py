from flask import request, jsonify
from flask_appbuilder.api import BaseApi, expose
from flask_appbuilder.security.decorators import has_access_api
import requests  # Import the requests library
import json
import os
import logging

logger = logging.getLogger(__name__)

class LLMApi(BaseApi):
    resource_name = "llm"

    @expose("/analyze-charts", methods=["POST"])
    @has_access_api
    def analyze_charts(self):
        """Analyze chart data using a local Ollama LLM"""
        try:
            logger.info("LLM analyze-charts endpoint called")

            data = request.get_json()
            if not data:
                logger.error("No JSON data received")
                return jsonify({"message": "No JSON data provided"}), 400

            charts_data = data.get('charts', [])
            context = data.get('context', '')
            logger.info(f"Received {len(charts_data)} charts for analysis")

            if not charts_data:
                return jsonify({"message": "No charts data provided"}), 400

            # Prepare prompt for the LLM
            prompt = self._prepare_chart_analysis_prompt(charts_data, context)

            # Call local Ollama API
            ollama_response = self._call_ollama(prompt)

            return jsonify({"insights": ollama_response}), 200

        except Exception as e:
            logger.error(f"LLM analysis error: {str(e)}")
            return jsonify({"message": str(e)}), 400

    def _prepare_chart_analysis_prompt(self, charts_data, context):
        """Prepare structured prompt for LLM analysis"""
        # This function remains the same as your Gemini version
        prompt = f"""You are a business intelligence analyst. Analyze the following dashboard charts and provide actionable insights.

Context: {context}

Charts Data:
"""
        for chart in charts_data:
            prompt += f"""

Chart: {chart.get('chartName', 'Unknown')}
Type: {chart.get('chartType', 'Unknown')}
Data Points: {len(chart.get('data', []))}
Columns: {', '.join(chart.get('columns', []))}

Sample Data (first 5 rows):
{json.dumps(chart.get('data', [])[:5], indent=2)}
"""
        prompt += """

Please provide:
1. 📊 Key trends and patterns you observe
2. 💡 Business insights and implications
3. ⚠️ Any anomalies or concerning patterns
4. 🎯 Actionable recommendations

Format your response with emojis and bullet points for readability.
Focus on business value rather than technical statistics.
Keep each insight concise and actionable.
"""
        return prompt

    def _call_ollama(self, prompt):
        """Call local Ollama API"""
        # Get Ollama host from environment variable, with a default for local Docker
        ollama_host = os.environ.get('OLLAMA_HOST', 'http://host.docker.internal:11434')
        api_url = f"{ollama_host}/api/generate"

        logger.info(f"Calling local Ollama API at {api_url}")

        try:
            payload = {
                "model": "qwen2:0.5b", # Your specified Ollama model
                "prompt": prompt,
                "stream": False,  # We want the full response at once
                "options": {
                    "temperature": 0.7
                }
            }

            response = requests.post(api_url, json=payload, timeout=240) # 2 minute timeout
            response.raise_for_status() # Raise an exception for bad status codes (4xx or 5xx)

            response_json = response.json()
            logger.info("Ollama API response received")

            return response_json.get("response", "") # Extract the text content

        except requests.exceptions.RequestException as e:
            logger.error(f"Ollama API error: {str(e)}")
            raise Exception(f"Failed to call Ollama API. Is Ollama running and accessible at {ollama_host}?")