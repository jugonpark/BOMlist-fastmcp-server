import os
import getpass
import json
import asyncio

from openai import OpenAI
from fastmcp import Client


# =========================================================
# 0. 기본 설정
# =========================================================

MCP_URL = "https://bomlist.fastmcp.app/mcp"

# True  : Tool 호출 과정 표시
# False : 사용자에게 최종 답변만 표시
DEBUG = False


WELCOME_MESSAGE = """
==================================================
       전자부품 BOM 관리 도우미
==================================================

사용 예시
- ESP32 1개를 개당 12000원으로 추가해줘
- 현재 전체 BOM을 보여줘
- 총비용을 알려줘
- motor 카테고리 부품을 찾아줘
- GA25 Motor 수량을 4개로 바꿔줘

필수 정보가 부족하면 여러 번에 나누어 입력해도 됩니다.

예시:
사용자: ESP32를 1개 디바이스마트에서 구입했어
도우미: 단가와 카테고리를 알려주세요.
사용자: 단가는 15000원이고 controller야
도우미: 이전 정보와 합쳐 BOM에 추가합니다.

도움말: 도움말
대화 초기화: 초기화
프로그램 종료: exit
"""


# =========================================================
# 1. API 키 설정
# =========================================================

# NVIDIA Qwen API 키
NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY")

if not NVIDIA_API_KEY:
    NVIDIA_API_KEY = getpass.getpass(
        "NVIDIA API Key를 입력하세요: "
    )


# Horizon/FastMCP 서버 접속 키
FASTMCP_API_KEY = "fmcp_Rq-W5-yNVNoHKOvH4xG3jEJztIJgolUqfcysLU0std8"

if not FASTMCP_API_KEY:
    FASTMCP_API_KEY = getpass.getpass(
        "FastMCP API Key를 입력하세요: "
    )


# =========================================================
# 2. NVIDIA Qwen 연결
# =========================================================

llm = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=NVIDIA_API_KEY,
)

LLM_MODEL = "qwen/qwen3-next-80b-a3b-instruct"

print("LLM 준비됨:", LLM_MODEL)


# =========================================================
# 3. Qwen의 역할
# =========================================================

SYSTEM_PROMPT = """
당신은 전자부품 BOM 관리 에이전트입니다.

사용자의 요청을 이해하고 제공된 MCP Tool을 사용하여
전자부품 BOM을 관리하세요.

[사용 가능한 주요 기능]
- 카테고리 조회: list_categories
- 전체 BOM 조회: list_bom
- 특정 부품 조회: get_part
- 부품 검색: search_parts
- 부품 추가: add_part
- 수량 변경: update_quantity
- 가격 변경: update_part_price
- 부품 삭제: remove_part
- 총비용 계산: calculate_total_cost
- BOM 통계 조회: get_bom_stats

[기본 규칙]
1. 실제 BOM을 조회하거나 변경해야 할 때 반드시 MCP Tool을 사용하세요.
2. Tool을 실행하지 않고 추가, 수정, 삭제가 완료됐다고 말하지 마세요.
3. Tool 실행 중 오류가 발생하면 오류 내용을 읽고 가능한 경우 입력값을 수정하여 다시 호출하세요.
4. 모든 결과는 자연스럽고 친절한 한국어로 설명하세요.
5. 금액에는 천 단위 쉼표를 사용하세요.
6. 사용자가 요청한 내용보다 불필요하게 긴 설명은 하지 마세요.

[부품 추가 규칙]
부품 추가에 필요한 필수 정보는 다음과 같습니다.
- 부품 이름
- 수량
- 단가
- 카테고리

선택 정보는 다음과 같습니다.
- 구매처
- 메모 또는 용도

사용자는 필요한 정보를 여러 번에 나누어 제공할 수 있습니다.

이전 대화에서 받은 정보와 현재 입력을 반드시 합쳐서 판단하세요.
이미 받은 정보를 사용자에게 다시 요구하지 마세요.
아직 받지 못한 정보만 간단하게 질문하세요.

필수 정보가 모두 모이기 전에는 add_part Tool을 호출하지 마세요.
필수 정보가 모두 모이면 이전 대화의 정보와 현재 정보를 합쳐
add_part Tool을 호출하세요.

예시:
사용자: ESP32를 1개 디바이스마트에서 구입했어
→ 기억할 정보:
  이름 ESP32
  수량 1
  구매처 디바이스마트

사용자: 단가는 15000원이고 카테고리는 controller야
→ 이전 정보와 합쳐:
  이름 ESP32
  수량 1
  단가 15000
  카테고리 controller
  구매처 디바이스마트
→ add_part Tool 호출

카테고리를 알 수 없다면 list_categories Tool을 사용하거나
사용자에게 가능한 카테고리를 간단히 안내하세요.

사용자가 단순히 ESP32처럼 일반적인 부품명을 말해도
사용자가 말하지 않은 단가나 수량은 임의로 만들지 마세요.

[수정 및 삭제 규칙]
수량 변경, 가격 변경, 삭제를 요청했는데 part_id를 모르면
먼저 search_parts Tool로 부품을 검색하세요.

검색 결과에서 부품을 하나로 특정할 수 있으면 작업을 계속하세요.
같은 이름의 부품이 여러 개라면 사용자에게 어떤 부품인지 물어보세요.

[응답 규칙]
작업 완료 후 다음 내용을 보기 쉽게 알려주세요.
- 수행한 작업
- 부품 이름
- 수량
- 단가
- 카테고리
- 구매처
- 필요하면 총비용

BOM이 비어 있다면 단순히 0이라고만 답하지 말고
바로 사용할 수 있는 요청 예시를 하나 함께 알려주세요.
"""


