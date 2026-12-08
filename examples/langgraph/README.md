# The same bugs, in LangGraph

A minimal LangGraph agent (`StateGraph` + `ToolNode` + `InMemorySaver`) with the project's `get_order` tool. Three bugs that are easy to write in LangChain code, each one line away from the correct version, are switched on by a `Bugs` flag in [lg_chatbot.py](lg_chatbot.py):

| Flag | Buggy code | What happens |
|---|---|---|
| `trim_first` | `trim_messages(..., strategy="first")` | The oldest messages are kept; the user's new question can be trimmed away. |
| `no_start_on` | `trim_messages(..., strategy="last")` without `start_on="human"` | The window can start on a `ToolMessage` whose tool call was cut off. The API rejects the request, and every retry. |
| `shared_thread` | `{"configurable": {"thread_id": "1"}}` | Every user and session shares one checkpointed conversation. |

The model is a recording fake that checks tool pairing the way the API does, so the tests run without an API key. Replace it with a real chat model (for example `langchain_anthropic.ChatAnthropic`) and the graph is unchanged.

```bash
pip install -r requirements-langgraph.txt   # from the repository root
pytest examples/langgraph -v -s
```
