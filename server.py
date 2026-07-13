from fastmcp import FastMCP
from pydantic import BaseModel


# =========================================================
# 1. MCP 서버 생성
# =========================================================

mcp = FastMCP("ElectroBOMServer")


# =========================================================
# 2. 서버 데이터
# =========================================================

# 현재 프로젝트의 BOM을 저장한다.
# 서버가 종료되면 데이터는 초기화된다.
BOM: list[dict] = []


# 사용할 수 있는 부품 카테고리
ALLOWED_CATEGORIES = {
    "controller",      # ESP32, Arduino, Raspberry Pi
    "sensor",          # 초음파 센서, IMU, 카메라
    "motor",           # DC 모터, 서보모터
    "driver",          # 모터 드라이버
    "power",           # 배터리, 전원 모듈
    "communication",   # Wi-Fi, BLE, UART 모듈
    "mechanical",      # 바퀴, 프레임, 샤프트
    "etc",
}


# =========================================================
# 3. 구조화 출력 모델
# =========================================================

class PartResult(BaseModel):
    """BOM에 저장된 부품 한 개의 출력 구조"""

    part_id: int
    name: str
    category: str
    quantity: int
    unit_price: int
    supplier: str
    note: str
    subtotal: int


class CostSummary(BaseModel):
    """전체 비용 계산 결과"""

    part_types: int
    total_quantity: int
    total_cost: int
    currency: str


class BomStats(BaseModel):
    """BOM 전체 통계"""

    part_types: int
    total_quantity: int
    category_count: int
    total_cost: int


# =========================================================
# 4. 서버 내부 보조 함수
# MCP Tool로 공개되지 않고 서버 안에서만 사용된다.
# =========================================================

def _next_part_id() -> int:
    """다음 부품 ID를 만든다."""

    if not BOM:
        return 1

    return max(part["part_id"] for part in BOM) + 1


def _get_part_or_error(part_id: int) -> dict:
    """part_id로 부품을 찾고, 없으면 친절한 오류를 발생시킨다."""

    for part in BOM:
        if part["part_id"] == part_id:
            return part

    available_ids = [part["part_id"] for part in BOM]

    raise ValueError(
        f"part_id={part_id}인 부품이 없습니다. "
        f"현재 등록된 part_id는 {available_ids or '없음'}입니다."
    )


def _validate_category(category: str) -> str:
    """카테고리를 정리하고 사용 가능한 값인지 검사한다."""

    cleaned_category = category.strip().lower()

    if cleaned_category not in ALLOWED_CATEGORIES:
        raise ValueError(
            f"지원하지 않는 category입니다: '{category}'. "
            f"사용 가능한 category는 "
            f"{sorted(ALLOWED_CATEGORIES)}입니다."
        )

    return cleaned_category


def _to_part_result(part: dict) -> PartResult:
    """내부 부품 데이터를 구조화된 출력으로 변환한다."""

    return PartResult(
        part_id=part["part_id"],
        name=part["name"],
        category=part["category"],
        quantity=part["quantity"],
        unit_price=part["unit_price"],
        supplier=part["supplier"],
        note=part["note"],
        subtotal=part["quantity"] * part["unit_price"],
    )


# =========================================================
# 5. 읽기 전용 Tool
# =========================================================

@mcp.tool(annotations={"readOnlyHint": True})
def list_categories() -> list[str]:
    """
    BOM에서 사용할 수 있는 부품 카테고리 목록을 반환한다.
    """

    return sorted(ALLOWED_CATEGORIES)


@mcp.tool(annotations={"readOnlyHint": True})
def list_bom() -> list[PartResult]:
    """
    현재 BOM에 등록된 모든 전자부품을 반환한다.
    """

    return [_to_part_result(part) for part in BOM]


@mcp.tool(annotations={"readOnlyHint": True})
def get_part(part_id: int) -> PartResult:
    """
    part_id를 사용해 특정 부품의 상세 정보를 조회한다.
    """

    part = _get_part_or_error(part_id)
    return _to_part_result(part)


@mcp.tool(annotations={"readOnlyHint": True})
def search_parts(
    keyword: str = "",
    category: str = "",
) -> list[PartResult]:
    """
    부품 이름, 구매처, 메모 또는 카테고리로 BOM을 검색한다.

    keyword와 category 중 하나 이상을 입력해야 한다.
    """

    cleaned_keyword = keyword.strip().lower()
    cleaned_category = category.strip().lower()

    if not cleaned_keyword and not cleaned_category:
        raise ValueError(
            "keyword 또는 category 중 하나 이상을 입력해야 합니다. "
            "예: keyword='ESP32' 또는 category='motor'"
        )

    if cleaned_category:
        cleaned_category = _validate_category(cleaned_category)

    results = []

    for part in BOM:
        searchable_text = " ".join(
            [
                part["name"],
                part["supplier"],
                part["note"],
            ]
        ).lower()

        keyword_matches = (
            not cleaned_keyword
            or cleaned_keyword in searchable_text
        )

        category_matches = (
            not cleaned_category
            or part["category"] == cleaned_category
        )

        if keyword_matches and category_matches:
            results.append(_to_part_result(part))

    return results


