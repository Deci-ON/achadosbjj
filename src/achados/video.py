"""Aba "Vídeo": escolher produtos da Shopee para um vídeo (Shopee Vídeo, Reels, TikTok) e deixar o texto pronto.

Tudo aqui é puro (sem banco nem rede). O desconto que entra no roteiro é o MEDIDO no nosso histórico
(`scoring`), nunca o "de R$ X" do vendedor; um produto que não é oferta de verdade não recebe frase de
desconto. Não se inventa nenhuma característica do produto (material, caimento, qualidade): o texto só afirma o
que o banco sabe, que é título, preço, desconto real, nota e vendas.

A comissão é ESTIMADA: taxa que a API de afiliados da Shopee informa (`commissionRate`, fração: 0.0825 = 8,25%)
vezes o preço de tabela (`priceMin`). Pix, cupom e a divisão entre a parte da loja e a da Shopee não entram.
"""

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from achados.messages import brl, clean_title

HOOK_TITLE_LIMIT = 60  # o título da Shopee é longo; no gancho falado cabe o começo
BASE_HASHTAGS = ("#jiujitsu", "#bjj")

# Palavra do título -> hashtag. Só o que o título já diz.
_TITLE_HASHTAGS = (
    ("kimono", "#kimono"),
    ("rash", "#rashguard"),
    ("faixa", "#faixabjj"),
    ("bermuda", "#bermudajiujitsu"),
    ("shorts", "#shortsjiujitsu"),
    ("luva", "#mma"),
    ("protetor bucal", "#protetorbucal"),
    ("no gi", "#nogi"),
)


def commission_pct(rate: Decimal | float | None) -> float | None:
    """0.0825 -> 8.25 (a API manda fração)."""
    if rate is None:
        return None
    return float((Decimal(str(rate)) * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def estimated_commission(price: Decimal | float, rate: Decimal | float | None) -> float | None:
    """Comissão estimada por unidade vendida, em reais (preço de tabela x taxa)."""
    if rate is None:
        return None
    value = Decimal(str(price)) * Decimal(str(rate))
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def short_title(title: str, limit: int = HOOK_TITLE_LIMIT) -> str:
    """O começo do título, cortado numa palavra inteira."""
    name = clean_title(title)
    if len(name) <= limit:
        return name
    cut = name[:limit].rsplit(" ", 1)[0].rstrip(" ,.-–—|/")
    return cut or name[:limit]


def hashtags(title: str) -> list[str]:
    lowered = title.lower()
    found = [tag for word, tag in _TITLE_HASHTAGS if word in lowered]
    return list(dict.fromkeys([*BASE_HASHTAGS, *found]))


@dataclass(frozen=True)
class VideoScript:
    hook: str  # a primeira frase (3 s)
    points: list[str]  # o meio: só o que o banco sabe
    closing: str  # a chamada final
    narration: str  # hook + points + closing, para a voz de IA ler
    caption: str  # legenda do post: texto + hashtags
    hashtags: list[str]


def build_script(
    *,
    title: str,
    price: Decimal | float,
    is_offer: bool,
    reference_price: Decimal | float | None = None,
    real_discount_pct: int | None = None,
    window_days: int = 30,
    rating: Decimal | float | None = None,
    sales: int | None = None,
    ad_label: str = "",
) -> VideoScript:
    name = short_title(title)
    drop = real_discount_pct if (is_offer and reference_price and real_discount_pct) else None

    if drop:
        hook = f"{name} por {brl(price)}? Está {drop}% abaixo do preço normal."
        points = [
            f"O preço normal medido nos últimos {window_days} dias é {brl(reference_price)}.",
            f"Hoje está em {brl(price)}, o menor preço do período.",
        ]
    else:
        hook = f"{name} por {brl(price)}."
        points = ["Confira o preço antes de comprar: ele muda de um dia para o outro."]

    if rating is not None and Decimal(str(rating)) > 0:
        points.append(f"Nota {Decimal(str(rating)).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)} de 5 na Shopee.")
    if sales:
        points.append(f"Mais de {_round_down_sales(sales)} vendidos.")

    closing = "O produto está marcado aqui no vídeo."
    narration = " ".join([hook, *points, closing])

    tags = hashtags(title)
    caption = "\n\n".join(part for part in (ad_label.strip(), f"{hook} {closing}", " ".join(tags)) if part)
    return VideoScript(hook=hook, points=points, closing=closing, narration=narration, caption=caption, hashtags=tags)


def _round_down_sales(sales: int) -> str:
    """"Mais de 1.200" fica verdadeiro: arredonda para baixo (centena a partir de 100, dezena de 10 a 99)."""
    if sales >= 100:
        base = sales // 100 * 100
    elif sales >= 10:
        base = sales // 10 * 10
    else:
        return str(sales)
    return f"{base:,}".replace(",", ".")


_SHOP_ID = re.compile(r"^\d+$")


def shop_url(shop_id) -> str | None:
    """Página da loja na Shopee, para pedir autorização ao vendedor. None se o id não for numérico."""
    text = str(shop_id or "").strip()
    return f"https://shopee.com.br/shop/{text}" if _SHOP_ID.match(text) else None


SORTS = ("ganho", "comissao", "desconto", "nota", "vendas")


def sort_key(sort: str):
    """Chave de ordenação (maior primeiro) de um item já montado; o que não tem o dado vai para o fim."""

    def value(item) -> float:
        match sort:
            case "comissao":
                v = item.commission_pct
            case "desconto":
                v = item.real_discount_pct
            case "nota":
                v = item.rating
            case "vendas":
                v = item.sales
            case _:
                v = item.commission_estimate
        return float(v) if v is not None else -1.0

    return lambda item: (value(item), item.score)
