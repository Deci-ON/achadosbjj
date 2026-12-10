"""Aba "Vídeo": escolher produtos da Shopee para um vídeo (Shopee Vídeo, Reels, TikTok) e deixar o texto pronto.

Tudo aqui é puro (sem banco nem rede). A narração e a legenda não levam número nenhum (preço, desconto, nota,
vendas) para o vídeo poder ser reaproveitado: o que muda fica em `VideoScript.today`, só para o texto do post de
hoje. O desconto de `today` é o MEDIDO no nosso histórico (`scoring`), nunca o "de R$ X" do vendedor, e um produto
que não é oferta de verdade não recebe frase de desconto. Não se inventa característica do produto (material, caimento).

Persuasão sem mentira: o roteiro segue gancho -> problema -> solução -> prova -> chamada, com identificação com quem
treina, curiosidade e pergunta no começo, e um pedido de ação claro no fim. Fica de fora tudo o que seria falso ou
não dura: "últimas unidades", "só hoje", "todo mundo está comprando", elogio ao produto e qualquer número. A urgência
que sobra é a verdadeira: o preço muda toda hora.

A comissão é ESTIMADA: taxa que a API de afiliados da Shopee informa (`commissionRate`, fração: 0.0825 = 8,25%)
vezes o preço de tabela (`priceMin`). Pix, cupom e a divisão entre a parte da loja e a da Shopee não entram.
"""

import re
import zlib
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
    """`narration` e `caption` não têm número nenhum (preço, desconto, nota, vendas): o vídeo vale enquanto o
    produto existir, e o preço que a pessoa vê é o da página, sempre atual. O que muda fica em `today`, para o texto
    do post de hoje (comentário fixado, story), nunca para dentro do vídeo."""

    hook: str  # a primeira frase (3 s)
    points: list[str]  # o meio
    closing: str  # a chamada final
    narration: str  # hook + points + closing, para a voz de IA ler
    caption: str  # legenda do post: texto + hashtags
    hashtags: list[str]
    today: str  # preço e desconto de hoje, para quem quiser pôr no texto do post; perde a validade


# Três ganchos (a mesma estrutura em vídeos seguidos cansa): identificação, curiosidade e "antes de comprar". Um por
# produto, sempre o mesmo para o mesmo título, para o texto não mudar entre duas aberturas da aba.
_HOOKS = (
    "Se você treina jiu-jitsu, vai querer ver isso: {name}.",
    "Treina jiu-jitsu? Olha o que eu achei: {name}.",
    "Antes de comprar {name}, vê isso.",
)
_PROBLEM = "O preço de material de jiu-jitsu muda toda hora."
_PROOF = "Eu acompanho esses preços todo dia."
_CTA = "Toque no produto marcado aqui no vídeo e veja o preço de hoje antes que mude."
_ENGAGE = "Já usou? Conta nos comentários."


def _pick_hook(name: str) -> str:
    return _HOOKS[zlib.crc32(name.casefold().encode()) % len(_HOOKS)].format(name=name)


def build_script(
    *,
    title: str,
    price: Decimal | float,
    is_offer: bool,
    reference_price: Decimal | float | None = None,
    real_discount_pct: int | None = None,
    window_days: int = 30,
    ad_label: str = "",
) -> VideoScript:
    name = short_title(title)
    hook = _pick_hook(name)
    points = [_PROBLEM, _PROOF]
    closing = _CTA
    narration = " ".join([hook, *points, closing])

    tags = hashtags(title)
    caption = "\n\n".join(part for part in (ad_label.strip(), f"{hook} {closing}", _ENGAGE, " ".join(tags)) if part)

    if is_offer and reference_price and real_discount_pct:
        today = f"Hoje: {brl(price)}, {real_discount_pct}% abaixo do preço normal ({brl(reference_price)}, mediana de {window_days} dias)."
    else:
        today = f"Hoje: {brl(price)}."
    return VideoScript(hook=hook, points=points, closing=closing, narration=narration, caption=caption, hashtags=tags, today=today)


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
