import os
import getpass
import json
import asyncio

from openai import OpenAI
from fastmcp import Client

MCP_URL = "https://bomlist.fastmcp.app/mcp"
KEY =  "fmcp_Rq-W5-yNVNoHKOvH4xG3jEJztIJgolUqfcysLU0std8"

# =========================================================
# 1. NVIDIA Qwen 연결
# =========================================================

NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY")
if not NVIDIA_API_KEY:
    NVIDIA_API_KEY = getpass.getpass(
        "NVIDIA API Key를 입력하세요: "
    )


llm = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=NVIDIA_API_KEY,
)


LLM_MODEL = "qwen/qwen3-next-80b-a3b-instruct"

print("LLM 준비됨:", LLM_MODEL)


# =========================================================
# 2. Qwen의 역할
# =========================================================

SYSTEM_PROMPT = """
당신은 전자부품 BOM 관리 에이전트입니다.

사용자의 요청을 처리할 때 제공된 MCP Tool을 적극적으로 사용하세요.

규칙:
1. 부품을 추가하기 전에 필요한 입력값을 확인하세요.
2. 카테고리를 모르면 list_categories Tool을 사용하세요.
3. BOM에 부품을 추가할 때 add_part Tool을 사용하세요.
4. 수량 변경은 update_quantity Tool을 사용하세요.
5. 가격 변경은 update_part_price Tool을 사용하세요.
6. 부품 검색은 search_parts Tool을 사용하세요.
7. 전체 비용은 calculate_total_cost Tool을 사용하세요.
8. Tool 실행 중 오류가 발생하면 오류 내용을 읽고 입력값을 수정해 다시 시도하세요.
9. Tool을 사용하지 않고 BOM이 변경되었다고 주장하면 안 됩니다.
10. 모든 작업이 끝나면 수행한 작업과 최종 결과를 한국어로 설명하세요.
"""


# =========================================================
# 3. MCP Tool → Qwen Tool 형식 변환
# =========================================================

def to_openai_tools(mcp_tools) -> list[dict]:
    """
    MCP Tool 목록을 Qwen이 이해할 수 있는
    OpenAI function-calling 형식으로 변환한다.
    """

    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.inputSchema,
            },
        }
        for tool in mcp_tools
    ]


# =========================================================
# 4. MCP 실행 결과를 문자열로 변환
# =========================================================

def tool_result_to_text(result) -> str:
    """
    MCP CallToolResult를 Qwen에게 전달할
    JSON 문자열로 변환한다.
    """

    if result.structured_content is not None:
        text = json.dumps(
            result.structured_content,
            ensure_ascii=False,
            default=str,
        )
    else:
        contents = []

        for content in result.content:
            if hasattr(content, "text"):
                contents.append(content.text)
            else:
                contents.append(str(content))

        text = "\n".join(contents)

    if result.is_error:
        return f"MCP Tool 실행 오류: {text}"

    return text


# =========================================================
# 5. Qwen + MCP 에이전트
# =========================================================

async def run_agent(
    question: str,
    max_steps: int = 12,
) -> str:
    """
    Qwen이 사용자의 요청을 분석하고,
    필요한 MCP Tool을 선택하여 실행한다.
    """

    async with Client(MCP_URL, auth= KEY) as client:

        # MCP 서버에 등록된 Tool 목록
        mcp_tools = await client.list_tools()

        # Qwen이 이해하는 형식으로 변환
        openai_tools = to_openai_tools(mcp_tools)

        messages = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": question,
            },
        ]

        for step in range(max_steps):

            print(f"\n=== 에이전트 단계 {step + 1} ===")

            response = llm.chat.completions.create(
                model=LLM_MODEL,
                messages=messages,
                tools=openai_tools,
                tool_choice="auto",
                temperature=0.2,
                max_tokens=1000,
                extra_body={
                    "chat_template_kwargs": {
                        "enable_thinking": False
                    }
                },
            )

            message = response.choices[0].message

            # Qwen의 응답을 대화 기록에 추가
            assistant_message = {
                "role": "assistant",
                "content": message.content or "",
            }

            if message.tool_calls:
                assistant_message["tool_calls"] = [
                    tool_call.model_dump()
                    for tool_call in message.tool_calls
                ]

            messages.append(assistant_message)

            # Tool 호출이 없으면 최종 답변
            if not message.tool_calls:
                return message.content or "응답 내용이 없습니다."

            # Qwen이 요청한 Tool을 차례대로 실행
            for tool_call in message.tool_calls:

                tool_name = tool_call.function.name

                try:
                    tool_arguments = json.loads(
                        tool_call.function.arguments
                    )
                except json.JSONDecodeError:
                    tool_arguments = {}

                print(f"[Qwen이 선택한 Tool] {tool_name}")
                print(f"[Tool 입력값] {tool_arguments}")

                try:
                    result = await client.call_tool(
                        tool_name,
                        tool_arguments,
                    )

                    tool_text = tool_result_to_text(result)

                except Exception as error:
                    # 오류도 Qwen에게 다시 전달한다.
                    # 그러면 Qwen이 입력값을 수정해서 재호출할 수 있다.
                    tool_text = (
                        f"Tool 호출 중 오류가 발생했습니다: {error}"
                    )

                print(f"[Tool 실행 결과] {tool_text}")

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "name": tool_name,
                        "content": tool_text,
                    }
                )

        return (
            "최대 Tool 호출 단계를 초과했습니다. "
            "요청을 조금 더 단순하게 입력해 주세요."
        )


# =========================================================
# 6. 실행부
# =========================================================

async def main() -> None:

    print("\n전자부품 BOM 관리 에이전트")
    print("종료하려면 exit를 입력하세요.")

    while True:
        question = input("\n사용자 요청: ").strip()

        if question.lower() in {"exit", "quit", "종료"}:
            print("프로그램을 종료합니다.")
            break

        if not question:
            print("요청을 입력해 주세요.")
            continue

        try:
            answer = await run_agent(question)

            print("\n=== Qwen 최종 답변 ===")
            print(answer)

        except Exception as error:
            print("\n[에이전트 실행 오류]")
            print(error)


if __name__ == "__main__":
    asyncio.run(main())