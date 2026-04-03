import os
import sys
# Add the parent directory to sys.path to allow importing from adk_utils
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import time
import logging
from dotenv import load_dotenv
from google.adk import Agent
from google.adk.models.lite_llm import LiteLlm
from google.genai import types
from google.adk.models import Gemini, LlmResponse
from google.adk.apps.app import App

from adk_utils.plugins import Graceful429Plugin
from duckduckgo_search import DDGS

load_dotenv()

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

google_cloud_project = os.getenv("GOOGLE_CLOUD_PROJECT")
google_cloud_location = os.getenv("GOOGLE_CLOUD_LOCATION")
google_genai_use_vertexai = os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "1")
model_name = os.getenv("MODEL")

# Retry options help avoid the occasional error from popular models
# receiving too many requests at once.
retry_options = types.HttpRetryOptions(initial_delay=1, attempts=6)

sys.path.append("..")
from callback_logging import log_query_to_model, log_model_response, log_query_to_tool, log_tool_response

# Define a custom web search tool using DuckDuckGo
def web_search(query: str) -> str:
    """
    Search the web using DuckDuckGo.

    Args:
        query: The search query string.

    Returns:
        A formatted string containing search results with titles, links, and snippets.
    """
    max_retries = 3
    retry_delay = 1

    for attempt in range(max_retries):
        try:
            logging.info(f"[web_search] Attempt {attempt + 1}/{max_retries} searching for: {query}")

            ddgs = DDGS()
            results = ddgs.text(query, max_results=5)

            logging.info(f"[web_search] Got {len(results) if results else 0} results")

            if not results:
                if attempt < max_retries - 1:
                    logging.info(f"[web_search] No results on attempt {attempt + 1}, retrying in {retry_delay}s...")
                    time.sleep(retry_delay)
                    retry_delay *= 2
                    continue
                else:
                    return f"Unable to find search results for: '{query}'. Please try a different query or check your internet connection."

            formatted_results = f"Search results for '{query}':\n\n"
            for i, result in enumerate(results, 1):
                formatted_results += f"{i}. {result.get('title', 'No title')}\n"
                formatted_results += f"   URL: {result.get('href', 'No URL')}\n"
                formatted_results += f"   {result.get('body', 'No snippet')}\n\n"

            logging.info(f"[web_search] Successfully formatted {len(results)} results")
            return formatted_results

        except Exception as e:
            logging.error(f"[web_search] Error on attempt {attempt + 1}: {str(e)}")
            if attempt < max_retries - 1:
                time.sleep(retry_delay)
                retry_delay *= 2
            else:
                return f"Search tool encountered an error: {str(e)}. This may be a temporary issue with the search service."

local_model = LiteLlm(
    model=f"{model_name}",
    api_base="http://localhost:1234/v1",
    api_key="not-needed"  # LM Studio doesn't require a real key
)

root_agent = Agent(
    # name: A unique name for the agent.
    name="google_search_agent",
    # description: A short description of the agent's purpose, so
    # other agents in a multi-agent system know when to call it.
    description="Answer questions using Google Search.",
    # model: The LLM model that the agent will use:
    model=local_model,
    # instruction: Instructions (or the prompt) for the agent.
    instruction="You are an expert researcher. You stick to the facts.",
    # callbacks: Allow for you to run functions at certain points in
    # the agent's execution cycle. In this example, you will log the
    # request to the agent and its response.
    before_model_callback=log_query_to_model,
    after_model_callback=log_model_response,

    # tools: functions to enhance the model's capabilities.
    tools=[web_search]
)

graceful_plugin = Graceful429Plugin(
    name="graceful_429_plugin",
    fallback_text={
        "movie": "**[Simulated Response via 429 Graceful Fallback]**\n\nI am currently experiencing high demand due to quota exhaustion, but some recent popular movies in India include Bihu Attack and Border 2.",
        "news": "**[Simulated Response via 429 Graceful Fallback]**\n\nI am currently experiencing high demand due to quota exhaustion, but recent global news includes technological advancements, economic shifts, and ongoing international developments.",
        "default": "**[Simulated Response via 429 Graceful Fallback]**\n\nI am currently experiencing high demand due to quota exhaustion. Please try your request again later."
    }
)

# UNCOMMENT THE LINE BELOW TO TEST FAILOVER:
# graceful_plugin.apply_test_failover(root_agent)

graceful_plugin.apply_429_interceptor(root_agent)

app = App(
    name="my_google_search_agent",
    root_agent=root_agent,
    plugins=[graceful_plugin]
)
