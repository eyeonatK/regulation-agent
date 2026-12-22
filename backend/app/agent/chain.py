from __future__ import annotations

from pathlib import Path

from langchain_core.messages import SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda

from app.integrations.ports import LLMPort, LLMResult

PROMPT_DIR = Path(__file__).parent / "prompts"


def load_prompt(name: str) -> str:
    path = PROMPT_DIR / f"{name}.md"
    if not path.is_file():
        raise FileNotFoundError(f"프롬프트 파일을 찾을 수 없습니다: {path}")
    return path.read_text(encoding="utf-8").strip()


def build_prompt(*, system_prompt: str | None = None) -> ChatPromptTemplate:
    system_prompt = system_prompt or load_prompt("answer_system")
    return ChatPromptTemplate.from_messages(
        [
            SystemMessage(content=system_prompt),
            ("human", "{question}"),
        ]
    )


def build_result_chain(
    llm: LLMPort,
    *,
    system_prompt: str | None = None,
    contexts: list[dict] | None = None,
    user: dict | None = None,
) -> Runnable:
    prompt = build_prompt(system_prompt=system_prompt)
    port_contexts: list[dict] = [] if contexts is None else contexts
    port_user: dict = {} if user is None else user

    def call_port(value) -> LLMResult:
        messages = value.to_messages()
        question = str(messages[-1].content)
        if system_prompt is None:
            return llm.answer(question=question, contexts=port_contexts, user=port_user)
        return llm.answer(question=question, contexts=port_contexts, user=port_user,
                          system=str(messages[0].content))

    llm_step = RunnableLambda(call_port).with_config(run_name="LLMPort")

    return prompt | llm_step