@mcp.tool(annotations={"readOnlyHint": True})
def calculate_total_cost() -> CostSummary:
    """
    BOM의 전체 수량과 예상 구매 비용을 계산한다.
    비용 단위는 대한민국 원(KRW)이다.
    """

    total_quantity = sum(part["quantity"] for part in BOM)

    total_cost = sum(
        part["quantity"] * part["unit_price"]
        for part in BOM
    )

    return CostSummary(
        part_types=len(BOM),
        total_quantity=total_quantity,
        total_cost=total_cost,
        currency="KRW",
    )


@mcp.tool(annotations={"readOnlyHint": True})
def get_bom_stats() -> BomStats:
    """
    BOM의 부품 종류, 전체 수량, 카테고리 수와 총비용을 반환한다.
    """

    total_quantity = sum(part["quantity"] for part in BOM)

    total_cost = sum(
        part["quantity"] * part["unit_price"]
        for part in BOM
    )

    category_count = len(
        {part["category"] for part in BOM}
    )

    return BomStats(
        part_types=len(BOM),
        total_quantity=total_quantity,
        category_count=category_count,
        total_cost=total_cost,
    )


# =========================================================
# 6. 행동·부작용 Tool
# =========================================================

@mcp.tool
def add_part(
    name: str,
    category: str,
    quantity: int,
    unit_price: int,
    supplier: str = "",
    note: str = "",
) -> PartResult:
    """
    새로운 전자부품을 BOM에 추가한다.

    category는 controller, sensor, motor, driver, power,
    communication, mechanical, etc 중 하나여야 한다.
    """

    cleaned_name = name.strip()

    if not cleaned_name:
        raise ValueError(
            "name은 비워둘 수 없습니다. "
            "예: name='ESP32 DevKit'"
        )

    cleaned_category = _validate_category(category)

    if quantity < 1:
        raise ValueError(
            "quantity는 1 이상의 정수여야 합니다. "
            "예: ESP32 1개라면 quantity=1"
        )

    if unit_price < 0:
        raise ValueError(
            "unit_price는 0 이상의 정수여야 합니다. "
            "가격을 모르면 unit_price=0으로 입력하세요."
        )

    # 같은 이름의 부품이 이미 있는지 확인
    for part in BOM:
        if part["name"].lower() == cleaned_name.lower():
            raise ValueError(
                f"'{cleaned_name}'은 이미 BOM에 등록되어 있습니다. "
                f"기존 part_id={part['part_id']}, "
                f"현재 quantity={part['quantity']}입니다. "
                f"수량을 변경하려면 update_quantity를 사용하세요."
            )

    new_part = {
        "part_id": _next_part_id(),
        "name": cleaned_name,
        "category": cleaned_category,
        "quantity": quantity,
        "unit_price": unit_price,
        "supplier": supplier.strip(),
        "note": note.strip(),
    }

    BOM.append(new_part)

    return _to_part_result(new_part)


@mcp.tool
def update_quantity(
    part_id: int,
    quantity: int,
) -> PartResult:
    """
    기존 부품의 수량을 변경한다.
    quantity는 1 이상의 정수여야 한다.
    """

    if quantity < 1:
        raise ValueError(
            "quantity는 1 이상의 정수여야 합니다. "
            "부품을 삭제하려면 remove_part를 사용하세요."
        )

    part = _get_part_or_error(part_id)
    part["quantity"] = quantity

    return _to_part_result(part)


@mcp.tool
def update_part_price(
    part_id: int,
    unit_price: int,
) -> PartResult:
    """
    기존 부품의 개당 가격을 변경한다.
    """

    if unit_price < 0:
        raise ValueError(
            "unit_price는 0 이상의 정수여야 합니다."
        )

    part = _get_part_or_error(part_id)
    part["unit_price"] = unit_price

    return _to_part_result(part)


@mcp.tool(annotations={"destructiveHint": True})
def remove_part(part_id: int) -> dict:
    """
    part_id에 해당하는 부품을 BOM에서 삭제한다.
    """

    part = _get_part_or_error(part_id)
    BOM.remove(part)

    return {
        "removed": True,
        "part_id": part_id,
        "name": part["name"],
        "message": f"'{part['name']}' 부품을 BOM에서 삭제했습니다.",
    }


# =========================================================
# 7. 서버 실행
# =========================================================

if __name__ == "__main__":
    mcp.run()