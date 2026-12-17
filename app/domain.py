"""年代算出・★表記など、UI/評価/帳票で共有するドメインロジック."""

from __future__ import annotations

from datetime import date

# 評価基準の年代バンド。'50' は「50代以下」= 最若年の基準バケット(59歳以下を一括)。
AGE_BANDS = ["50", "60", "70", "80", "90"]

AGE_BAND_LABELS = {
    "50": "50代以下",
    "60": "60代",
    "70": "70代",
    "80": "80代",
    "90": "90代",
}


# 報告書の区分色(表の行・レーダーの扇形で共通)。看護・体力・栄養は互いに見分けられる濃さにする。
CATEGORY_COLORS = {
    "看護": "#dcefd6",
    "体力": "#dce6f5",
    "栄養": "#fde5c4",
    # 初期版の区分(施設独自項目で残っている場合用)
    "身体計測": "#eef2f7",
    "検査値": "#f0f7ee",
    "口腔・嚥下": "#fdeef3",
    "感覚機能": "#eef7f6",
    "身体機能": "#eef2f7",
    "生活機能": "#f4eefa",
    "認知": "#f7f3ea",
}


def normalize_category(category: str | None) -> str:
    """区分の表記ゆれ(前後や途中の空白、全角・半角)をそろえる。「看護　」→「看護」."""
    import re
    import unicodedata

    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", category or ""))


def parse_date(value: str | date | None) -> date | None:
    from datetime import datetime

    if value is None or value == "":
        return None
    # datetime は date のサブクラスなので、先に date へ落とす(Excel の日付セル対策)
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if text == "":
        return None
    # "1949-03-03 00:00:00" のような文字列も許容
    text = text.split(" ")[0].split("T")[0]
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y年%m月%d日"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def calc_age(birth: str | date | None, on: str | date | None) -> int | None:
    """``on`` 時点の満年齢."""
    b = parse_date(birth)
    o = parse_date(on) or date.today()
    if b is None:
        return None
    years = o.year - b.year - ((o.month, o.day) < (b.month, b.day))
    return years


def age_to_band(age: int | None) -> str | None:
    """満年齢 → 年代バンド。floor(age/10)*10 を [50,90] にクランプ."""
    if age is None:
        return None
    decade = (age // 10) * 10
    decade = max(50, min(90, decade))
    return str(decade)


def band_for(birth: str | date | None, on: str | date | None) -> str | None:
    return age_to_band(calc_age(birth, on))


def stars(score: int | None, max_score: int = 5) -> str:
    """score n → ★×n + ☆×(max-n)。未測定(None)は ☆×max."""
    if score is None:
        return "☆" * max_score
    n = max(0, min(max_score, int(score)))
    return "★" * n + "☆" * (max_score - n)


def weight_change_ratio(prev: float | None, curr: float | None) -> float | None:
    """前回体重に対する今回体重の比率(%)。どちらか欠測/前回0なら比較不可(None)."""
    if prev is None or curr is None or prev == 0:
        return None
    return curr / prev * 100


def weight_loss_rate(prev: float | None, curr: float | None) -> float | None:
    """体重減少率(%) = (前回体重 − 今回体重) ÷ 前回体重 × 100。増加はマイナス。

    評価基準 Excel の「体重減少率」と同じ式・計算順(境界値の判定を一致させるため)。
    """
    if prev is None or curr is None or prev == 0:
        return None
    return (prev - curr) / prev * 100


def smi(muscle_kg: float | None, height_cm: float | None) -> float | None:
    """SMI(骨格筋指数) = 筋肉量(kg) ÷ 身長(m)²。評価基準 Excel と同じ式。欠測・身長0は None."""
    if muscle_kg is None or height_cm is None or height_cm <= 0:
        return None
    return muscle_kg / ((height_cm / 100.0) ** 2)


def derived_text(value: float, label: str, digits: int) -> str:
    """派生項目の raw_text。表示は ``=`` 以降(丸めた値)を使い、評価は丸めない value で行う."""
    return f"派生:{label}={value:.{digits}f}"


def measured_display(raw_text: str | None, value: float | None) -> str | None:
    """測定値の表示文字列。元セル文字列 > 派生値の丸め表示 > 数値。値なしは None."""
    raw = (raw_text or "").strip()
    if raw and not raw.startswith("派生:"):
        return raw
    if raw.startswith("派生:") and "=" in raw:
        return raw.split("=", 1)[1]
    if value is None:
        return None
    return str(int(value)) if float(value).is_integer() else str(value)


def weight_change_display(ratio: float | None) -> str:
    """比率(%) → 「107%(7%増加)」形式の表示文字列。None は比較不可(―)."""
    if ratio is None:
        return "―"
    pct = round(ratio)
    diff = pct - 100
    if diff > 0:
        return f"{pct}%({diff}%増加)"
    if diff < 0:
        return f"{pct}%({abs(diff)}%減少)"
    return f"{pct}%(変化なし)"
