import os
import sys
# Add the parent directory to sys.path to allow importing from adk_utils
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import asyncio
from dotenv import load_dotenv
from google.adk import Agent
from google.adk.models.lite_llm import LiteLlm
from google.adk.runners import InMemoryRunner
from google.adk.sessions import Session
from google.genai import types
from google.adk.models import Gemini, LlmResponse
from google.adk.apps.app import App

from adk_utils.plugins import Graceful429Plugin

from pydantic import BaseModel, Field

class CountryCapital(BaseModel):
  capital: str = Field(description="A country's capital.")

# Retry options help avoid the occasional error from popular models
# receiving too many requests at once.
retry_options = types.HttpRetryOptions(initial_delay=1, attempts=6)
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from callback_logging import log_query_to_model, log_model_response
import google.cloud.logging

# 1. Load environment variables from the agent directory's .env file
load_dotenv()
google_cloud_project = os.getenv("GOOGLE_CLOUD_PROJECT")
google_cloud_location = os.getenv("GOOGLE_CLOUD_LOCATION")
google_genai_use_vertexai = os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "1")
model_name = os.getenv("MODEL")

cloud_logging_client = google.cloud.logging.Client()
cloud_logging_client.setup_logging()

# Define the LM Studio model as a LiteLlm instance
# The model name here doesn't matter much as long as
# LM Studio has one loaded.
local_model = LiteLlm(
    model=f"{model_name}",
    api_base="http://localhost:1234/v1",
    api_key="not-needed"  # LM Studio doesn't require a real key
)

# Create an async main function
async def main():

    # 2. Set or load other variables
    app_name = 'app_agent'
    user_id_1 = 'user1'

    # 3. Define Your Agent
    root_agent = Agent(
        model=local_model,
        name="trivia_agent",
            instruction="Answer questions.",
        before_model_callback=log_query_to_model,
        after_model_callback=log_model_response,
        output_schema=CountryCapital,
    )

    graceful_plugin = Graceful429Plugin(
        name="graceful_429_plugin",
        fallback_text='{"capital": "Paris (Mocked due to Quota)"}'
    )

    # UNCOMMENT THE LINE BELOW TO TEST FAILOVER:
    # graceful_plugin.apply_test_failover(root_agent)

    graceful_plugin.apply_429_interceptor(root_agent)

    app = App(
        name=app_name,
        root_agent=root_agent,
        plugins=[graceful_plugin]
    )

    # 3. Create a Runner
    runner = InMemoryRunner(app=app)

    # 4. Create a session
    my_session = await runner.session_service.create_session(
        app_name=app_name, user_id=user_id_1
    )

    # 5. Prepare a function to package a user's message as
    # genai.types.Content, run it asynchronously, and iterate
    # through the response
    async def run_prompt(session: Session, new_message: str):
        content = types.Content(
                role='user', parts=[types.Part.from_text(text=new_message)]
            )
        print('** User says:', content.model_dump(exclude_none=True))
        async for event in runner.run_async(
            user_id=user_id_1,
            session_id=session.id,
            new_message=content,
        ):
            if event.content.parts and event.content.parts[0].text:
                print(f'** {event.author}: {event.content.parts[0].text}')

        cloud_logging_client.close()


    # 6. Use this function on a new query
    query = "What is the capital of France?"
    await run_prompt(my_session, query)

if __name__ == "__main__":
    asyncio.run(main())
