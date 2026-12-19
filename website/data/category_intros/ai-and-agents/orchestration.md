For an AI agent in Python, start with LangChain if the model chooses which tools to call. Use LangGraph when your code decides what runs next.

How to choose:

- The model decides when to call a tool: LangChain
- Your code decides which branch to take: LangGraph
- Typed dependencies and validated output: Pydantic AI
- A new role in an existing crew: CrewAI

### LangChain

Pick LangChain if you want your support bot to [decide when to search the docs](https://docs.langchain.com/oss/python/langchain/tools). Pass your model and a search tool to [`create_agent()`](https://docs.langchain.com/oss/python/langchain/agents).

### LangGraph

Use LangGraph if you want to [write the routing rules](https://docs.langchain.com/oss/python/langgraph/thinking-in-graph-api) for your support bot. For product questions, search the docs. For bug reports, file a ticket. Make each step a node in a `StateGraph`.

### Pydantic AI

Pick Pydantic AI if you want to [type-check the dependencies](https://pydantic.dev/docs/ai/core-concepts/dependencies/) your tools use. For a support bot, give [`Agent`](https://pydantic.dev/docs/ai/overview/) a dataclass for the customer ID and database connection, and a Pydantic model to validate the reply's fields.

### CrewAI

Stick with CrewAI if you're adding a [writer to a research crew](https://docs.crewai.com/en/concepts/agents). Give the writer a [`Task`](https://docs.crewai.com/en/concepts/tasks) with the researcher's findings as context and a report as the expected output.