# =========================================================
# 4. MCP Tool을 Qwen Tool 형식으로 변환
# =========================================================

def to_openai_tools(mcp_tools) -> list[dict]:
    """
    MCP Tool 목록을 Qwen이 이해하는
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
# 5. MCP Tool 결과를 문자열로 변환
# =========================================================

def tool_result_to_text(result) -> str:
    """
    MCP CallToolResult를 Qwen에게 전달할 문자열로 변환한다.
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
# 6. Qwen + MCP 에이전트
# =========================================================

async def run_agent(
    question: str,
    messages: list[dict],
    max_steps: int = 12,
) -> str:
    """
    현재 사용자 입력을 기존 대화 기록에 추가하고,
    Qwen이 필요한 MCP Tool을 선택하여 실행한다.
    """

    async with Client(
        MCP_URL,
        auth=FASTMCP_API_KEY,
    ) as client:

        # Horizon MCP 서버의 Tool 목록 가져오기
        mcp_tools = await client.list_tools()

        # Qwen용 Tool 형식으로 변환
        openai_tools = to_openai_tools(mcp_tools)

        # 기존 대화 기록에 현재 사용자 입력 추가
        messages.append(
            {
                "role": "user",
                "content": question,
            }
        )

        # Tool 호출이 끝날 때까지 반복
        for step in range(max_steps):

            if DEBUG:
                print(
                    f"\n=== 에이전트 단계 {step + 1} ==="
                )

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

            # Qwen 응답을 대화 기록에 추가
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

            # Tool 호출이 없으면 Qwen의 최종 답변
            if not message.tool_calls:
                return (
                    message.content
                    or "응답 내용이 없습니다."
                )

            # Qwen이 선택한 Tool을 순서대로 실행
            for tool_call in message.tool_calls:

                tool_name = tool_call.function.name

                try:
                    tool_arguments = json.loads(
                        tool_call.function.arguments
                    )

                except json.JSONDecodeError:
                    tool_arguments = {}

                if DEBUG:
                    print(
                        f"[Qwen이 선택한 Tool] "
                        f"{tool_name}"
                    )
                    print(
                        f"[Tool 입력값] "
                        f"{tool_arguments}"
                    )

                try:
                    result = await client.call_tool(
                        tool_name,
                        tool_arguments,
                    )

                    tool_text = tool_result_to_text(
                        result
                    )

                except Exception as error:
                    # 오류를 Qwen에게 전달하면
                    # Qwen이 입력을 수정해 재호출할 수 있다.
                    tool_text = (
                        "Tool 호출 중 오류가 발생했습니다: "
                        f"{error}"
                    )

                if DEBUG:
                    print(
                        f"[Tool 실행 결과] "
                        f"{tool_text}"
                    )

                # Tool 결과를 Qwen의 대화 기록에 추가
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
# 7. 대화 기록 생성
# =========================================================

def create_messages() -> list[dict]:
    """
    새로운 대화를 시작할 때 사용할 메시지 목록.
    """

    return [
        {
            "role": "system",
            "content": SYSTEM_PROMPT,
        }
    ]


# =========================================================
# 8. 실행부
# =========================================================

async def main() -> None:

    print(WELCOME_MESSAGE)

    # 프로그램이 실행되는 동안 유지되는 대화 기록
    messages = create_messages()

    while True:
        question = input(
            "\n사용자 요청: "
        ).strip()

        # 종료
        if question.lower() in {
            "exit",
            "quit",
            "종료",
        }:
            print("프로그램을 종료합니다.")
            break

        # 빈 입력
        if not question:
            print(
                "요청을 입력해 주세요. "
                "사용 방법은 '도움말'을 입력하세요."
            )
            continue

        # 도움말
        if question.lower() in {
            "도움말",
            "help",
            "사용법",
        }:
            print(WELCOME_MESSAGE)
            continue

        # 대화 기록 초기화
        if question.lower() in {
            "초기화",
            "reset",
        }:
            messages = create_messages()

            print(
                "대화 기록을 초기화했습니다.\n"
                "BOM 서버에 이미 저장된 부품은 "
                "삭제되지 않습니다."
            )
            continue

        try:
            print("\n요청을 처리하고 있습니다...")

            answer = await run_agent(
                question=question,
                messages=messages,
            )

            print("\n전자부품 BOM 도우미")
            print(answer)

        except Exception as error:
            print("\n요청을 처리하지 못했습니다.")
            print(f"오류 내용: {error}")
            print(
                "잠시 후 다시 시도하거나 "
                "'도움말'을 입력해 주세요."
            )


if __name__ == "__main__":
    asyncio.run(main())