import os
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage
from dotenv import load_dotenv
from tools.llm_utils import DEFAULT_MODEL

load_dotenv()
llm = ChatGoogleGenerativeAI(
    model=DEFAULT_MODEL,
    google_api_key=os.getenv("GOOGLE_API_KEY"),
    temperature=0.3
)
dt = llm.invoke([HumanMessage(content="Hello world")])
print(dt.content)
